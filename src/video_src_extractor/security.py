"""Central URL, network, SSRF, and response-size security helpers."""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Callable, Iterator
from urllib.parse import urljoin, urlparse

import httpx

ALLOWED_URL_SCHEMES: frozenset[str] = frozenset({"http", "https"})
MAX_MANIFEST_BYTES = 5 * 1024 * 1024
MAX_THUMBNAIL_BYTES = 5 * 1024 * 1024
MAX_REDIRECTS = 10
MAX_HLS_LINES = 50_000

SAFE_IMAGE_CONTENT_TYPES: frozenset[str] = frozenset(
    {"image/jpeg", "image/jpg", "image/png", "image/webp"}
)

_BLOCKED_HOSTNAMES: frozenset[str] = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "ip6-localhost",
        "ip6-loopback",
        "metadata.google.internal",
        "metadata",
    }
)

_BLOCKED_HOST_SUFFIXES: tuple[str, ...] = (
    ".localhost",
    ".local",
    ".internal",
    ".arpa",
)

_REDIRECT_STATUSES: frozenset[int] = frozenset({301, 302, 303, 307, 308})


class UnsafeUrlError(ValueError):
    """Raised when a URL fails scheme, syntax, or SSRF network safety checks."""


@dataclass
class SafeHttpResponse:
    """Bounded, redirect-validated HTTP response."""

    status_code: int
    headers: dict[str, str]
    url: str
    content: bytes
    exceeded_limit: bool = False


def has_control_chars(value: str) -> bool:
    """Return True if value contains ASCII control characters (including CR/LF/NUL)."""
    return any(ord(c) < 0x20 or ord(c) == 0x7F for c in value)


def is_http_url(url: str) -> bool:
    """Return True iff url is a valid http:// or https:// URL without control characters."""
    if not url or not isinstance(url, str):
        return False
    cleaned = url.strip()
    if not cleaned or has_control_chars(cleaned):
        return False
    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return False
    return parsed.scheme.lower() in ALLOWED_URL_SCHEMES and bool(parsed.hostname)


def is_ip_public(ip_str: str) -> bool:
    """Return True iff ip_str represents a globally routable public IP address."""
    cleaned = ip_str.strip().split("%", 1)[0]
    try:
        ip = ipaddress.ip_address(cleaned)
    except ValueError:
        return False

    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped

    return bool(
        ip.is_global
        and not (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        )
    )


def _try_parse_ip_literal(host: str) -> str | None:
    """Parse standard IPv4/IPv6 literals as well as BSD hex/octal/integer IPv4 forms."""
    cleaned = host.strip().split("%", 1)[0]
    if not cleaned:
        return None
    try:
        ipaddress.ip_address(cleaned)
        return cleaned
    except ValueError:
        pass

    try:
        packed = socket.inet_aton(cleaned)
        return socket.inet_ntoa(packed)
    except OSError:
        return None


def _check_url_host_basics(url: str, *, allow_private_networks: bool) -> tuple[str, str, int]:
    """Validate URL scheme/host syntax and static local/IP-literal rules."""
    cleaned = url.strip()
    if not is_http_url(cleaned):
        raise UnsafeUrlError(f"Unsafe or unsupported URL scheme: {url!r}")

    parsed = urlparse(cleaned)
    host = (parsed.hostname or "").lower().rstrip(".")
    port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)

    if not allow_private_networks:
        if host in _BLOCKED_HOSTNAMES or host.endswith(_BLOCKED_HOST_SUFFIXES):
            raise UnsafeUrlError(f"Blocked local/internal hostname: {host!r}")
        literal = _try_parse_ip_literal(host)
        if literal is not None and not is_ip_public(literal):
            raise UnsafeUrlError(f"Blocked non-public IP address: {host!r}")

    return cleaned, host, port


def validate_safe_url(url: str, *, allow_private_networks: bool = False) -> str:
    """Validate that url is http(s) and, unless allowed, does not resolve to private/local IPs."""
    cleaned, host, port = _check_url_host_basics(
        url, allow_private_networks=allow_private_networks
    )
    if allow_private_networks:
        return cleaned

    literal = _try_parse_ip_literal(host)
    if literal is not None:
        return cleaned

    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        return cleaned

    for info in infos:
        sockaddr = info[4]
        if sockaddr and not is_ip_public(str(sockaddr[0])):
            raise UnsafeUrlError(
                f"Hostname {host!r} resolved to non-public IP address {sockaddr[0]!r}"
            )
    return cleaned


async def validate_safe_url_async(
    url: str,
    *,
    allow_private_networks: bool = False,
    host_cache: dict[str, bool] | None = None,
) -> str:
    """Non-blocking async validation that url is http(s) and resolves only to public IPs."""
    cleaned, host, port = _check_url_host_basics(
        url, allow_private_networks=allow_private_networks
    )
    if allow_private_networks:
        return cleaned

    literal = _try_parse_ip_literal(host)
    if literal is not None:
        return cleaned

    if host_cache is not None and host in host_cache:
        if host_cache[host]:
            return cleaned
        raise UnsafeUrlError(f"Hostname {host!r} previously resolved to a non-public IP address")

    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        return cleaned

    for info in infos:
        sockaddr = info[4]
        if sockaddr and not is_ip_public(str(sockaddr[0])):
            if host_cache is not None:
                host_cache[host] = False
            raise UnsafeUrlError(
                f"Hostname {host!r} resolved to non-public IP address {sockaddr[0]!r}"
            )

    if host_cache is not None:
        host_cache[host] = True
    return cleaned


def same_origin(url_a: str, url_b: str) -> bool:
    """Return True if two URLs share the same scheme, hostname, and effective port."""
    try:
        pa = urlparse(url_a)
        pb = urlparse(url_b)
    except ValueError:
        return False
    sa = pa.scheme.lower()
    sb = pb.scheme.lower()
    ha = (pa.hostname or "").lower().rstrip(".")
    hb = (pb.hostname or "").lower().rstrip(".")
    if not sa or not sb or not ha or not hb or sa != sb or ha != hb:
        return False
    port_a = pa.port or (443 if sa == "https" else 80)
    port_b = pb.port or (443 if sb == "https" else 80)
    return port_a == port_b


def is_safe_image_bytes(data: bytes) -> bool:
    """Verify magic bytes match PNG, JPEG, or WebP (rejecting SVG/HTML/other formats)."""
    if not data:
        return False
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    if data.startswith(b"\xff\xd8\xff"):
        return True
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return True
    return False


def _strip_sensitive_headers(headers: dict[str, str]) -> dict[str, str]:
    """Return a copy of headers with Cookie and Authorization stripped case-insensitively."""
    return {
        k: v
        for k, v in headers.items()
        if k.lower() not in ("cookie", "authorization")
    }


def _declared_content_length_exceeds(headers: dict[str, str], max_bytes: int) -> bool:
    for k, v in headers.items():
        if k.lower() == "content-length":
            try:
                if int(v.strip()) > max_bytes:
                    return True
            except ValueError:
                pass
    return False


def _next_redirect_method(current_method: str, status_code: int) -> str:
    if status_code == 303 and current_method.upper() != "HEAD":
        return "GET"
    if status_code in (301, 302) and current_method.upper() not in ("GET", "HEAD"):
        return "GET"
    return current_method


async def safe_async_fetch(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    allow_private_networks: bool = False,
    read_body: bool = False,
    max_bytes: int = MAX_MANIFEST_BYTES,
    max_redirects: int = MAX_REDIRECTS,
    cookies: list[dict] | None = None,
    cookie_header_builder: Callable[[str, list[dict]], str] | None = None,
) -> SafeHttpResponse:
    """Fetch a URL asynchronously with per-hop SSRF validation, cookie stripping, and byte cap."""
    current_url = await validate_safe_url_async(
        url, allow_private_networks=allow_private_networks
    )
    current_method = method.upper()
    hop_headers = dict(headers or {})
    if cookies and cookie_header_builder and not any(
        k.lower() == "cookie" for k in hop_headers
    ):
        cookie_val = cookie_header_builder(current_url, cookies)
        if cookie_val:
            hop_headers["Cookie"] = cookie_val

    for _ in range(max_redirects + 1):
        async with client.stream(
            current_method,
            current_url,
            headers=hop_headers,
            follow_redirects=False,
        ) as resp:
            resp_headers = dict(resp.headers)
            if resp.status_code in _REDIRECT_STATUSES and "location" in resp.headers:
                location = resp.headers["location"].strip()
                next_url = await validate_safe_url_async(
                    urljoin(current_url, location),
                    allow_private_networks=allow_private_networks,
                )
                if not same_origin(current_url, next_url):
                    hop_headers = _strip_sensitive_headers(hop_headers)
                current_method = _next_redirect_method(current_method, resp.status_code)
                current_url = next_url
                continue

            if not read_body or current_method == "HEAD":
                return SafeHttpResponse(
                    status_code=resp.status_code,
                    headers=resp_headers,
                    url=str(resp.url),
                    content=b"",
                    exceeded_limit=False,
                )

            if _declared_content_length_exceeds(resp_headers, max_bytes):
                return SafeHttpResponse(
                    status_code=resp.status_code,
                    headers=resp_headers,
                    url=str(resp.url),
                    content=b"",
                    exceeded_limit=True,
                )

            buf = bytearray()
            async for chunk in resp.aiter_bytes(65536):
                if not chunk:
                    continue
                if len(buf) + len(chunk) > max_bytes:
                    return SafeHttpResponse(
                        status_code=resp.status_code,
                        headers=resp_headers,
                        url=str(resp.url),
                        content=b"",
                        exceeded_limit=True,
                    )
                buf.extend(chunk)

            return SafeHttpResponse(
                status_code=resp.status_code,
                headers=resp_headers,
                url=str(resp.url),
                content=bytes(buf),
                exceeded_limit=False,
            )

    raise httpx.TooManyRedirects(f"Exceeded {max_redirects} redirects")


def safe_sync_fetch_bytes(
    client: httpx.Client,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    allow_private_networks: bool = False,
    max_bytes: int = MAX_MANIFEST_BYTES,
    max_redirects: int = MAX_REDIRECTS,
) -> SafeHttpResponse:
    """Fetch a URL synchronously with per-hop SSRF validation, cookie stripping, and byte cap."""
    current_url = validate_safe_url(url, allow_private_networks=allow_private_networks)
    current_method = "GET"
    hop_headers = dict(headers or {})

    for _ in range(max_redirects + 1):
        with client.stream(
            current_method,
            current_url,
            headers=hop_headers,
            follow_redirects=False,
        ) as resp:
            resp_headers = dict(resp.headers)
            if resp.status_code in _REDIRECT_STATUSES and "location" in resp.headers:
                location = resp.headers["location"].strip()
                next_url = validate_safe_url(
                    urljoin(current_url, location),
                    allow_private_networks=allow_private_networks,
                )
                if not same_origin(current_url, next_url):
                    hop_headers = _strip_sensitive_headers(hop_headers)
                current_method = _next_redirect_method(current_method, resp.status_code)
                current_url = next_url
                continue

            if _declared_content_length_exceeds(resp_headers, max_bytes):
                return SafeHttpResponse(
                    status_code=resp.status_code,
                    headers=resp_headers,
                    url=str(resp.url),
                    content=b"",
                    exceeded_limit=True,
                )

            buf = bytearray()
            for chunk in resp.iter_bytes(65536):
                if not chunk:
                    continue
                if len(buf) + len(chunk) > max_bytes:
                    return SafeHttpResponse(
                        status_code=resp.status_code,
                        headers=resp_headers,
                        url=str(resp.url),
                        content=b"",
                        exceeded_limit=True,
                    )
                buf.extend(chunk)

            return SafeHttpResponse(
                status_code=resp.status_code,
                headers=resp_headers,
                url=str(resp.url),
                content=bytes(buf),
                exceeded_limit=False,
            )

    raise httpx.TooManyRedirects(f"Exceeded {max_redirects} redirects")


@contextmanager
def safe_sync_open_stream(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    allow_private_networks: bool = False,
    max_redirects: int = MAX_REDIRECTS,
) -> Iterator[httpx.Response]:
    """Open a streaming sync HTTP response after validating initial URL and all redirect hops."""
    current_url = validate_safe_url(url, allow_private_networks=allow_private_networks)
    current_method = method.upper()
    hop_headers = dict(headers or {})

    for _ in range(max_redirects + 1):
        stream_ctx = client.stream(
            current_method,
            current_url,
            headers=hop_headers,
            follow_redirects=False,
        )
        resp = stream_ctx.__enter__()
        if resp.status_code in _REDIRECT_STATUSES and "location" in resp.headers:
            location = resp.headers["location"].strip()
            stream_ctx.__exit__(None, None, None)
            next_url = validate_safe_url(
                urljoin(current_url, location),
                allow_private_networks=allow_private_networks,
            )
            if not same_origin(current_url, next_url):
                hop_headers = _strip_sensitive_headers(hop_headers)
            current_method = _next_redirect_method(current_method, resp.status_code)
            current_url = next_url
            continue

        try:
            yield resp
        finally:
            stream_ctx.__exit__(None, None, None)
        return

    raise httpx.TooManyRedirects(f"Exceeded {max_redirects} redirects")

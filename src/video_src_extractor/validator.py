"""HTTP validation and required-header detection for extracted media URLs."""

from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import urlparse

import httpx

from .filters import parse_total_size_bytes

_PROBE_MINIMAL_UA = "python-httpx/0.27"


@dataclass
class ValidationOutcome:
    """Result of probing a media URL outside the browser."""

    reachable: bool
    status_code: int | None = None
    content_type: str | None = None
    size_bytes: int | None = None
    required_headers_label: str = "None"
    required_headers_dict: dict[str, str] = field(default_factory=dict)
    requires_cookies: bool = False
    manifest_text: str | None = None


def _build_cookie_header(url: str, cookies: list[dict]) -> str:
    """Build a Cookie request header from Playwright cookies matching the target URL."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    path = parsed.path or "/"
    is_https = parsed.scheme.lower() == "https"

    pairs: list[str] = []
    for cookie in cookies:
        domain = str(cookie.get("domain", "")).lstrip(".").lower()
        c_path = str(cookie.get("path", "/")) or "/"
        if cookie.get("secure") and not is_https:
            continue
        if domain and host != domain and not host.endswith("." + domain):
            continue
        if not path.startswith(c_path):
            continue
        name = cookie.get("name")
        value = cookie.get("value")
        if name is not None and value is not None:
            pairs.append(f"{name}={value}")
    return "; ".join(pairs)


def _is_valid_media_response(resp: httpx.Response) -> bool:
    if resp.status_code not in (200, 206):
        return False
    ct = resp.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if ct in ("text/html", "application/xhtml+xml"):
        return False
    return True


async def _send_probe(
    client: httpx.AsyncClient,
    url: str,
    headers: dict[str, str],
    *,
    is_manifest: bool,
) -> tuple[httpx.Response | None, str | None]:
    """Send HEAD (or GET for manifests / when HEAD is unsupported) without altering the URL."""
    if is_manifest:
        try:
            resp = await client.get(url, headers=headers, follow_redirects=True)
            body = resp.text if _is_valid_media_response(resp) and len(resp.content) < 5 * 1024 * 1024 else None
            return resp, body
        except httpx.HTTPError:
            return None, None

    try:
        resp = await client.head(url, headers=headers, follow_redirects=True)
        if resp.status_code in (400, 403, 405, 501):
            range_headers = {**headers, "Range": "bytes=0-1023"}
            resp = await client.get(url, headers=range_headers, follow_redirects=True)
        return resp, None
    except httpx.HTTPError:
        try:
            range_headers = {**headers, "Range": "bytes=0-1023"}
            resp = await client.get(url, headers=range_headers, follow_redirects=True)
            return resp, None
        except httpx.HTTPError:
            return None, None


def _origin_from_url(url: str) -> str:
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else url


async def validate_media_url(
    url: str,
    *,
    page_url: str,
    frame_url: str | None,
    user_agent: str,
    cookies: list[dict],
    client: httpx.AsyncClient,
    is_manifest: bool = False,
) -> ValidationOutcome:
    """
    Probe a media URL progressively to verify reachability and detect required headers.

    Tiers tested in order:
      1. Minimal headers (no Referer, no browser UA, no cookies) -> None
      2. Browser User-Agent only -> Requires User-Agent
      3. Referer (+ User-Agent) -> Requires Referer
      4. Session Cookies (+ Referer + User-Agent) -> Requires Session Cookies
    """
    referer_url = frame_url if frame_url and frame_url.startswith(("http://", "https://")) else page_url
    cookie_header = _build_cookie_header(url, cookies)

    tiers: list[tuple[str, dict[str, str], bool]] = [
        ("None", {"User-Agent": _PROBE_MINIMAL_UA}, False),
        (f"Requires User-Agent: {user_agent}", {"User-Agent": user_agent}, False),
        (
            f"Requires Referer: {referer_url}",
            {"User-Agent": user_agent, "Referer": referer_url, "Origin": _origin_from_url(referer_url)},
            False,
        ),
    ]
    if cookie_header:
        tiers.append(
            (
                f"Requires Session Cookies & Referer: {referer_url}",
                {
                    "User-Agent": user_agent,
                    "Referer": referer_url,
                    "Origin": _origin_from_url(referer_url),
                    "Cookie": cookie_header,
                },
                True,
            )
        )

    last_status: int | None = None
    last_ct: str | None = None

    for label, hdrs, needs_cookies in tiers:
        resp, manifest_text = await _send_probe(client, url, hdrs, is_manifest=is_manifest)
        if resp is None:
            continue
        last_status = resp.status_code
        last_ct = resp.headers.get("content-type")

        if _is_valid_media_response(resp):
            size_bytes = parse_total_size_bytes(dict(resp.headers))
            # Never store raw cookie string in exported headers dict for safe display;
            # keep non-secret headers (Referer/User-Agent) when needed.
            exported_headers: dict[str, str] = {}
            if label != "None":
                if "Referer" in hdrs:
                    exported_headers["Referer"] = hdrs["Referer"]
                if "User-Agent" in hdrs:
                    exported_headers["User-Agent"] = hdrs["User-Agent"]
            return ValidationOutcome(
                reachable=True,
                status_code=resp.status_code,
                content_type=last_ct,
                size_bytes=size_bytes,
                required_headers_label=label,
                required_headers_dict=exported_headers,
                requires_cookies=needs_cookies,
                manifest_text=manifest_text,
            )

    return ValidationOutcome(
        reachable=False,
        status_code=last_status,
        content_type=last_ct,
        size_bytes=None,
        required_headers_label="None",
        required_headers_dict={},
        requires_cookies=False,
        manifest_text=None,
    )

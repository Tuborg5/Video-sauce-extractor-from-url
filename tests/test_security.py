"""Security tests covering SSRF, scheme allowlisting, clickjacking, DoS bounds, and shell quoting."""

from __future__ import annotations

import os
import socket

import httpx
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from video_src_extractor.extractor import ExtractionConfig, extract_media_async
from video_src_extractor.filters import classify_media_format
from video_src_extractor.formatter import _build_download_commands
from video_src_extractor.gui import ThumbnailPreview
from video_src_extractor.manifests import parse_dash_manifest, parse_hls_manifest
from video_src_extractor.media_player import LocalMediaProxy, MediaPlayerWidget
from video_src_extractor.models import ExtractionStatus, MediaFormat, MediaSource
from video_src_extractor.security import (
    UnsafeUrlError,
    is_http_url,
    is_ip_public,
    is_safe_image_bytes,
    safe_async_fetch,
    validate_safe_url,
    validate_safe_url_async,
)
from video_src_extractor.validator import validate_media_url


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_scheme_and_ip_safety_checks():
    assert is_http_url("https://example.com/video.mp4") is True
    assert is_http_url("http://example.com:8080/a") is True
    assert is_http_url("file:///etc/passwd") is False
    assert is_http_url("smb://attacker.test/share/v.mp4") is False
    assert is_http_url("ftp://example.com/v.mp4") is False
    assert is_http_url("javascript:alert(1)") is False
    assert is_http_url("https://example.com/v.mp4\r\nInjected: 1") is False

    assert is_ip_public("93.184.216.34") is True
    assert is_ip_public("2606:2800:220:1:248:1893:25c8:1946") is True
    for private_ip in (
        "127.0.0.1",
        "::1",
        "::ffff:127.0.0.1",
        "10.0.0.1",
        "172.16.5.4",
        "192.168.1.10",
        "169.254.169.254",
        "0.0.0.0",
    ):
        assert is_ip_public(private_ip) is False

    for unsafe_url in (
        "file:///etc/passwd",
        "smb://192.168.1.1/share/a.mp4",
        "http://localhost:8000/a",
        "http://127.0.0.1:8000/a",
        "http://127.1/a",
        "http://0x7f000001/a",
        "http://2130706433/a",
        "http://0177.0.0.1/a",
        "http://[::1]:8080/a",
        "http://169.254.169.254/latest/meta-data/",
        "http://metadata.google.internal/computeMetadata/v1/",
        "http://printer.local/video.mp4",
    ):
        with pytest.raises(UnsafeUrlError):
            validate_safe_url(unsafe_url)

    assert validate_safe_url("https://93.184.216.34/video.mp4") == "https://93.184.216.34/video.mp4"
    assert validate_safe_url("http://127.0.0.1:8080/a", allow_private_networks=True) == "http://127.0.0.1:8080/a"


@pytest.mark.asyncio
async def test_dns_rebinding_resolution_blocked(monkeypatch):
    def fake_getaddrinfo(host, port, type=0):  # noqa: A002
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 80))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(UnsafeUrlError):
        validate_safe_url("https://rebind.example.test/video.mp4")

    import asyncio

    loop = asyncio.get_running_loop()

    async def fake_async_getaddrinfo(host, port, type=0):  # noqa: A002
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 443))]

    monkeypatch.setattr(loop, "getaddrinfo", fake_async_getaddrinfo)
    cache: dict[str, bool] = {}
    with pytest.raises(UnsafeUrlError):
        await validate_safe_url_async("https://rebind.example.test/video.mp4", host_cache=cache)
    assert cache["rebind.example.test"] is False


@pytest.mark.asyncio
async def test_safe_async_fetch_strips_cookies_cross_origin_and_blocks_private_redirect_and_caps_size():
    seen_headers: list[tuple[str, dict[str, str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append((str(request.url), {k.lower(): v for k, v in request.headers.items()}))
        if request.url.host == "a.example.com" and request.url.path == "/redir-b":
            return httpx.Response(302, headers={"Location": "https://b.example.com/final"})
        if request.url.host == "a.example.com" and request.url.path == "/redir-local":
            return httpx.Response(302, headers={"Location": "http://169.254.169.254/latest/meta-data"})
        if request.url.host == "a.example.com" and request.url.path == "/huge":
            return httpx.Response(200, content=b"x" * 2048)
        return httpx.Response(200, content=b"ok")

    async def fake_validate(url: str, *, allow_private_networks: bool = False, host_cache=None) -> str:
        # Delegate to real static/literal check without external DNS
        return validate_safe_url(url, allow_private_networks=allow_private_networks)

    # Avoid real DNS calls for example.com in offline test sandbox
    orig_getaddrinfo = socket.getaddrinfo

    def mock_getaddrinfo(host, port, *args, **kwargs):
        if host in ("a.example.com", "b.example.com"):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
        return orig_getaddrinfo(host, port, *args, **kwargs)

    import unittest.mock

    with unittest.mock.patch.object(socket, "getaddrinfo", side_effect=mock_getaddrinfo):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            resp = await safe_async_fetch(
                client,
                "GET",
                "https://a.example.com/redir-b",
                headers={"Cookie": "sid=secret", "Authorization": "Bearer tok", "Referer": "https://a.example.com/"},
                read_body=True,
            )
            assert resp.status_code == 200
            assert resp.content == b"ok"
            assert seen_headers[0][1].get("cookie") == "sid=secret"
            assert "cookie" not in seen_headers[1][1]
            assert "authorization" not in seen_headers[1][1]

            with pytest.raises(UnsafeUrlError):
                await safe_async_fetch(client, "GET", "https://a.example.com/redir-local")

            huge = await safe_async_fetch(
                client,
                "GET",
                "https://a.example.com/huge",
                read_body=True,
                max_bytes=512,
            )
            assert huge.exceeded_limit is True
            assert huge.content == b""


@pytest.mark.asyncio
async def test_extractor_blocks_ssrf_and_unsafe_schemes_by_default(fixture_server):
    res_local = await extract_media_async(f"{fixture_server.base_url}/direct-mp4")
    assert res_local.status == ExtractionStatus.NO_VIDEO_FOUND
    assert res_local.error is not None

    res_file = await extract_media_async("file:///etc/passwd")
    assert res_file.status == ExtractionStatus.NO_VIDEO_FOUND
    assert res_file.error is not None

    async with httpx.AsyncClient(timeout=5.0) as client:
        outcome = await validate_media_url(
            f"{fixture_server.base_url}/media/main_720p.mp4",
            page_url=f"{fixture_server.base_url}/direct-mp4",
            frame_url=None,
            user_agent="Test/1.0",
            cookies=[],
            client=client,
            allow_private_networks=False,
        )
        assert outcome.reachable is False


@pytest.mark.asyncio
async def test_e2e_clickjacking_download_links_and_popups_are_blocked(fixture_server):
    fixture_server.reset_tracking()
    cfg = ExtractionConfig(
        timeout_seconds=15.0,
        interaction_wait_seconds=1.5,
        headless=True,
        allow_private_networks=True,
    )
    res = await extract_media_async(f"{fixture_server.base_url}/clickjack-and-popup", config=cfg)
    assert res.status == ExtractionStatus.SUCCESS
    assert [s.url for s in res.sources] == [f"{fixture_server.base_url}/media/main_720p.mp4"]
    assert fixture_server.count_for("/evil-nav") == 0


@pytest.mark.asyncio
async def test_e2e_rejects_svg_spoofed_thumbnail_and_oversized_manifest(fixture_server):
    cfg = ExtractionConfig(
        timeout_seconds=15.0,
        interaction_wait_seconds=0.6,
        capture_thumbnail=True,
        allow_private_networks=True,
    )
    res = await extract_media_async(f"{fixture_server.base_url}/svg-thumb-page", config=cfg)
    assert res.status == ExtractionStatus.SUCCESS
    # Must NOT accept SVG bytes as thumbnail_bytes (either None or PNG screenshot fallback)
    if res.thumbnail_bytes is not None:
        assert not res.thumbnail_bytes.lstrip().startswith(b"<svg")
        assert is_safe_image_bytes(res.thumbnail_bytes) is True

    # Direct call to ThumbnailPreview rejects SVG
    assert is_safe_image_bytes(b"<svg><script>alert(1)</script></svg>") is False

    # Oversized manifest and thumbnail (>5 MB) are capped cleanly
    async with httpx.AsyncClient(timeout=10.0) as client:
        over_man = await safe_async_fetch(
            client,
            "GET",
            f"{fixture_server.base_url}/oversized.m3u8",
            allow_private_networks=True,
            read_body=True,
        )
        assert over_man.exceeded_limit is True
        assert over_man.content == b""

        over_thumb = await safe_async_fetch(
            client,
            "GET",
            f"{fixture_server.base_url}/oversized-thumb.png",
            allow_private_networks=True,
            read_body=True,
        )
        assert over_thumb.exceeded_limit is True
        assert over_thumb.content == b""


def test_gui_thumbnail_preview_rejects_non_raster_bytes(qapp):
    preview = ThumbnailPreview()
    assert preview.set_thumbnail_bytes(b"<svg>bad</svg>") is False
    assert preview.has_image is False


def test_manifest_parsers_reject_xxe_doctype_and_unsafe_variant_uris():
    xxe_mpd = """<?xml version="1.0"?>
<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>
<MPD><Period><AdaptationSet><Representation width="1920" height="1080"/></AdaptationSet></Period></MPD>"""
    analysis = parse_dash_manifest(xxe_mpd, "https://cdn.example.com/manifest.mpd")
    assert analysis.max_resolution is None
    assert analysis.drm_signals == []

    evil_m3u8 = """#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=1000000,RESOLUTION=1280x720
file:///etc/passwd
#EXT-X-STREAM-INF:BANDWIDTH=2000000,RESOLUTION=1920x1080
https://cdn.example.com/1080p.m3u8
"""
    hls = parse_hls_manifest(evil_m3u8, "https://cdn.example.com/master.m3u8")
    assert hls.variant_urls == ["https://cdn.example.com/1080p.m3u8"]


def test_classify_media_format_rejects_unsafe_schemes():
    assert classify_media_format("file:///tmp/video.mp4") is None
    assert classify_media_format("smb://server/share/video.mp4") is None
    assert classify_media_format("javascript:alert(1)") is None


def test_formatter_windows_and_posix_command_sanitization():
    src = MediaSource(
        url="https://cdn.example.com/v.mp4?a=1&calc.exe%PATH%\r\n",
        media_format=MediaFormat.DIRECT_MP4,
        required_headers_dict={
            "Referer": "https://evil.example/watch?x=1&whoami\r\nX-Evil: 1",
            "User-Agent": "UA\nEvil",
        },
    )
    yt_win, ff_win = _build_download_commands(src, platform="win32")
    assert "\r" not in yt_win and "\n" not in yt_win
    assert "\r" not in ff_win and "\n" not in ff_win
    assert "%%PATH%%" in yt_win
    assert " -- " in yt_win
    assert '"https://cdn.example.com/v.mp4?a=1&calc.exe%%PATH%%"' in yt_win

    yt_posix, ff_posix = _build_download_commands(src, platform="linux")
    assert "\r" not in yt_posix and "\n" not in yt_posix
    assert "\r" not in ff_posix and "\n" not in ff_posix
    assert " -- " in yt_posix


def test_local_media_proxy_host_validation_and_player_scheme_blocking(qapp, fixture_server):
    proxy = LocalMediaProxy(allow_private_networks=False)
    try:
        with pytest.raises(UnsafeUrlError):
            proxy.register("file:///etc/passwd")
        with pytest.raises(UnsafeUrlError):
            proxy.register(f"{fixture_server.base_url}/media/main_720p.mp4")

        # Valid host vs spoofed Host header (DNS rebinding guard)
        resp_bad = httpx.get(
            f"{proxy.base_url}/media/anything",
            headers={"Host": "evil.attacker.com:12345"},
            timeout=5.0,
        )
        assert resp_bad.status_code == 403
    finally:
        proxy.close()

    proxy_local = LocalMediaProxy(allow_private_networks=True)
    try:
        proxied = proxy_local.register(f"{fixture_server.base_url}/media/main_720p.mp4")
        token = proxied.rsplit("/media/", 1)[-1]
        assert proxy_local._lookup(token) is not None
        proxy_local.reset_routes()
        assert proxy_local._lookup(token) is None
    finally:
        proxy_local.close()

    player = MediaPlayerWidget(allow_private_networks=False)
    try:
        player.load_url("file:///etc/passwd")
        assert player.state_badge.text() == "Blocked"
        assert player.player.source().isEmpty()

        player.load_url("smb://attacker.test/share/video.mp4")
        assert player.state_badge.text() == "Blocked"

        player.load_url(f"{fixture_server.base_url}/media/main_720p.mp4")
        assert player.state_badge.text() == "Blocked"
    finally:
        player.cleanup()
        player.close()

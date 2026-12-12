"""Local multi-port HTTP fixture server for Playwright and validator E2E tests."""

from __future__ import annotations

import struct
import threading
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Iterator
from urllib.parse import urlparse

import pytest


def _make_sample_png(width: int = 320, height: int = 180) -> bytes:
    """Create a valid RGB PNG image with a gradient and play-bar accent using stdlib only."""
    rows = bytearray()
    for y in range(height):
        rows.append(0)  # filter type 0
        for x in range(width):
            r = int(20 + 110 * (x / width))
            g = int(30 + 95 * (y / height))
            b = int(95 + 140 * ((x + y) / (width + height)))
            if 125 <= x <= 195 and 60 <= y <= 120:
                r, g, b = 99, 102, 241
            rows.extend((r, g, b))

    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", crc)

    ihdr = struct.pack("!IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(rows), level=6)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


_THUMBNAIL_PNG_BYTES = _make_sample_png()

_PRIMARY_MP4_BYTES = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + (b"\x00" * (600 * 1024))
_SMALL_MP4_BYTES = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + (b"\x00" * (150 * 1024))
_LOOP_MP4_BYTES = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + (b"\x00" * (100 * 1024))
_TS_SEGMENT_BYTES = b"\x47" + (b"\x00" * 187) * 20

_MASTER_M3U8 = """#EXTM3U
#EXT-X-VERSION:3
#EXT-X-STREAM-INF:BANDWIDTH=2800000,RESOLUTION=1280x720
/streams/720p.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=5000000,RESOLUTION=1920x1080
/streams/1080p.m3u8
"""

_VARIANT_1080_M3U8 = """#EXTM3U
#EXT-X-VERSION:3
#EXT-X-TARGETDURATION:6
#EXTINF:6.0,
/streams/seg_001.ts
#EXT-X-ENDLIST
"""

_DASH_MPD = """<?xml version="1.0" encoding="UTF-8"?>
<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static" mediaPresentationDuration="PT10S">
  <Period>
    <AdaptationSet mimeType="video/mp4">
      <Representation id="1" width="1280" height="720" bandwidth="2500000" />
      <Representation id="2" width="1920" height="1080" bandwidth="5000000" />
    </AdaptationSet>
  </Period>
</MPD>
"""

_DRM_DASH_MPD = """<?xml version="1.0" encoding="UTF-8"?>
<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static" mediaPresentationDuration="PT10S">
  <Period>
    <AdaptationSet mimeType="video/mp4">
      <ContentProtection schemeIdUri="urn:uuid:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed" value="Widevine" />
      <Representation id="1" width="1920" height="1080" bandwidth="5000000" />
    </AdaptationSet>
  </Period>
</MPD>
"""


class FixtureServer:
    """Wrapper holding two local HTTP servers for same-origin and cross-origin tests."""

    def __init__(self, primary_port: int, secondary_port: int, tracker: dict) -> None:
        self.primary_port = primary_port
        self.secondary_port = secondary_port
        self._tracker = tracker

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.primary_port}"

    @property
    def secondary_url(self) -> str:
        return f"http://127.0.0.1:{self.secondary_port}"

    def reset_tracking(self) -> None:
        with self._tracker["lock"]:
            self._tracker["counts"].clear()
            self._tracker["headers"].clear()

    def count_for(self, path: str) -> int:
        with self._tracker["lock"]:
            return self._tracker["counts"].get(path, 0)

    def headers_for(self, path: str) -> list[dict[str, str]]:
        with self._tracker["lock"]:
            return list(self._tracker["headers"].get(path, []))


def _make_handler(get_secondary_url, tracker: dict):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:  # noqa: A002
            return

        def _record(self, path: str) -> None:
            with tracker["lock"]:
                tracker["counts"][path] = tracker["counts"].get(path, 0) + 1
                tracker["headers"].setdefault(path, []).append(
                    {k.lower(): v for k, v in self.headers.items()}
                )

        def _send_bytes(
            self,
            data: bytes,
            content_type: str,
            send_body: bool = True,
            extra_headers: dict[str, str] | None = None,
        ) -> None:
            range_hdr = self.headers.get("Range")
            total = len(data)
            if range_hdr and range_hdr.startswith("bytes="):
                spec = range_hdr[len("bytes=") :].split(",")[0].strip()
                start_s, end_s = spec.split("-", 1)
                start = int(start_s) if start_s else 0
                end = int(end_s) if end_s else total - 1
                end = min(end, total - 1)
                chunk = data[start : end + 1]
                self.send_response(206)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(chunk)))
                self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Access-Control-Allow-Origin", "*")
                if extra_headers:
                    for hk, hv in extra_headers.items():
                        self.send_header(hk, hv)
                self.end_headers()
                if send_body:
                    try:
                        self.wfile.write(chunk)
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                return

            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(total))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Access-Control-Allow-Origin", "*")
            if extra_headers:
                for hk, hv in extra_headers.items():
                    self.send_header(hk, hv)
            self.end_headers()
            if send_body:
                try:
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        def _send_html(self, html: str, status: int = 200) -> None:
            body = html.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            self._record(f"OPTIONS:{parsed.path}")
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, HEAD, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Range, X-Custom-Header")
            self.end_headers()

        def do_HEAD(self) -> None:  # noqa: N802
            self._handle(send_body=False)

        def do_GET(self) -> None:  # noqa: N802
            self._handle(send_body=True)

        def _handle(self, send_body: bool) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            self._record(path)

            if path == "/direct-mp4":
                self._send_html(
                    """<!doctype html><html><head><title>Sample Feature Video</title></head><body>
                    <video width="1280" height="720" controls poster="/poster.jpg">
                      <source src="/media/main_720p.mp4" type="video/mp4">
                    </video></body></html>"""
                )
            elif path == "/og-image-video":
                self._send_html(
                    """<!doctype html><html><head>
                    <title>OG Image Demo Video</title>
                    <meta property="og:image" content="/thumbs/og.png">
                    </head><body>
                    <video width="1280" height="720" src="/media/main_720p.mp4"></video>
                    </body></html>"""
                )
            elif path == "/no-poster-video":
                self._send_html(
                    """<!doctype html><html><head><title>No Poster Video</title></head><body>
                    <video width="320" height="180" style="display:block; background:#312e81;" src="/media/main_720p.mp4"></video>
                    </body></html>"""
                )
            elif path == "/meta-tags":
                self._send_html(
                    """<!doctype html><html><head>
                    <meta property="og:video" content="/media/og_video_1080p.mp4">
                    <meta property="og:video:width" content="1920">
                    <meta property="og:video:height" content="1080">
                    <meta name="twitter:player:stream" content="/media/og_video_1080p.mp4">
                    </head><body><h1>Meta Only</h1></body></html>"""
                )
            elif path == "/lazy-hls":
                self._send_html(
                    """<!doctype html><html><body>
                    <video id="v"></video>
                    <button class="vjs-big-play-button" onclick="startPlay()">Play</button>
                    <script>
                      const v = document.getElementById('v');
                      const blob = new Blob(['fake'], {type: 'video/mp4'});
                      v.src = URL.createObjectURL(blob);
                      async function startPlay() {
                        const r = await fetch('/streams/master.m3u8');
                        await r.text();
                        await fetch('/streams/1080p.m3u8');
                        await fetch('/streams/seg_001.ts');
                      }
                    </script></body></html>"""
                )
            elif path == "/dash-stream":
                self._send_html(
                    """<!doctype html><html><body>
                    <video id="v"></video>
                    <script>
                      fetch('/streams/manifest.mpd').then(r => r.text());
                    </script></body></html>"""
                )
            elif path == "/cross-origin-iframe":
                sec = get_secondary_url()
                self._send_html(
                    f"""<!doctype html><html><body>
                    <h1>Host Page</h1>
                    <iframe src="{sec}/iframe-player" width="640" height="360"></iframe>
                    </body></html>"""
                )
            elif path == "/iframe-player":
                self._send_html(
                    """<!doctype html><html><body>
                    <button aria-label="Play video" onclick="loadVid()">Play</button>
                    <div id="mount"></div>
                    <script>
                      function loadVid() {
                        const v = document.createElement('video');
                        v.src = '/media/iframe_video.mp4';
                        v.width = 1280;
                        v.height = 720;
                        document.getElementById('mount').appendChild(v);
                        fetch('/media/iframe_video.mp4', {headers: {'Range': 'bytes=0-1023'}});
                      }
                    </script></body></html>"""
                )
            elif path == "/referer-protected":
                self._send_html(
                    """<!doctype html><html><body>
                    <video width="1920" height="1080" src="/protected/video.mp4?token=sig_abc123&exp=9999999999"></video>
                    </body></html>"""
                )
            elif path == "/protected/video.mp4":
                ref = self.headers.get("Referer", "")
                if "/referer-protected" not in ref:
                    self.send_response(403)
                    self.send_header("Content-Type", "text/plain")
                    self.end_headers()
                    if send_body:
                        self.wfile.write(b"Forbidden: missing referer")
                    return
                self._send_bytes(_PRIMARY_MP4_BYTES, "video/mp4", send_body=send_body)
            elif path == "/ad-and-loop":
                self._send_html(
                    """<!doctype html><html><body>
                    <video src="/ads/preroll.mp4"></video>
                    <video autoplay muted loop src="/media/bg_loop.mp4"></video>
                    <video width="1280" height="720" src="/media/main_720p.mp4"></video>
                    </body></html>"""
                )
            elif path == "/small-only":
                self._send_html(
                    """<!doctype html><html><body>
                    <video width="640" height="360" src="/media/small_clip.mp4"></video>
                    </body></html>"""
                )
            elif path == "/drm-dash":
                self._send_html(
                    """<!doctype html><html><body>
                    <video id="v"></video>
                    <script>
                      fetch('/streams/drm.mpd').then(r => r.text());
                    </script></body></html>"""
                )
            elif path == "/drm-eme":
                self._send_html(
                    """<!doctype html><html><body>
                    <video id="v"></video>
                    <script>
                      if (navigator.requestMediaKeySystemAccess) {
                        navigator.requestMediaKeySystemAccess('com.widevine.alpha', [{
                          initDataTypes: ['cenc'],
                          videoCapabilities: [{contentType: 'video/mp4; codecs="avc1.42E01E"'}]
                        }]).catch(() => {});
                      }
                    </script></body></html>"""
                )
            elif path == "/no-video":
                self._send_html("<!doctype html><html><body><p>Just an article.</p></body></html>")
            elif path == "/options-preflight":
                sec = get_secondary_url()
                self._send_html(
                    f"""<!doctype html><html><body>
                    <video id="v"></video>
                    <script>
                      (async () => {{
                        await fetch('{sec}/streams/master.m3u8', {{method: 'OPTIONS'}});
                        const r = await fetch('{sec}/streams/master.m3u8');
                        await r.text();
                      }})();
                    </script></body></html>"""
                )
            elif path == "/shadow-dom-video":
                self._send_html(
                    """<!doctype html><html><body>
                    <div id="host"></div>
                    <script>
                      const host = document.getElementById('host');
                      const root = host.attachShadow({mode: 'open'});
                      const v = document.createElement('video');
                      v.width = 1280;
                      v.height = 720;
                      v.src = '/media/main_720p.mp4';
                      root.appendChild(v);
                    </script></body></html>"""
                )
            elif path == "/programmatic-play":
                self._send_html(
                    """<!doctype html><html><body>
                    <video id="v" width="640" height="360"></video>
                    <script>
                      const v = document.getElementById('v');
                      v.addEventListener('play', () => {
                        fetch('/streams/master.m3u8').then(r => r.text());
                      });
                    </script></body></html>"""
                )
            elif path == "/clickjack-and-popup":
                self._send_html(
                    """<!doctype html><html><body>
                    <a href="/evil-nav" download="malware.exe">
                      <button class="vjs-big-play-button">Fake Download Play</button>
                    </a>
                    <div style="position:relative; width:200px; height:60px;">
                      <button class="plyr__control--overlaid" style="width:200px;height:60px;">Covered</button>
                      <a href="/evil-nav" style="position:absolute;inset:0;z-index:10;display:block;">overlay</a>
                    </div>
                    <button aria-label="Play video" onclick="window.open('/popup-trap'); fetch('/media/main_720p.mp4');">Real Play</button>
                    </body></html>"""
                )
            elif path in ("/evil-nav", "/popup-trap"):
                self._send_html("<!doctype html><html><body>Trap</body></html>")
            elif path == "/redirect-to-secondary":
                sec = get_secondary_url()
                self.send_response(302)
                self.send_header("Location", f"{sec}/media/main_720p.mp4")
                self.end_headers()
            elif path == "/redirect-to-localhost-trap":
                self.send_response(302)
                self.send_header("Location", "http://127.0.0.1:9/secret.mp4")
                self.end_headers()
            elif path == "/oversized.m3u8":
                payload = ("#EXTM3U\n" + ("#EXTINF:6.0,\n/streams/seg_001.ts\n" * 200_000)).encode("utf-8")
                self._send_bytes(payload, "application/vnd.apple.mpegurl", send_body=send_body)
            elif path == "/oversized-thumb.png":
                payload = b"\x89PNG\r\n\x1a\n" + (b"\x00" * (5 * 1024 * 1024 + 1024))
                self._send_bytes(payload, "image/png", send_body=send_body)
            elif path == "/svg-thumb-page":
                self._send_html(
                    """<!doctype html><html><head>
                    <meta property="og:image" content="/thumbs/fake.svg">
                    </head><body>
                    <video width="1280" height="720" src="/media/main_720p.mp4"></video>
                    </body></html>"""
                )
            elif path == "/thumbs/fake.svg":
                svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
                self._send_bytes(svg, "image/png", send_body=send_body)
            elif path == "/ad-blocked-page":
                self._send_html(
                    """<!doctype html><html><body>
                    <script src="/ads/ad-script.js"></script>
                    <video src="/ads/preroll.mp4"></video>
                    <video width="1280" height="720" src="/media/main_720p.mp4"></video>
                    </body></html>"""
                )
            elif path == "/ads/ad-script.js":
                self._send_bytes(b"console.log('ad');", "application/javascript", send_body=send_body)
            elif path == "/extensionless-cd-page":
                self._send_html(
                    """<!doctype html><html><body>
                    <video id="v" width="1280" height="720"></video>
                    <script>fetch('/cdn/blob123');</script>
                    </body></html>"""
                )
            elif path == "/cdn/blob123":
                self._send_bytes(
                    _PRIMARY_MP4_BYTES,
                    "application/octet-stream",
                    send_body=send_body,
                    extra_headers={"Content-Disposition": 'attachment; filename="feature_1080p.mp4"'},
                )
            elif path in ("/media/main_720p.mp4", "/media/og_video_1080p.mp4", "/media/iframe_video.mp4"):
                self._send_bytes(_PRIMARY_MP4_BYTES, "video/mp4", send_body=send_body)
            elif path == "/media/small_clip.mp4":
                self._send_bytes(_SMALL_MP4_BYTES, "video/mp4", send_body=send_body)
            elif path in ("/media/bg_loop.mp4", "/ads/preroll.mp4"):
                self._send_bytes(_LOOP_MP4_BYTES, "video/mp4", send_body=send_body)
            elif path == "/streams/master.m3u8":
                self._send_bytes(_MASTER_M3U8.encode("utf-8"), "application/vnd.apple.mpegurl", send_body=send_body)
            elif path in ("/streams/720p.m3u8", "/streams/1080p.m3u8"):
                self._send_bytes(_VARIANT_1080_M3U8.encode("utf-8"), "application/vnd.apple.mpegurl", send_body=send_body)
            elif path == "/streams/seg_001.ts":
                self._send_bytes(_TS_SEGMENT_BYTES, "video/mp2t", send_body=send_body)
            elif path == "/streams/manifest.mpd":
                self._send_bytes(_DASH_MPD.encode("utf-8"), "application/dash+xml", send_body=send_body)
            elif path in ("/poster.jpg", "/thumbs/og.png"):
                self._send_bytes(_THUMBNAIL_PNG_BYTES, "image/png", send_body=send_body)
            elif path == "/streams/drm.mpd":
                self._send_bytes(_DRM_DASH_MPD.encode("utf-8"), "application/dash+xml", send_body=send_body)
            else:
                self.send_response(404)
                self.end_headers()

    return Handler


@pytest.fixture(scope="session")
def sample_png_bytes() -> bytes:
    """Return valid multi-color PNG bytes for thumbnail and GUI tests."""
    return _THUMBNAIL_PNG_BYTES


@pytest.fixture(scope="session")
def fixture_server() -> Iterator[FixtureServer]:
    """Start dual local HTTP servers for same-origin and cross-origin tests."""
    holder: dict[str, str] = {"sec": ""}
    tracker: dict = {"lock": threading.Lock(), "counts": {}, "headers": {}}
    handler_cls = _make_handler(lambda: holder["sec"], tracker)
    srv1 = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    srv2 = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    holder["sec"] = f"http://127.0.0.1:{srv2.server_port}"

    t1 = threading.Thread(target=srv1.serve_forever, daemon=True)
    t2 = threading.Thread(target=srv2.serve_forever, daemon=True)
    t1.start()
    t2.start()

    try:
        yield FixtureServer(srv1.server_port, srv2.server_port, tracker)
    finally:
        srv1.shutdown()
        srv2.shutdown()
        srv1.server_close()
        srv2.server_close()

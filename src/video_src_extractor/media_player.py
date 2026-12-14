"""Integrated PyQt6 media player widget and local header-forwarding proxy."""

from __future__ import annotations

import re
import secrets
import threading
import time
from bisect import bisect_right
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx
from PyQt6.QtCore import QEvent, QPoint, QTimer, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QCursor, QKeyEvent, QMouseEvent, QWindow
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
from PyQt6.QtMultimediaWidgets import QVideoWidget
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QStyle,
    QStyleOptionSlider,
    QVBoxLayout,
    QWidget,
)

from .models import MediaFormat, MediaSource
from .security import (
    MAX_HLS_LINES,
    MAX_MANIFEST_BYTES,
    UnsafeUrlError,
    is_http_url,
    safe_sync_fetch_bytes,
    safe_sync_open_stream,
    validate_safe_url,
)

SEEK_STEP_MS = 10_000
FULLSCREEN_CONTROLS_HIDE_DELAY_MS = 5_000

_FS_POINTER_MOVE_EVENTS = frozenset((QEvent.Type.MouseMove, QEvent.Type.HoverMove))
_FS_DIRECT_ACTIVITY_EVENTS = frozenset(
    (
        QEvent.Type.MouseButtonPress,
        QEvent.Type.MouseButtonRelease,
        QEvent.Type.Wheel,
        QEvent.Type.TouchBegin,
        QEvent.Type.TouchUpdate,
    )
)

_EXT_URI_RE = re.compile(r'URI="([^"]+)"')
_BANDWIDTH_RE = re.compile(r"BANDWIDTH=(\d+)")
_RESOLUTION_RE = re.compile(r"RESOLUTION=(\d+)x(\d+)")
_AUDIO_GROUP_RE = re.compile(r'AUDIO="([^"]+)"')
_GROUP_ID_RE = re.compile(r'GROUP-ID="([^"]+)"')
_TYPE_AUDIO_RE = re.compile(r"\bTYPE=AUDIO\b")
_BYTERANGE_RE = re.compile(r"^#EXT-X-BYTERANGE:(\d+)(?:@(\d+))?")

_ALLOWED_MEDIA_EXTS = {
    ".m3u8",
    ".ts",
    ".m4s",
    ".mp4",
    ".m4a",
    ".m4v",
    ".aac",
    ".vtt",
    ".webvtt",
    ".key",
    ".mp3",
    ".ac3",
    ".ec3",
    ".webm",
    ".mov",
    ".mkv",
}

_VIDEO_FILE_FILTER = (
    "Video & Audio Files (*.mp4 *.webm *.mov *.mkv *.m4v *.avi *.m3u8 *.mp3 *.wav);;All Files (*)"
)

_FALLBACK_FULLSCREEN_STYLESHEET = """
QWidget#fullscreenHost, QWidget#playerSurface {
    background-color: #07120E;
    color: #ECFDF5;
}
QFrame#videoFrame {
    background-color: #040B08;
    border: 1px solid #1B382C;
    border-radius: 10px;
}
QFrame#playerControlsBar {
    background-color: #0A1712;
    border: 1px solid #173126;
    border-radius: 10px;
}
QPushButton#playerPrimaryBtn {
    background-color: #15803D;
    color: #FFFFFF;
    border: none;
    border-radius: 8px;
    padding: 7px 14px;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#playerBtn, QPushButton#playerToggleBtn, QPushButton#playerFsBtn {
    background-color: #132A21;
    color: #D1E7DC;
    border: 1px solid #224738;
    border-radius: 8px;
    padding: 7px 12px;
    font-size: 12px;
    font-weight: 600;
}
QLabel#timeLabel {
    color: #8DB5A2;
    font-size: 11px;
}
"""


def format_time_ms(ms: int) -> str:
    """Format a millisecond timestamp as MM:SS or H:MM:SS."""
    clamped = max(0, int(ms))
    total_seconds = clamped // 1000
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def _format_source_label(index: int, source: MediaSource) -> str:
    parsed = urlparse(source.url)
    path_tail = parsed.path.rsplit("/", 1)[-1] or parsed.path or ""
    host_part = f"{parsed.netloc}/{path_tail}" if path_tail and path_tail != "/" else parsed.netloc
    if len(host_part) > 48:
        host_part = host_part[:45] + "..."
    res = source.resolution if source.resolution and source.resolution != "Unknown" else ""
    details = f"{source.media_format.value} • {res}" if res else source.media_format.value
    return f"{index + 1}. {details} — {host_part or source.url}"


def _proxy_tag_uri(
    tag_line: str,
    base_url: str,
    proxy: LocalMediaProxy,
    headers: dict[str, str],
    default_ext: str,
) -> str:
    return _EXT_URI_RE.sub(
        lambda m: f'URI="{proxy.register(urljoin(base_url, m.group(1)), headers, default_ext=default_ext)}"',
        tag_line,
    )


@dataclass
class HlsSegment:
    """Single HLS media segment with cumulative timeline metadata."""

    start_ms: int
    duration_ms: int
    extinf_line: str
    url: str
    key_line: str | None = None
    map_line: str | None = None
    byterange_line: str | None = None
    discontinuity: bool = False


@dataclass
class HlsTrack:
    """Parsed HLS media playlist supporting virtual slice rendering for instant seeking."""

    segments: list[HlsSegment]
    start_times_ms: list[int]
    total_duration_ms: int
    target_duration: int = 10
    version: int = 3
    is_vod: bool = False

    def segment_index_for_ms(self, target_ms: int) -> int:
        """Return the segment index containing target_ms."""
        if not self.segments:
            return 0
        idx = bisect_right(self.start_times_ms, max(0, int(target_ms))) - 1
        return max(0, min(idx, len(self.segments) - 1))

    def render_slice(
        self,
        start_idx: int,
        proxy: LocalMediaProxy,
        headers: dict[str, str],
    ) -> str:
        """Render a valid HLS playlist starting at start_idx with proxied segment URLs."""
        if not self.segments:
            return "#EXTM3U\n#EXT-X-ENDLIST\n"

        safe_idx = max(0, min(start_idx, len(self.segments) - 1))
        first = self.segments[safe_idx]
        lines = [
            "#EXTM3U",
            f"#EXT-X-VERSION:{self.version}",
            f"#EXT-X-TARGETDURATION:{self.target_duration}",
            f"#EXT-X-MEDIA-SEQUENCE:{safe_idx}",
        ]
        if self.is_vod:
            lines.append("#EXT-X-PLAYLIST-TYPE:VOD")

        prev_key = first.key_line
        prev_map = first.map_line
        if prev_key:
            lines.append(prev_key)
        if prev_map:
            lines.append(prev_map)

        for idx in range(safe_idx, len(self.segments)):
            seg = self.segments[idx]
            if idx > safe_idx:
                if seg.discontinuity:
                    lines.append("#EXT-X-DISCONTINUITY")
                if seg.key_line != prev_key:
                    lines.append(seg.key_line if seg.key_line else "#EXT-X-KEY:METHOD=NONE")
                    prev_key = seg.key_line
                if seg.map_line != prev_map and seg.map_line:
                    lines.append(seg.map_line)
                    prev_map = seg.map_line
            if seg.byterange_line:
                lines.append(seg.byterange_line)
            lines.append(seg.extinf_line)
            lines.append(proxy.register(seg.url, headers, default_ext=".ts"))

        if self.is_vod:
            lines.append("#EXT-X-ENDLIST")
        return "\n".join(lines) + "\n"


def _parse_hls_media_playlist(
    playlist_text: str,
    base_url: str,
    proxy: LocalMediaProxy,
    headers: dict[str, str],
) -> HlsTrack:
    """Parse an HLS media playlist into an HlsTrack with cumulative segment timestamps."""
    segments: list[HlsSegment] = []
    start_times_ms: list[int] = []
    target_duration = 10
    version = 3
    is_vod = "#EXT-X-ENDLIST" in playlist_text

    current_key: str | None = None
    current_map: str | None = None
    pending_extinf: str | None = None
    pending_duration_ms = 0
    pending_byterange: str | None = None
    pending_discontinuity = False
    next_byterange_offset = 0
    cumulative_ms = 0

    for line_idx, raw_line in enumerate(playlist_text.splitlines()):
        if line_idx >= MAX_HLS_LINES:
            break
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#"):
            if line.startswith("#EXT-X-VERSION:"):
                try:
                    version = max(1, int(line.split(":", 1)[1].strip()))
                except ValueError:
                    pass
            elif line.startswith("#EXT-X-TARGETDURATION:"):
                try:
                    target_duration = max(1, int(float(line.split(":", 1)[1].strip())))
                except ValueError:
                    pass
            elif line.startswith("#EXT-X-PLAYLIST-TYPE:VOD"):
                is_vod = True
            elif line.startswith("#EXT-X-KEY:"):
                if "METHOD=NONE" in line.upper():
                    current_key = None
                elif 'URI="' in line:
                    current_key = _proxy_tag_uri(line, base_url, proxy, headers, ".key")
                else:
                    current_key = line
            elif line.startswith("#EXT-X-MAP:"):
                if 'URI="' in line:
                    current_map = _proxy_tag_uri(line, base_url, proxy, headers, ".mp4")
                else:
                    current_map = line
            elif line.startswith("#EXT-X-DISCONTINUITY"):
                pending_discontinuity = True
            elif line.startswith("#EXT-X-BYTERANGE:"):
                m = _BYTERANGE_RE.match(line)
                if m:
                    length = int(m.group(1))
                    offset = int(m.group(2)) if m.group(2) is not None else next_byterange_offset
                    next_byterange_offset = offset + length
                    pending_byterange = f"#EXT-X-BYTERANGE:{length}@{offset}"
                else:
                    pending_byterange = line
            elif line.startswith("#EXTINF:"):
                pending_extinf = line
                dur_part = line[len("#EXTINF:") :].split(",", 1)[0].strip()
                try:
                    pending_duration_ms = max(0, int(round(float(dur_part) * 1000)))
                except ValueError:
                    pending_duration_ms = 0
            continue

        if pending_extinf is not None:
            seg_url = urljoin(base_url, line)
            start_times_ms.append(cumulative_ms)
            segments.append(
                HlsSegment(
                    start_ms=cumulative_ms,
                    duration_ms=pending_duration_ms,
                    extinf_line=pending_extinf,
                    url=seg_url,
                    key_line=current_key,
                    map_line=current_map,
                    byterange_line=pending_byterange,
                    discontinuity=pending_discontinuity,
                )
            )
            cumulative_ms += pending_duration_ms
            pending_extinf = None
            pending_duration_ms = 0
            pending_byterange = None
            pending_discontinuity = False

    return HlsTrack(
        segments=segments,
        start_times_ms=start_times_ms,
        total_duration_ms=cumulative_ms,
        target_duration=target_duration,
        version=version,
        is_vod=is_vod,
    )


@dataclass
class HlsStreamSession:
    """Cached parsed state for a proxied HLS stream supporting instant slice seeking."""

    stream_id: str
    source_url: str
    headers: dict[str, str]
    lock: threading.Lock = field(default_factory=threading.Lock)
    loaded: bool = False
    video_track: HlsTrack | None = None
    audio_track: HlsTrack | None = None
    variant_bandwidth: int = 0
    raw_fallback_text: str | None = None

    def ensure_loaded(self, proxy: LocalMediaProxy) -> None:
        """Fetch and parse the master/media playlist once on the proxy worker thread."""
        with self.lock:
            if self.loaded:
                return

            text, final_url = proxy.fetch_text(self.source_url, self.headers)
            if "#EXT-X-STREAM-INF" in text:
                audio_groups: dict[str, str] = {}
                variants: list[tuple[int, int, str, str | None]] = []
                pending_stream_inf: str | None = None

                for line_idx, raw_line in enumerate(text.splitlines()):
                    if line_idx >= MAX_HLS_LINES:
                        break
                    line = raw_line.strip()
                    if not line:
                        continue
                    if line.startswith("#EXT-X-MEDIA:") and _TYPE_AUDIO_RE.search(line):
                        gid_m = _GROUP_ID_RE.search(line)
                        uri_m = _EXT_URI_RE.search(line)
                        if gid_m and uri_m:
                            gid = gid_m.group(1)
                            audio_url = urljoin(final_url, uri_m.group(1))
                            if gid not in audio_groups or "DEFAULT=YES" in line:
                                audio_groups[gid] = audio_url
                    elif line.startswith("#EXT-X-STREAM-INF:"):
                        pending_stream_inf = line
                    elif not line.startswith("#") and pending_stream_inf is not None:
                        bw_m = _BANDWIDTH_RE.search(pending_stream_inf)
                        bw = int(bw_m.group(1)) if bw_m else 0
                        res_m = _RESOLUTION_RE.search(pending_stream_inf)
                        pixels = int(res_m.group(1)) * int(res_m.group(2)) if res_m else 0
                        aud_m = _AUDIO_GROUP_RE.search(pending_stream_inf)
                        aud_gid = aud_m.group(1) if aud_m else None
                        variants.append((pixels, bw, urljoin(final_url, line), aud_gid))
                        pending_stream_inf = None

                if variants:
                    variants.sort(key=lambda item: (item[0], item[1]), reverse=True)
                    _, best_bw, best_url, audio_gid = variants[0]
                    self.variant_bandwidth = best_bw
                    v_text, v_final = proxy.fetch_text(best_url, self.headers)
                    self.video_track = _parse_hls_media_playlist(v_text, v_final, proxy, self.headers)
                    if audio_gid and audio_gid in audio_groups:
                        a_text, a_final = proxy.fetch_text(audio_groups[audio_gid], self.headers)
                        self.audio_track = _parse_hls_media_playlist(a_text, a_final, proxy, self.headers)
            else:
                self.video_track = _parse_hls_media_playlist(text, final_url, proxy, self.headers)

            if self.video_track is None or not self.video_track.segments:
                self.raw_fallback_text = proxy._rewrite_hls_playlist(text, final_url, self.headers)

            self.loaded = True


class LocalMediaProxy:
    """Loopback-only HTTP proxy forwarding required headers and serving HLS slices."""

    def __init__(
        self,
        timeout_seconds: float = 30.0,
        *,
        allow_private_networks: bool = False,
    ) -> None:
        self._timeout_seconds = timeout_seconds
        self._allow_private_networks = allow_private_networks
        self._lock = threading.Lock()
        self._routes: dict[str, tuple[str, dict[str, str]]] = {}
        self._reverse_routes: dict[tuple[str, tuple[tuple[str, str], ...], str], str] = {}
        self._hls_sessions: dict[str, HlsStreamSession] = {}
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._client: httpx.Client | None = None
        self._bound_port: int | None = None
        self._closing = False

    @property
    def base_url(self) -> str:
        """Return the active loopback base URL, starting the server if needed."""
        self._ensure_started()
        assert self._bound_port is not None
        return f"http://127.0.0.1:{self._bound_port}"

    def _get_client(self) -> httpx.Client:
        self._ensure_started()
        with self._lock:
            if self._closing or self._client is None:
                raise RuntimeError("LocalMediaProxy is closed")
            return self._client

    def fetch_text(self, url: str, headers: dict[str, str] | None = None) -> tuple[str, str]:
        """Fetch UTF-8 playlist text via the pooled HTTP client with SSRF and size guards."""
        resp = safe_sync_fetch_bytes(
            self._get_client(),
            url,
            headers=dict(headers or {}),
            allow_private_networks=self._allow_private_networks,
            max_bytes=MAX_MANIFEST_BYTES,
        )
        if resp.exceeded_limit:
            raise ValueError("Playlist exceeds maximum allowed size")
        if resp.status_code >= 400:
            raise RuntimeError(f"Upstream HTTP {resp.status_code}")
        return resp.content.decode("utf-8", errors="replace"), resp.url

    def _ensure_started(self) -> None:
        with self._lock:
            if self._closing:
                raise RuntimeError("LocalMediaProxy is closed")
            if self._server is not None:
                return
            proxy = self
            bound_port_holder: dict[str, int | None] = {"port": None}

            class _ProxyHandler(BaseHTTPRequestHandler):
                protocol_version = "HTTP/1.1"

                def log_message(self, format: str, *args) -> None:  # noqa: A002
                    return

                def do_HEAD(self) -> None:  # noqa: N802
                    self._forward(send_body=False)

                def do_GET(self) -> None:  # noqa: N802
                    self._forward(send_body=True)

                def _validate_host_header(self) -> bool:
                    host_hdr = (self.headers.get("Host") or "").strip().lower()
                    port = bound_port_holder["port"]
                    if not port:
                        return False
                    return host_hdr in (f"127.0.0.1:{port}", f"localhost:{port}")

                def _forward(self, *, send_body: bool) -> None:
                    if not self._validate_host_header():
                        self._send_error_body(403, b"Forbidden: invalid Host header")
                        return

                    req_path = urlparse(self.path).path

                    if req_path.startswith("/hls/"):
                        self._handle_hls_route(req_path, send_body=send_body)
                        return

                    if not req_path.startswith("/media/"):
                        self._send_error_body(404, b"Not Found")
                        return

                    token = req_path[len("/media/") :]
                    entry = proxy._lookup(token)
                    if entry is None:
                        self._send_error_body(404, b"Unknown media token")
                        return

                    upstream_url, registered_headers = entry
                    out_headers = dict(registered_headers)
                    range_header = self.headers.get("Range")
                    if range_header:
                        out_headers["Range"] = range_header

                    try:
                        client = proxy._get_client()
                        if proxy._looks_like_hls(upstream_url):
                            resp = safe_sync_fetch_bytes(
                                client,
                                upstream_url,
                                headers=out_headers,
                                allow_private_networks=proxy._allow_private_networks,
                                max_bytes=MAX_MANIFEST_BYTES,
                            )
                            if resp.exceeded_limit:
                                self._send_error_body(502, b"Manifest exceeds maximum size")
                                return
                            if resp.status_code >= 400:
                                self._send_error_body(resp.status_code, resp.content)
                                return
                            rewritten = proxy._rewrite_hls_playlist(
                                resp.content.decode("utf-8", errors="replace"),
                                resp.url,
                                registered_headers,
                            ).encode("utf-8")
                            self._write_buffered_response(
                                200,
                                "application/vnd.apple.mpegurl",
                                rewritten,
                                send_body=send_body,
                            )
                            return

                        method = "GET" if send_body else "HEAD"
                        with safe_sync_open_stream(
                            client,
                            method,
                            upstream_url,
                            headers=out_headers,
                            allow_private_networks=proxy._allow_private_networks,
                        ) as resp:
                            ctype = resp.headers.get("Content-Type", "")
                            if send_body and "mpegurl" in ctype.lower():
                                buf = bytearray()
                                for chunk in resp.iter_bytes(65536):
                                    if not chunk:
                                        continue
                                    if len(buf) + len(chunk) > MAX_MANIFEST_BYTES:
                                        self._send_error_body(502, b"Manifest exceeds maximum size")
                                        return
                                    buf.extend(chunk)
                                raw_text = bytes(buf).decode("utf-8", errors="replace")
                                rewritten = proxy._rewrite_hls_playlist(
                                    raw_text,
                                    str(resp.url),
                                    registered_headers,
                                ).encode("utf-8")
                                self._write_buffered_response(
                                    resp.status_code,
                                    "application/vnd.apple.mpegurl",
                                    rewritten,
                                    send_body=True,
                                )
                                return

                            self.send_response(resp.status_code)
                            for header_name in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges"):
                                val = resp.headers.get(header_name)
                                if val is not None:
                                    self.send_header(header_name, val)
                            self.send_header("Connection", "close")
                            self.end_headers()

                            if send_body:
                                for chunk in resp.iter_bytes(65536):
                                    if chunk:
                                        self.wfile.write(chunk)
                    except UnsafeUrlError as exc:
                        try:
                            self._send_error_body(403, f"Blocked unsafe URL: {exc}".encode("utf-8"))
                        except (BrokenPipeError, ConnectionResetError):
                            return
                    except (BrokenPipeError, ConnectionResetError):
                        return
                    except Exception as exc:  # pragma: no cover - defensive error boundary
                        try:
                            self._send_error_body(502, f"Proxy error: {exc}".encode("utf-8"))
                        except (BrokenPipeError, ConnectionResetError):
                            return

                def _handle_hls_route(self, req_path: str, *, send_body: bool) -> None:
                    # Expected: /hls/<stream_id>/(slice|video|audio)/<idx>.m3u8
                    parts = req_path.strip("/").split("/")
                    if len(parts) != 4 or parts[0] != "hls" or not parts[3].endswith(".m3u8"):
                        self._send_error_body(404, b"Invalid HLS route")
                        return

                    stream_id, kind, idx_part = parts[1], parts[2], parts[3][:-5]
                    try:
                        idx = max(0, int(idx_part))
                    except ValueError:
                        self._send_error_body(404, b"Invalid slice index")
                        return

                    session = proxy.get_hls_session(stream_id)
                    if session is None:
                        self._send_error_body(404, b"Unknown HLS stream")
                        return

                    try:
                        session.ensure_loaded(proxy)
                        if session.raw_fallback_text is not None:
                            body_text = session.raw_fallback_text
                        elif kind == "audio":
                            if session.audio_track is None:
                                self._send_error_body(404, b"No audio track")
                                return
                            body_text = session.audio_track.render_slice(idx, proxy, session.headers)
                        elif kind == "video":
                            assert session.video_track is not None
                            body_text = session.video_track.render_slice(idx, proxy, session.headers)
                        elif kind == "slice":
                            assert session.video_track is not None
                            if session.audio_track is not None and session.audio_track.segments:
                                safe_idx = min(idx, len(session.video_track.segments) - 1)
                                start_ms = session.video_track.segments[safe_idx].start_ms
                                audio_idx = session.audio_track.segment_index_for_ms(start_ms)
                                bw = session.variant_bandwidth or 2_000_000
                                body_text = (
                                    "#EXTM3U\n"
                                    "#EXT-X-VERSION:3\n"
                                    f'#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="audio",NAME="Audio",'
                                    f'DEFAULT=YES,AUTOSELECT=YES,URI="{proxy.hls_audio_url(stream_id, audio_idx)}"\n'
                                    f'#EXT-X-STREAM-INF:BANDWIDTH={bw},AUDIO="audio"\n'
                                    f"{proxy.hls_video_url(stream_id, safe_idx)}\n"
                                )
                            else:
                                body_text = session.video_track.render_slice(idx, proxy, session.headers)
                        else:
                            self._send_error_body(404, b"Unknown HLS route kind")
                            return

                        self._write_buffered_response(
                            200,
                            "application/vnd.apple.mpegurl",
                            body_text.encode("utf-8"),
                            send_body=send_body,
                        )
                    except UnsafeUrlError as exc:
                        try:
                            self._send_error_body(403, f"Blocked unsafe URL: {exc}".encode("utf-8"))
                        except (BrokenPipeError, ConnectionResetError):
                            return
                    except (BrokenPipeError, ConnectionResetError):
                        return
                    except Exception as exc:  # pragma: no cover - defensive error boundary
                        try:
                            self._send_error_body(502, f"HLS proxy error: {exc}".encode("utf-8"))
                        except (BrokenPipeError, ConnectionResetError):
                            return

                def _write_buffered_response(
                    self,
                    status_code: int,
                    content_type: str,
                    body: bytes,
                    *,
                    send_body: bool,
                ) -> None:
                    self.send_response(status_code)
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Connection", "close")
                    self.end_headers()
                    if send_body:
                        self.wfile.write(body)

                def _send_error_body(self, status_code: int, body: bytes) -> None:
                    self.send_response(status_code)
                    self.send_header("Content-Type", "text/plain; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Connection", "close")
                    self.end_headers()
                    if self.command != "HEAD":
                        self.wfile.write(body)

            self._client = httpx.Client(
                follow_redirects=False,
                timeout=httpx.Timeout(connect=10.0, read=25.0, write=10.0, pool=10.0),
                limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
            )
            self._server = ThreadingHTTPServer(("127.0.0.1", 0), _ProxyHandler)
            self._server.daemon_threads = True
            self._bound_port = self._server.server_port
            bound_port_holder["port"] = self._bound_port
            self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
            self._thread.start()

    @staticmethod
    def _looks_like_hls(url: str) -> bool:
        return urlparse(url).path.lower().endswith(".m3u8")

    def _lookup(self, token: str) -> tuple[str, dict[str, str]] | None:
        with self._lock:
            return self._routes.get(token)

    def reset_routes(self) -> None:
        """Clear all registered media routes and HLS sessions without stopping the proxy."""
        with self._lock:
            self._routes.clear()
            self._reverse_routes.clear()
            self._hls_sessions.clear()

    def register(
        self,
        url: str,
        headers: dict[str, str] | None = None,
        *,
        default_ext: str = "",
    ) -> str:
        """Register an upstream URL and headers and return its extension-preserving proxy URL."""
        clean_url = validate_safe_url(url, allow_private_networks=self._allow_private_networks)
        self._ensure_started()
        header_dict = dict(headers or {})
        suffix = Path(urlparse(clean_url).path).suffix.lower()
        ext = suffix if suffix in _ALLOWED_MEDIA_EXTS else default_ext
        dedupe_key = (clean_url, tuple(sorted(header_dict.items())), ext)

        with self._lock:
            existing = self._reverse_routes.get(dedupe_key)
            if existing is not None:
                route_key = existing
            else:
                route_key = f"{secrets.token_urlsafe(16)}{ext}"
                self._routes[route_key] = (clean_url, header_dict)
                self._reverse_routes[dedupe_key] = route_key
        return f"{self.base_url}/media/{route_key}"

    def register_hls_stream(
        self,
        url: str,
        headers: dict[str, str] | None = None,
    ) -> tuple[str, str]:
        """Register an HLS stream session and return (stream_id, initial_slice_url)."""
        clean_url = validate_safe_url(url, allow_private_networks=self._allow_private_networks)
        self._ensure_started()
        stream_id = secrets.token_urlsafe(12)
        session = HlsStreamSession(
            stream_id=stream_id,
            source_url=clean_url,
            headers=dict(headers or {}),
        )
        with self._lock:
            self._hls_sessions[stream_id] = session
        return stream_id, self.hls_slice_url(stream_id, 0)

    def get_hls_session(self, stream_id: str) -> HlsStreamSession | None:
        """Return the registered HlsStreamSession for stream_id, if any."""
        with self._lock:
            return self._hls_sessions.get(stream_id)

    def hls_slice_url(self, stream_id: str, start_idx: int) -> str:
        """Return the loopback URL for an HLS virtual slice starting at start_idx."""
        return f"{self.base_url}/hls/{stream_id}/slice/{max(0, start_idx)}.m3u8"

    def hls_video_url(self, stream_id: str, start_idx: int) -> str:
        """Return the loopback URL for a video track slice starting at start_idx."""
        return f"{self.base_url}/hls/{stream_id}/video/{max(0, start_idx)}.m3u8"

    def hls_audio_url(self, stream_id: str, start_idx: int) -> str:
        """Return the loopback URL for an audio track slice starting at start_idx."""
        return f"{self.base_url}/hls/{stream_id}/audio/{max(0, start_idx)}.m3u8"

    def _rewrite_hls_playlist(
        self,
        playlist_text: str,
        base_url: str,
        headers: dict[str, str],
    ) -> str:
        lines: list[str] = []
        expect_playlist_uri = False
        for line_idx, raw_line in enumerate(playlist_text.splitlines()):
            if line_idx >= MAX_HLS_LINES:
                break
            stripped = raw_line.strip()
            if not stripped:
                lines.append(raw_line)
                continue
            if stripped.startswith("#"):
                if 'URI="' in raw_line:
                    if stripped.startswith("#EXT-X-KEY:") or stripped.startswith("#EXT-X-SESSION-KEY:"):
                        attr_ext = ".key"
                    elif stripped.startswith("#EXT-X-MAP:"):
                        attr_ext = ".mp4"
                    elif stripped.startswith("#EXT-X-MEDIA:") or stripped.startswith("#EXT-X-I-FRAME-STREAM-INF:"):
                        attr_ext = ".m3u8"
                    else:
                        attr_ext = ""
                    raw_line = _proxy_tag_uri(raw_line, base_url, self, headers, attr_ext)
                expect_playlist_uri = stripped.startswith("#EXT-X-STREAM-INF:")
                lines.append(raw_line)
                continue
            resolved = urljoin(base_url, stripped)
            default_ext = ".m3u8" if expect_playlist_uri else ".ts"
            expect_playlist_uri = False
            lines.append(self.register(resolved, headers, default_ext=default_ext))
        trailing = "\n" if playlist_text.endswith("\n") else ""
        return "\n".join(lines) + trailing

    def close(self) -> None:
        """Shut down the loopback proxy server, HTTP pool, and all registered routes."""
        with self._lock:
            self._closing = True
            server = self._server
            client = self._client
            self._server = None
            self._thread = None
            self._client = None
            self._bound_port = None
            self._routes.clear()
            self._reverse_routes.clear()
            self._hls_sessions.clear()
        if server is not None:
            server.shutdown()
            server.server_close()
        if client is not None:
            client.close()


class ClickableSeekSlider(QSlider):
    """Horizontal slider that jumps directly to the clicked track position."""

    seek_requested = pyqtSignal(int)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled() and self.maximum() > self.minimum():
            opt = QStyleOptionSlider()
            self.initStyleOption(opt)
            handle_rect = self.style().subControlRect(
                QStyle.ComplexControl.CC_Slider,
                opt,
                QStyle.SubControl.SC_SliderHandle,
                self,
            )
            if not handle_rect.contains(event.pos()):
                groove_rect = self.style().subControlRect(
                    QStyle.ComplexControl.CC_Slider,
                    opt,
                    QStyle.SubControl.SC_SliderGroove,
                    self,
                )
                span = max(1, groove_rect.width() - handle_rect.width())
                pos_in_span = event.pos().x() - groove_rect.x() - (handle_rect.width() // 2)
                value = QStyle.sliderValueFromPosition(
                    self.minimum(),
                    self.maximum(),
                    pos_in_span,
                    span,
                    opt.upsideDown,
                )
                self.setValue(value)
                self.seek_requested.emit(value)
                event.accept()
                return
        super().mousePressEvent(event)


class _FullscreenPlayerWindow(QWidget):
    """Top-level fullscreen container hosting the player surface and keyboard shortcuts."""

    def __init__(self, owner: MediaPlayerWidget) -> None:
        super().__init__(None, Qt.WindowType.Window)
        self._owner = owner
        self.setObjectName("fullscreenHost")
        self.setWindowTitle("Media Player — Fullscreen")
        self.setMouseTracking(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

    def _is_fullscreen_target(self, obj: object) -> bool:
        if isinstance(obj, QWidget):
            return obj is self or obj.window() is self
        if isinstance(obj, QWindow):
            host_handle = self.windowHandle()
            if host_handle is None:
                return False
            return MediaPlayerWidget._is_descendant_window(obj, host_handle)
        return False

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        etype = event.type()
        if etype in _FS_POINTER_MOVE_EVENTS and self._is_fullscreen_target(obj):
            global_pos = event.globalPosition().toPoint() if hasattr(event, "globalPosition") else QCursor.pos()
            self._owner._on_fullscreen_pointer_move(global_pos)
        elif etype in _FS_DIRECT_ACTIVITY_EVENTS and self._is_fullscreen_target(obj):
            self._owner._on_fullscreen_activity()
        elif etype == QEvent.Type.KeyPress and self._is_fullscreen_target(obj):
            if event.key() not in (Qt.Key.Key_Escape, Qt.Key.Key_F):
                self._owner._on_fullscreen_activity()
        return False

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        key = event.key()
        if key in (Qt.Key.Key_Escape, Qt.Key.Key_F):
            self._owner.exit_fullscreen()
            event.accept()
            return
        if key == Qt.Key.Key_Space:
            self._owner._on_fullscreen_activity()
            self._owner.toggle_play_pause()
            event.accept()
            return
        if key == Qt.Key.Key_Left:
            self._owner._on_fullscreen_activity()
            self._owner.seek_backward_10s()
            event.accept()
            return
        if key == Qt.Key.Key_Right:
            self._owner._on_fullscreen_activity()
            self._owner.seek_forward_10s()
            event.accept()
            return
        if key == Qt.Key.Key_M:
            self._owner._on_fullscreen_activity()
            self._owner.toggle_mute()
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._owner.exit_fullscreen()
        super().closeEvent(event)


class MediaPlayerWidget(QWidget):
    """Integrated PyQt6 media player with Play/Pause, Stop, -10s/+10s, Mute, seek, volume, and Fullscreen."""

    local_playback_progress = pyqtSignal(str, int, int)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        allow_private_networks: bool = False,
        fullscreen_hide_delay_ms: int = FULLSCREEN_CONTROLS_HIDE_DELAY_MS,
    ) -> None:
        super().__init__(parent)
        self._allow_private_networks = allow_private_networks
        self._fullscreen_hide_delay_ms = max(1, int(fullscreen_hide_delay_ms))
        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.video_widget = QVideoWidget()
        self.video_widget.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
        self.video_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.video_widget.installEventFilter(self)

        self.player.setAudioOutput(self.audio_output)
        self.player.setVideoOutput(self.video_widget)
        self.audio_output.setVolume(0.8)
        self.audio_output.setMuted(False)

        self._proxy = LocalMediaProxy(allow_private_networks=allow_private_networks)
        self._sources: list[MediaSource] = []
        self._pending_source: MediaSource | None = None
        self._source_applied = False
        self._is_seeking = False

        self._current_local_path: str | None = None
        self._pending_local_seek_ms: int = 0
        self._last_progress_emit_time: float = 0.0

        self._active_hls_id: str | None = None
        self._hls_offset_ms = 0
        self._hls_total_duration_ms = 0
        self._hls_seek_in_progress = False
        self._hls_resume_after_seek = False
        self._hls_reset_to_start = False

        self._fullscreen_window: _FullscreenPlayerWindow | None = None
        self._last_fs_mouse_global_pos: QPoint | None = None
        self._fullscreen_controls_timer = QTimer(self)
        self._fullscreen_controls_timer.setSingleShot(True)
        self._fullscreen_controls_timer.setInterval(self._fullscreen_hide_delay_ms)
        self._fullscreen_controls_timer.timeout.connect(self._on_fullscreen_controls_timeout)

        self._build_ui()
        self._connect_signals()

    def _build_ui(self) -> None:
        self._main_layout = QVBoxLayout(self)
        self._main_layout.setContentsMargins(0, 4, 0, 0)
        self._main_layout.setSpacing(10)

        # Top source selector bar
        top_bar = QHBoxLayout()
        top_bar.setSpacing(8)

        self.source_combo = QComboBox()
        self.source_combo.setObjectName("playerSourceCombo")
        self.source_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.source_combo.addItem("No media source selected")
        self.source_combo.setEnabled(False)
        top_bar.addWidget(self.source_combo, stretch=1)

        self.open_file_btn = QPushButton("Open File...")
        self.open_file_btn.setObjectName("smallBtn")
        self.open_file_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        top_bar.addWidget(self.open_file_btn)

        self.state_badge = QLabel("Idle")
        self.state_badge.setObjectName("playerStateBadge")
        top_bar.addWidget(self.state_badge)
        self._main_layout.addLayout(top_bar)

        # Dockable surface (video + seek bar + controls) that also moves into fullscreen
        self.player_surface = QWidget()
        self.player_surface.setObjectName("playerSurface")
        self.player_surface_layout = QVBoxLayout(self.player_surface)
        self.player_surface_layout.setContentsMargins(0, 0, 0, 0)
        self.player_surface_layout.setSpacing(10)

        # Video display viewport
        video_frame = QFrame()
        video_frame.setObjectName("videoFrame")
        video_frame.setMinimumHeight(240)
        video_frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.video_frame = video_frame
        frame_layout = QVBoxLayout(video_frame)
        frame_layout.setContentsMargins(2, 2, 2, 2)

        self.video_stack = QStackedWidget()
        placeholder_page = QWidget()
        placeholder_page.setObjectName("videoPlaceholder")
        ph_layout = QVBoxLayout(placeholder_page)
        ph_layout.setContentsMargins(16, 16, 16, 16)
        self.placeholder_label = QLabel(
            "No media loaded\nSelect a detected source or open a local video file to play."
        )
        self.placeholder_label.setObjectName("emptyState")
        self.placeholder_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.placeholder_label.setWordWrap(True)
        ph_layout.addWidget(self.placeholder_label)

        self.video_stack.addWidget(placeholder_page)
        self.video_stack.addWidget(self.video_widget)
        frame_layout.addWidget(self.video_stack)
        self.player_surface_layout.addWidget(video_frame, stretch=1)

        # Controls container (seek bar + transport controls) for atomic fullscreen auto-hide
        self.controls_container = QWidget()
        self.controls_container.setObjectName("playerControlsContainer")
        controls_container_layout = QVBoxLayout(self.controls_container)
        controls_container_layout.setContentsMargins(0, 0, 0, 0)
        controls_container_layout.setSpacing(10)

        # Seek bar row
        seek_row = QHBoxLayout()
        seek_row.setSpacing(10)

        self.elapsed_label = QLabel("00:00")
        self.elapsed_label.setObjectName("timeLabel")
        seek_row.addWidget(self.elapsed_label)

        self.seek_slider = ClickableSeekSlider(Qt.Orientation.Horizontal)
        self.seek_slider.setObjectName("seekSlider")
        self.seek_slider.setRange(0, 0)
        self.seek_slider.setEnabled(False)
        seek_row.addWidget(self.seek_slider, stretch=1)

        self.duration_label = QLabel("00:00")
        self.duration_label.setObjectName("timeLabel")
        seek_row.addWidget(self.duration_label)
        controls_container_layout.addLayout(seek_row)

        # Transport, volume, and fullscreen controls bar
        controls_bar = QFrame()
        controls_bar.setObjectName("playerControlsBar")
        self.controls_bar = controls_bar
        ctrl_layout = QHBoxLayout(controls_bar)
        ctrl_layout.setContentsMargins(10, 8, 10, 8)
        ctrl_layout.setSpacing(8)

        self.play_pause_btn = QPushButton("Play")
        self.play_pause_btn.setObjectName("playerPrimaryBtn")
        self.play_pause_btn.setToolTip("Play / Pause")
        self.play_pause_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setObjectName("playerBtn")
        self.stop_btn.setToolTip("Stop")
        self.stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        self.back_10s_btn = QPushButton("-10s")
        self.back_10s_btn.setObjectName("playerBtn")
        self.back_10s_btn.setToolTip("Seek backward 10 seconds")
        self.back_10s_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        self.fwd_10s_btn = QPushButton("+10s")
        self.fwd_10s_btn.setObjectName("playerBtn")
        self.fwd_10s_btn.setToolTip("Seek forward 10 seconds")
        self.fwd_10s_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        for btn in (
            self.play_pause_btn,
            self.stop_btn,
            self.back_10s_btn,
            self.fwd_10s_btn,
        ):
            ctrl_layout.addWidget(btn)

        ctrl_layout.addStretch(1)

        self.mute_btn = QPushButton("Mute")
        self.mute_btn.setObjectName("playerToggleBtn")
        self.mute_btn.setCheckable(True)
        self.mute_btn.setToolTip("Mute / Unmute")
        self.mute_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        ctrl_layout.addWidget(self.mute_btn)

        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setObjectName("volumeSlider")
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(80)
        self.volume_slider.setFixedWidth(90)
        self.volume_slider.setToolTip("Volume")
        ctrl_layout.addWidget(self.volume_slider)

        self.volume_label = QLabel("80%")
        self.volume_label.setObjectName("timeLabel")
        self.volume_label.setFixedWidth(36)
        self.volume_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        ctrl_layout.addWidget(self.volume_label)

        self.fullscreen_btn = QPushButton("Fullscreen")
        self.fullscreen_btn.setObjectName("playerFsBtn")
        self.fullscreen_btn.setCheckable(True)
        self.fullscreen_btn.setToolTip("Toggle fullscreen (Esc to exit)")
        self.fullscreen_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        ctrl_layout.addWidget(self.fullscreen_btn)

        controls_container_layout.addWidget(controls_bar)
        self.player_surface_layout.addWidget(self.controls_container)
        self._surface_layout_index = self._main_layout.count()
        self._main_layout.addWidget(self.player_surface, stretch=1)

        self.info_label = QLabel("Ready to play extracted sources or local video files.")
        self.info_label.setObjectName("playerInfo")
        self.info_label.setWordWrap(True)
        self._main_layout.addWidget(self.info_label)

    def _connect_signals(self) -> None:
        self.open_file_btn.clicked.connect(self._open_file_dialog)
        self.source_combo.currentIndexChanged.connect(self._on_combo_changed)

        self.play_pause_btn.clicked.connect(self.toggle_play_pause)
        self.stop_btn.clicked.connect(self.stop)
        self.back_10s_btn.clicked.connect(self.seek_backward_10s)
        self.fwd_10s_btn.clicked.connect(self.seek_forward_10s)
        self.mute_btn.clicked.connect(self.set_muted)
        self.volume_slider.valueChanged.connect(self.set_volume)
        self.fullscreen_btn.clicked.connect(self.set_fullscreen)

        self.seek_slider.sliderPressed.connect(self._on_seek_pressed)
        self.seek_slider.sliderMoved.connect(self._on_seek_moved)
        self.seek_slider.sliderReleased.connect(self._on_seek_released)
        self.seek_slider.seek_requested.connect(self.seek_to)

        self.player.positionChanged.connect(self._on_position_changed)
        self.player.durationChanged.connect(self._on_duration_changed)
        self.player.playbackStateChanged.connect(self._on_playback_state_changed)
        self.player.mediaStatusChanged.connect(self._on_media_status_changed)
        self.player.errorOccurred.connect(self._on_player_error)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self.video_widget and event.type() == QEvent.Type.MouseButtonDblClick:
            self.toggle_fullscreen()
            return True
        return super().eventFilter(obj, event)

    def is_fullscreen(self) -> bool:
        """Return True while the player surface is displayed in fullscreen mode."""
        return self._fullscreen_window is not None

    @staticmethod
    def _is_descendant_window(win: QWindow, ancestor: QWindow) -> bool:
        cur: QWindow | None = win
        while cur is not None:
            if cur is ancestor:
                return True
            cur = cur.parent()
        return False

    def _enable_fullscreen_mouse_tracking(self) -> None:
        self.player_surface.setMouseTracking(True)
        for child in self.player_surface.findChildren(QWidget):
            child.setMouseTracking(True)

    def _is_interacting_with_controls(self) -> bool:
        return self._is_seeking or self.seek_slider.isSliderDown() or self.volume_slider.isSliderDown()

    def _set_fullscreen_cursor_hidden(self, hidden: bool) -> None:
        fs_win = self._fullscreen_window
        targets: list[QWidget] = [self.player_surface, self.video_widget]
        if fs_win is not None:
            targets.append(fs_win)
        for widget in targets:
            if hidden:
                widget.setCursor(Qt.CursorShape.BlankCursor)
            else:
                widget.unsetCursor()

        app = QApplication.instance()
        host_handle = fs_win.windowHandle() if fs_win is not None else None
        if app is not None and host_handle is not None:
            for win in app.allWindows():
                if self._is_descendant_window(win, host_handle):
                    if hidden:
                        win.setCursor(Qt.CursorShape.BlankCursor)
                    else:
                        win.unsetCursor()

    def _set_fullscreen_controls_visible(self, visible: bool) -> None:
        self.controls_container.setVisible(visible)
        if self.is_fullscreen():
            if visible:
                self.player_surface_layout.setContentsMargins(12, 12, 12, 12)
            else:
                self.player_surface_layout.setContentsMargins(0, 0, 0, 0)
            self._set_fullscreen_cursor_hidden(not visible)
            if not visible and self._fullscreen_window is not None:
                self._fullscreen_window.setFocus(Qt.FocusReason.OtherFocusReason)
        else:
            self.controls_container.setVisible(True)
            self.player_surface_layout.setContentsMargins(0, 0, 0, 0)
            self._set_fullscreen_cursor_hidden(False)

    def _on_fullscreen_pointer_move(self, global_pos: QPoint) -> None:
        if not self.is_fullscreen():
            return
        if self._last_fs_mouse_global_pos is not None and global_pos == self._last_fs_mouse_global_pos:
            return
        self._last_fs_mouse_global_pos = QPoint(global_pos)
        self._on_fullscreen_activity()

    def _on_fullscreen_activity(self) -> None:
        if not self.is_fullscreen():
            return
        if not self.controls_container.isVisible():
            self._set_fullscreen_controls_visible(True)
        self._fullscreen_controls_timer.start(self._fullscreen_hide_delay_ms)

    def _on_fullscreen_controls_timeout(self) -> None:
        if not self.is_fullscreen():
            return
        if self._is_interacting_with_controls():
            self._fullscreen_controls_timer.start(self._fullscreen_hide_delay_ms)
            return
        self._set_fullscreen_controls_visible(False)

    def enter_fullscreen(self) -> None:
        """Detach the player surface (video + controls) into a fullscreen window."""
        if self._fullscreen_window is not None:
            return

        host_style = ""
        top_win = self.window()
        if top_win is not None:
            host_style = top_win.styleSheet()
        if not host_style:
            host_style = _FALLBACK_FULLSCREEN_STYLESHEET

        fs_win = _FullscreenPlayerWindow(self)
        fs_win.setStyleSheet(host_style)

        self._enable_fullscreen_mouse_tracking()
        self.controls_container.setVisible(True)
        self._main_layout.removeWidget(self.player_surface)
        self.player_surface_layout.setContentsMargins(12, 12, 12, 12)
        fs_win.layout().addWidget(self.player_surface)

        self._fullscreen_window = fs_win
        self._last_fs_mouse_global_pos = QCursor.pos()
        self._sync_fullscreen_button(True)
        fs_win.showFullScreen()
        fs_win.setFocus(Qt.FocusReason.OtherFocusReason)
        self._set_fullscreen_cursor_hidden(False)

        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(fs_win)
        self._fullscreen_controls_timer.start(self._fullscreen_hide_delay_ms)

    def exit_fullscreen(self) -> None:
        """Restore the player surface back into its docked layout."""
        fs_win = self._fullscreen_window
        if fs_win is None:
            return

        self._fullscreen_controls_timer.stop()
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(fs_win)
        self._set_fullscreen_cursor_hidden(False)
        self._fullscreen_window = None
        self._last_fs_mouse_global_pos = None

        fs_win.layout().removeWidget(self.player_surface)
        self.controls_container.setVisible(True)
        self.player_surface_layout.setContentsMargins(0, 0, 0, 0)
        self._main_layout.insertWidget(self._surface_layout_index, self.player_surface, stretch=1)
        fs_win.hide()
        fs_win.deleteLater()
        self._sync_fullscreen_button(False)

    def set_fullscreen(self, enabled: bool) -> None:
        """Enter or exit fullscreen mode."""
        if enabled:
            self.enter_fullscreen()
        else:
            self.exit_fullscreen()

    def toggle_fullscreen(self) -> None:
        """Toggle between docked and fullscreen player mode."""
        self.set_fullscreen(not self.is_fullscreen())

    def set_fullscreen_hide_delay_ms(self, delay_ms: int) -> None:
        """Update the fullscreen controls inactivity timeout in milliseconds."""
        self._fullscreen_hide_delay_ms = max(500, int(delay_ms))
        self._fullscreen_controls_timer.setInterval(self._fullscreen_hide_delay_ms)
        if self.is_fullscreen() and self._fullscreen_controls_timer.isActive():
            self._fullscreen_controls_timer.start(self._fullscreen_hide_delay_ms)

    def _sync_fullscreen_button(self, active: bool) -> None:
        self.fullscreen_btn.blockSignals(True)
        self.fullscreen_btn.setChecked(active)
        self.fullscreen_btn.setText("Exit Fullscreen" if active else "Fullscreen")
        self.fullscreen_btn.blockSignals(False)

    def _sync_play_pause_button(self, playing: bool) -> None:
        self.play_pause_btn.setText("Pause" if playing else "Play")
        self.play_pause_btn.setToolTip("Pause" if playing else "Play")

    def _emit_local_progress(
        self,
        *,
        force: bool = False,
        position_override: int | None = None,
    ) -> None:
        if self._current_local_path is None:
            return
        if self._pending_local_seek_ms > 0 and position_override is None:
            return
        now = time.monotonic()
        if not force and (now - self._last_progress_emit_time) < 2.0:
            return
        pos = max(0, int(position_override)) if position_override is not None else self.current_position_ms()
        dur = self.total_duration_ms()
        if pos > 0 or position_override is not None:
            self._last_progress_emit_time = now
            self.local_playback_progress.emit(self._current_local_path, pos, dur)

    def _apply_pending_local_seek(self) -> None:
        if self._pending_local_seek_ms <= 0:
            return
        status = self.player.mediaStatus()
        dur = self.total_duration_ms()
        if dur <= 0 and status not in (
            QMediaPlayer.MediaStatus.LoadedMedia,
            QMediaPlayer.MediaStatus.BufferedMedia,
        ):
            return
        target = self._pending_local_seek_ms
        if dur > 0:
            target = min(target, dur)
        self._pending_local_seek_ms = 0
        self.player.setPosition(target)
        self.seek_slider.setValue(target)
        self.elapsed_label.setText(format_time_ms(target))

    def set_sources(self, sources: list[MediaSource]) -> None:
        """Populate the detected source dropdown without starting network playback."""
        self._emit_local_progress(force=True)
        self._current_local_path = None
        self._pending_local_seek_ms = 0
        self.player.stop()
        self.player.setSource(QUrl())
        self._proxy.reset_routes()
        self._sources = list(sources)
        self._source_applied = False
        self._clear_hls_state()
        self._reset_timeline()
        self._sync_play_pause_button(False)

        self.source_combo.blockSignals(True)
        self.source_combo.clear()
        if self._sources:
            for idx, src in enumerate(self._sources):
                self.source_combo.addItem(_format_source_label(idx, src))
            self.source_combo.setCurrentIndex(0)
            self.source_combo.setEnabled(True)
            self._pending_source = self._sources[0]
            self.video_stack.setCurrentIndex(0)
            self.state_badge.setText("Ready")
            self.info_label.setText(
                f"Loaded {len(self._sources)} detected source{'s' if len(self._sources) != 1 else ''}. "
                "Press Play to start playback."
            )
        else:
            self.source_combo.addItem("No media source selected")
            self.source_combo.setEnabled(False)
            self._pending_source = None
            self.video_stack.setCurrentIndex(0)
            self.state_badge.setText("Idle")
            self.info_label.setText("Ready to play extracted sources or local video files.")
        self.source_combo.blockSignals(False)

    def load_source(self, source: MediaSource, *, auto_play: bool = False) -> None:
        """Load a specific MediaSource into the player, proxying custom headers or HLS streams."""
        self._pending_source = source
        if source in self._sources:
            idx = self._sources.index(source)
            self.source_combo.blockSignals(True)
            self.source_combo.setCurrentIndex(idx)
            self.source_combo.blockSignals(False)
        else:
            self._sources.append(source)
            self.source_combo.blockSignals(True)
            if not self.source_combo.isEnabled():
                self.source_combo.clear()
                self.source_combo.setEnabled(True)
            self.source_combo.addItem(_format_source_label(len(self._sources) - 1, source))
            self.source_combo.setCurrentIndex(len(self._sources) - 1)
            self.source_combo.blockSignals(False)

        title = f"{source.media_format.value} ({source.resolution})"
        is_hls = source.media_format == MediaFormat.HLS or LocalMediaProxy._looks_like_hls(source.url)
        self.load_url(
            source.url,
            title=title,
            headers=source.required_headers_dict or None,
            auto_play=auto_play,
            is_hls=is_hls,
        )

    def load_url(
        self,
        url: str,
        *,
        title: str = "",
        headers: dict[str, str] | None = None,
        auto_play: bool = False,
        is_hls: bool | None = None,
    ) -> None:
        """Load a validated http(s) URL into QMediaPlayer, routing HLS/headered streams through LocalMediaProxy."""
        self._emit_local_progress(force=True)
        self._current_local_path = None
        self._pending_local_seek_ms = 0
        self.player.stop()
        self._reset_timeline()
        self._clear_hls_state()

        try:
            if not is_http_url(url):
                raise UnsafeUrlError(f"Unsupported URL scheme for remote playback: {url!r}")
            clean_url = validate_safe_url(
                url, allow_private_networks=self._allow_private_networks
            )
        except UnsafeUrlError as exc:
            self._source_applied = False
            self.video_stack.setCurrentIndex(0)
            self.state_badge.setText("Blocked")
            self.info_label.setText(f"Blocked unsafe media URL: {exc}")
            return

        use_hls_proxy = bool(is_hls) or LocalMediaProxy._looks_like_hls(clean_url)

        if use_hls_proxy:
            stream_id, effective_url = self._proxy.register_hls_stream(clean_url, headers)
            self._active_hls_id = stream_id
        elif headers:
            effective_url = self._proxy.register(clean_url, headers)
        else:
            effective_url = clean_url

        self._source_applied = True
        self.video_stack.setCurrentIndex(1)
        self.player.setSource(QUrl(effective_url))
        display = title or clean_url
        self.state_badge.setText("Loading" if auto_play else "Ready")
        self.info_label.setText(f"Source: {display}")

        if auto_play:
            self.player.play()

    def load_local_file(
        self,
        path: str | Path,
        *,
        auto_play: bool = True,
        start_position_ms: int = 0,
        title: str | None = None,
    ) -> None:
        """Load a local video or audio file into QMediaPlayer."""
        self._emit_local_progress(force=True)
        file_path = Path(path).resolve()
        self.player.stop()
        self._reset_timeline()
        self._clear_hls_state()
        self._pending_source = None
        self._source_applied = True
        self._current_local_path = str(file_path)
        self._pending_local_seek_ms = max(0, int(start_position_ms))
        self._last_progress_emit_time = 0.0
        self.video_stack.setCurrentIndex(1)
        self.player.setSource(QUrl.fromLocalFile(str(file_path)))
        self.state_badge.setText("Loading" if auto_play else "Ready")
        self.info_label.setText(f"Library: {title}" if title else f"Local file: {file_path.name}")

        if auto_play:
            self.player.play()

    def play(self) -> None:
        """Start or resume playback, applying the pending detected source if needed."""
        if not self._source_applied:
            if self._pending_source is not None:
                self.load_source(self._pending_source, auto_play=True)
                return
            self.info_label.setText("Select a detected source or open a local file first.")
            return

        if self._hls_reset_to_start and self._active_hls_id is not None:
            self._hls_reset_to_start = False
            self._hls_offset_ms = 0
            self.player.setSource(QUrl(self._proxy.hls_slice_url(self._active_hls_id, 0)))

        self.video_stack.setCurrentIndex(1)
        self.player.play()

    def pause(self) -> None:
        """Pause playback."""
        self.player.pause()
        self._emit_local_progress(force=True)

    def toggle_play_pause(self) -> None:
        """Toggle between Play and Pause using the single Play/Pause button."""
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.pause()
        else:
            self.play()

    def stop(self) -> None:
        """Stop playback and reset the playhead to 00:00."""
        self._emit_local_progress(force=True)
        self._hls_offset_ms = 0
        self._hls_seek_in_progress = False
        self._hls_resume_after_seek = False
        self._hls_reset_to_start = bool(self._active_hls_id)
        self.player.stop()
        self.seek_slider.setValue(0)
        self.elapsed_label.setText("00:00")
        self._sync_play_pause_button(False)

    def current_position_ms(self) -> int:
        """Return the current timeline position in milliseconds (accounting for HLS slice offsets)."""
        if self._hls_seek_in_progress:
            return self._hls_offset_ms
        return max(0, self._hls_offset_ms + self.player.position())

    def total_duration_ms(self) -> int:
        """Return the total media duration in milliseconds."""
        if self._hls_total_duration_ms > 0:
            return self._hls_total_duration_ms
        return max(0, self.player.duration())

    def seek_to(self, target_ms: int) -> None:
        """Seek to an absolute timestamp, using virtual HLS playlist slicing for VOD .m3u8 streams."""
        target = max(0, int(target_ms))
        total_dur = self.total_duration_ms()
        if total_dur > 0:
            target = min(total_dur, target)

        if self._active_hls_id is not None:
            session = self._proxy.get_hls_session(self._active_hls_id)
            if (
                session is not None
                and session.loaded
                and session.video_track is not None
                and session.video_track.is_vod
                and session.video_track.segments
            ):
                seg_idx = session.video_track.segment_index_for_ms(target)
                slice_start_ms = session.video_track.segments[seg_idx].start_ms
                should_play = (
                    self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
                    or self._hls_resume_after_seek
                )

                self._hls_seek_in_progress = False
                self._hls_resume_after_seek = False
                self.player.stop()

                self._hls_offset_ms = slice_start_ms
                self._hls_total_duration_ms = session.video_track.total_duration_ms
                self._hls_seek_in_progress = True
                self._hls_resume_after_seek = should_play
                self._hls_reset_to_start = False

                self.seek_slider.setRange(0, self._hls_total_duration_ms)
                self.seek_slider.setEnabled(self._hls_total_duration_ms > 0)
                self.seek_slider.setValue(slice_start_ms)
                self.elapsed_label.setText(format_time_ms(slice_start_ms))
                self.duration_label.setText(format_time_ms(self._hls_total_duration_ms))
                self.state_badge.setText("Buffering" if should_play else "Paused")
                self._sync_play_pause_button(should_play)

                self.player.setSource(QUrl(self._proxy.hls_slice_url(self._active_hls_id, seg_idx)))
                if should_play:
                    self.player.play()
                return

        self.player.setPosition(target)
        self.seek_slider.setValue(target)
        self.elapsed_label.setText(format_time_ms(target))

    def seek_relative(self, delta_ms: int) -> None:
        """Seek forward or backward by delta_ms milliseconds, clamped to [0, duration]."""
        self.seek_to(self.current_position_ms() + delta_ms)

    def seek_backward_10s(self) -> None:
        """Jump backward 10 seconds."""
        self.seek_relative(-SEEK_STEP_MS)

    def seek_forward_10s(self) -> None:
        """Jump forward 10 seconds."""
        self.seek_relative(SEEK_STEP_MS)

    def set_muted(self, muted: bool) -> None:
        """Set mute state and keep the mute button synchronized."""
        muted_bool = bool(muted)
        self.audio_output.setMuted(muted_bool)
        self.mute_btn.blockSignals(True)
        self.mute_btn.setChecked(muted_bool)
        self.mute_btn.setText("Unmute" if muted_bool else "Mute")
        self.mute_btn.blockSignals(False)

    def toggle_mute(self) -> None:
        """Toggle mute state."""
        self.set_muted(not self.audio_output.isMuted())

    def set_volume(self, percent: int) -> None:
        """Set audio output volume from an integer percentage (0-100)."""
        clamped = max(0, min(100, int(percent)))
        self.audio_output.setVolume(clamped / 100.0)
        self.volume_slider.blockSignals(True)
        self.volume_slider.setValue(clamped)
        self.volume_slider.blockSignals(False)
        self.volume_label.setText(f"{clamped}%")

    def clear(self) -> None:
        """Stop playback and reset the media player back to its idle state."""
        self._emit_local_progress(force=True)
        self._current_local_path = None
        self._pending_local_seek_ms = 0
        self.exit_fullscreen()
        self.player.stop()
        self.player.setSource(QUrl())
        self._proxy.reset_routes()
        self._sources.clear()
        self._pending_source = None
        self._source_applied = False
        self._clear_hls_state()
        self._reset_timeline()
        self._sync_play_pause_button(False)

        self.source_combo.blockSignals(True)
        self.source_combo.clear()
        self.source_combo.addItem("No media source selected")
        self.source_combo.setEnabled(False)
        self.source_combo.blockSignals(False)

        self.video_stack.setCurrentIndex(0)
        self.state_badge.setText("Idle")
        self.info_label.setText("Ready to play extracted sources or local video files.")

    def cleanup(self) -> None:
        """Exit fullscreen, stop playback, detach media source, and close the local header proxy."""
        self._emit_local_progress(force=True)
        self._current_local_path = None
        self._pending_local_seek_ms = 0
        self.exit_fullscreen()
        self.player.stop()
        self.player.setSource(QUrl())
        self._clear_hls_state()
        self._proxy.close()

    def _clear_hls_state(self) -> None:
        self._active_hls_id = None
        self._hls_offset_ms = 0
        self._hls_total_duration_ms = 0
        self._hls_seek_in_progress = False
        self._hls_resume_after_seek = False
        self._hls_reset_to_start = False

    def _reset_timeline(self) -> None:
        self._is_seeking = False
        self.seek_slider.setRange(0, 0)
        self.seek_slider.setValue(0)
        self.seek_slider.setEnabled(False)
        self.elapsed_label.setText("00:00")
        self.duration_label.setText("00:00")

    def _open_file_dialog(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Open Video or Audio File",
            "",
            _VIDEO_FILE_FILTER,
        )
        if path_str:
            self.load_local_file(path_str, auto_play=True)

    def _on_combo_changed(self, index: int) -> None:
        if 0 <= index < len(self._sources):
            was_playing = self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
            self._pending_source = self._sources[index]
            self._source_applied = False
            self._clear_hls_state()
            self.player.stop()
            if was_playing:
                self.load_source(self._pending_source, auto_play=True)

    def _on_seek_pressed(self) -> None:
        self._is_seeking = True

    def _on_seek_moved(self, position: int) -> None:
        self.elapsed_label.setText(format_time_ms(position))

    def _on_seek_released(self) -> None:
        self._is_seeking = False
        self.seek_to(self.seek_slider.value())

    def _on_position_changed(self, position: int) -> None:
        if self._is_seeking:
            return
        if self._hls_seek_in_progress and position == 0:
            return
        virtual_pos = max(0, self._hls_offset_ms + position)
        self.seek_slider.setValue(virtual_pos)
        self.elapsed_label.setText(format_time_ms(virtual_pos))
        self._emit_local_progress(force=False)

    def _on_duration_changed(self, duration: int) -> None:
        safe_duration = max(0, duration)
        if self._active_hls_id is not None:
            session = self._proxy.get_hls_session(self._active_hls_id)
            if (
                session is not None
                and session.loaded
                and session.video_track is not None
                and session.video_track.total_duration_ms > 0
            ):
                self._hls_total_duration_ms = session.video_track.total_duration_ms
                safe_duration = self._hls_total_duration_ms

        self.seek_slider.setRange(0, safe_duration)
        self.seek_slider.setEnabled(safe_duration > 0)
        self.duration_label.setText(format_time_ms(safe_duration))
        self._apply_pending_local_seek()

    def _on_playback_state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self._sync_play_pause_button(True)
            self.state_badge.setText("Playing")
        elif state == QMediaPlayer.PlaybackState.PausedState:
            self._sync_play_pause_button(False)
            self.state_badge.setText("Paused")
        else:
            if self._hls_seek_in_progress:
                self._sync_play_pause_button(self._hls_resume_after_seek)
                return
            self._sync_play_pause_button(False)
            if self._source_applied:
                self.state_badge.setText("Stopped")
            elif self._pending_source is not None:
                self.state_badge.setText("Ready")
            else:
                self.state_badge.setText("Idle")

    def _resume_hls_after_seek(self) -> None:
        if (
            self._hls_resume_after_seek
            and self._active_hls_id is not None
            and self.player.playbackState() != QMediaPlayer.PlaybackState.PlayingState
        ):
            self.player.play()

    def _on_media_status_changed(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.MediaStatus.LoadingMedia:
            self.state_badge.setText("Loading")
        elif status == QMediaPlayer.MediaStatus.BufferingMedia:
            self.state_badge.setText("Buffering")
        elif status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.state_badge.setText("Ended")
            final_pos = max(self.total_duration_ms(), self.current_position_ms())
            self._emit_local_progress(force=True, position_override=final_pos)

        if status in (
            QMediaPlayer.MediaStatus.LoadedMedia,
            QMediaPlayer.MediaStatus.BufferedMedia,
        ):
            self._apply_pending_local_seek()

        if self._hls_seek_in_progress and status in (
            QMediaPlayer.MediaStatus.LoadedMedia,
            QMediaPlayer.MediaStatus.BufferedMedia,
        ):
            self._hls_seek_in_progress = False
            if (
                self._hls_resume_after_seek
                and self.player.playbackState() != QMediaPlayer.PlaybackState.PlayingState
            ):
                QTimer.singleShot(0, self._resume_hls_after_seek)
            if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                self.state_badge.setText("Playing")

    def _on_player_error(self, error: QMediaPlayer.Error, error_string: str) -> None:
        if error != QMediaPlayer.Error.NoError:
            self._hls_seek_in_progress = False
            self._hls_resume_after_seek = False
            self.state_badge.setText("Error")
            self.info_label.setText(f"Playback error: {error_string or error.name}")

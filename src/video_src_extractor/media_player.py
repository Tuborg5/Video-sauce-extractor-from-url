"""Integrated PyQt6 media player widget and local header-forwarding proxy."""

from __future__ import annotations

import re
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx
from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
from PyQt6.QtMultimediaWidgets import QVideoWidget
from PyQt6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .models import MediaSource

SEEK_STEP_MS = 10_000

_EXT_URI_RE = re.compile(r'URI="([^"]+)"')
_VIDEO_FILE_FILTER = (
    "Video & Audio Files (*.mp4 *.webm *.mov *.mkv *.m4v *.avi *.m3u8 *.mp3 *.wav);;All Files (*)"
)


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


class LocalMediaProxy:
    """Loopback-only HTTP proxy forwarding required headers for protected streams."""

    def __init__(self, timeout_seconds: float = 30.0) -> None:
        self._timeout_seconds = timeout_seconds
        self._lock = threading.Lock()
        self._routes: dict[str, tuple[str, dict[str, str]]] = {}
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        """Return the active loopback base URL, starting the server if needed."""
        self._ensure_started()
        assert self._server is not None
        return f"http://127.0.0.1:{self._server.server_port}"

    def _ensure_started(self) -> None:
        with self._lock:
            if self._server is not None:
                return
            proxy = self

            class _ProxyHandler(BaseHTTPRequestHandler):
                protocol_version = "HTTP/1.1"

                def log_message(self, format: str, *args) -> None:  # noqa: A002
                    return

                def do_HEAD(self) -> None:  # noqa: N802
                    self._forward(send_body=False)

                def do_GET(self) -> None:  # noqa: N802
                    self._forward(send_body=True)

                def _forward(self, *, send_body: bool) -> None:
                    req_path = urlparse(self.path).path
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
                        if proxy._looks_like_hls(upstream_url):
                            with httpx.Client(follow_redirects=True, timeout=proxy._timeout_seconds) as client:
                                resp = client.get(upstream_url, headers=out_headers)
                                if resp.status_code >= 400:
                                    self._send_error_body(resp.status_code, resp.content)
                                    return
                                rewritten = proxy._rewrite_hls_playlist(
                                    resp.text,
                                    str(resp.url),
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
                        with httpx.Client(follow_redirects=True, timeout=proxy._timeout_seconds) as client:
                            with client.stream(method, upstream_url, headers=out_headers) as resp:
                                ctype = resp.headers.get("Content-Type", "")
                                if send_body and "mpegurl" in ctype.lower():
                                    raw_text = resp.read().decode("utf-8", errors="replace")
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
                    except (BrokenPipeError, ConnectionResetError):
                        return
                    except Exception as exc:  # pragma: no cover - defensive error boundary
                        try:
                            self._send_error_body(502, f"Proxy error: {exc}".encode("utf-8"))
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

            self._server = ThreadingHTTPServer(("127.0.0.1", 0), _ProxyHandler)
            self._server.daemon_threads = True
            self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
            self._thread.start()

    @staticmethod
    def _looks_like_hls(url: str) -> bool:
        return urlparse(url).path.lower().endswith(".m3u8")

    def _lookup(self, token: str) -> tuple[str, dict[str, str]] | None:
        with self._lock:
            return self._routes.get(token)

    def register(self, url: str, headers: dict[str, str] | None = None) -> str:
        """Register an upstream URL and headers and return its loopback proxy URL."""
        self._ensure_started()
        token = secrets.token_urlsafe(16)
        with self._lock:
            self._routes[token] = (url, dict(headers or {}))
        return f"{self.base_url}/media/{token}"

    def _rewrite_hls_playlist(
        self,
        playlist_text: str,
        base_url: str,
        headers: dict[str, str],
    ) -> str:
        lines: list[str] = []
        for raw_line in playlist_text.splitlines():
            stripped = raw_line.strip()
            if not stripped:
                lines.append(raw_line)
                continue
            if stripped.startswith("#"):
                if 'URI="' in raw_line:
                    raw_line = _EXT_URI_RE.sub(
                        lambda m: f'URI="{self.register(urljoin(base_url, m.group(1)), headers)}"',
                        raw_line,
                    )
                lines.append(raw_line)
                continue
            resolved = urljoin(base_url, stripped)
            lines.append(self.register(resolved, headers))
        trailing = "\n" if playlist_text.endswith("\n") else ""
        return "\n".join(lines) + trailing

    def close(self) -> None:
        """Shut down the loopback proxy server and clear all registered routes."""
        with self._lock:
            server = self._server
            self._server = None
            self._thread = None
            self._routes.clear()
        if server is not None:
            server.shutdown()
            server.server_close()


class MediaPlayerWidget(QWidget):
    """Integrated PyQt6 media player with Play, Pause, Stop, -10s/+10s, Mute, seek, and volume."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.video_widget = QVideoWidget()
        self.video_widget.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
        self.video_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self.player.setAudioOutput(self.audio_output)
        self.player.setVideoOutput(self.video_widget)
        self.audio_output.setVolume(0.8)
        self.audio_output.setMuted(False)

        self._proxy = LocalMediaProxy()
        self._sources: list[MediaSource] = []
        self._pending_source: MediaSource | None = None
        self._source_applied = False
        self._is_seeking = False

        self._build_ui()
        self._connect_signals()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(10)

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
        layout.addLayout(top_bar)

        # Video display viewport
        video_frame = QFrame()
        video_frame.setObjectName("videoFrame")
        video_frame.setMinimumHeight(240)
        video_frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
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
        layout.addWidget(video_frame, stretch=1)

        # Seek bar row
        seek_row = QHBoxLayout()
        seek_row.setSpacing(10)

        self.elapsed_label = QLabel("00:00")
        self.elapsed_label.setObjectName("timeLabel")
        seek_row.addWidget(self.elapsed_label)

        self.seek_slider = QSlider(Qt.Orientation.Horizontal)
        self.seek_slider.setObjectName("seekSlider")
        self.seek_slider.setRange(0, 0)
        self.seek_slider.setEnabled(False)
        seek_row.addWidget(self.seek_slider, stretch=1)

        self.duration_label = QLabel("00:00")
        self.duration_label.setObjectName("timeLabel")
        seek_row.addWidget(self.duration_label)
        layout.addLayout(seek_row)

        # Transport and volume controls bar
        controls_bar = QFrame()
        controls_bar.setObjectName("playerControlsBar")
        ctrl_layout = QHBoxLayout(controls_bar)
        ctrl_layout.setContentsMargins(10, 8, 10, 8)
        ctrl_layout.setSpacing(8)

        self.play_btn = QPushButton("Play")
        self.play_btn.setObjectName("playerPrimaryBtn")
        self.play_btn.setToolTip("Play")
        self.play_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        self.pause_btn = QPushButton("Pause")
        self.pause_btn.setObjectName("playerBtn")
        self.pause_btn.setToolTip("Pause")
        self.pause_btn.setCursor(Qt.CursorShape.PointingHandCursor)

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
            self.play_btn,
            self.pause_btn,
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

        layout.addWidget(controls_bar)

        self.info_label = QLabel("Ready to play extracted sources or local video files.")
        self.info_label.setObjectName("playerInfo")
        self.info_label.setWordWrap(True)
        layout.addWidget(self.info_label)

    def _connect_signals(self) -> None:
        self.open_file_btn.clicked.connect(self._open_file_dialog)
        self.source_combo.currentIndexChanged.connect(self._on_combo_changed)

        self.play_btn.clicked.connect(self.play)
        self.pause_btn.clicked.connect(self.pause)
        self.stop_btn.clicked.connect(self.stop)
        self.back_10s_btn.clicked.connect(self.seek_backward_10s)
        self.fwd_10s_btn.clicked.connect(self.seek_forward_10s)
        self.mute_btn.clicked.connect(self.set_muted)
        self.volume_slider.valueChanged.connect(self.set_volume)

        self.seek_slider.sliderPressed.connect(self._on_seek_pressed)
        self.seek_slider.sliderMoved.connect(self._on_seek_moved)
        self.seek_slider.sliderReleased.connect(self._on_seek_released)

        self.player.positionChanged.connect(self._on_position_changed)
        self.player.durationChanged.connect(self._on_duration_changed)
        self.player.playbackStateChanged.connect(self._on_playback_state_changed)
        self.player.mediaStatusChanged.connect(self._on_media_status_changed)
        self.player.errorOccurred.connect(self._on_player_error)

    def set_sources(self, sources: list[MediaSource]) -> None:
        """Populate the detected source dropdown without starting network playback."""
        self.player.stop()
        self.player.setSource(QUrl())
        self._sources = list(sources)
        self._source_applied = False
        self._reset_timeline()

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
        """Load a specific MediaSource into the player, proxying custom headers if needed."""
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
        self.load_url(
            source.url,
            title=title,
            headers=source.required_headers_dict or None,
            auto_play=auto_play,
        )

    def load_url(
        self,
        url: str,
        *,
        title: str = "",
        headers: dict[str, str] | None = None,
        auto_play: bool = False,
    ) -> None:
        """Load a remote or local URL into QMediaPlayer, using LocalMediaProxy when headers are required."""
        self.player.stop()
        self._reset_timeline()

        effective_url = url
        if headers:
            effective_url = self._proxy.register(url, headers)

        self._source_applied = True
        self.video_stack.setCurrentIndex(1)
        self.player.setSource(QUrl(effective_url))
        display = title or url
        self.state_badge.setText("Loading" if auto_play else "Ready")
        self.info_label.setText(f"Source: {display}")

        if auto_play:
            self.player.play()

    def load_local_file(self, path: str | Path, *, auto_play: bool = True) -> None:
        """Load a local video or audio file into QMediaPlayer."""
        file_path = Path(path)
        self.player.stop()
        self._reset_timeline()
        self._pending_source = None
        self._source_applied = True
        self.video_stack.setCurrentIndex(1)
        self.player.setSource(QUrl.fromLocalFile(str(file_path)))
        self.state_badge.setText("Loading" if auto_play else "Ready")
        self.info_label.setText(f"Local file: {file_path.name}")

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

        self.video_stack.setCurrentIndex(1)
        self.player.play()

    def pause(self) -> None:
        """Pause playback."""
        self.player.pause()

    def stop(self) -> None:
        """Stop playback and reset the playhead to 00:00."""
        self.player.stop()
        self.seek_slider.setValue(0)
        self.elapsed_label.setText("00:00")

    def seek_relative(self, delta_ms: int) -> None:
        """Seek forward or backward by delta_ms milliseconds, clamped to [0, duration]."""
        duration = self.player.duration()
        target = max(0, self.player.position() + delta_ms)
        if duration > 0:
            target = min(duration, target)
        self.player.setPosition(target)
        self.seek_slider.setValue(target)
        self.elapsed_label.setText(format_time_ms(target))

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
        self.player.stop()
        self.player.setSource(QUrl())
        self._sources.clear()
        self._pending_source = None
        self._source_applied = False
        self._reset_timeline()

        self.source_combo.blockSignals(True)
        self.source_combo.clear()
        self.source_combo.addItem("No media source selected")
        self.source_combo.setEnabled(False)
        self.source_combo.blockSignals(False)

        self.video_stack.setCurrentIndex(0)
        self.state_badge.setText("Idle")
        self.info_label.setText("Ready to play extracted sources or local video files.")

    def cleanup(self) -> None:
        """Stop playback, detach media source, and close the local header proxy."""
        self.player.stop()
        self.player.setSource(QUrl())
        self._proxy.close()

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
            self.player.stop()
            if was_playing:
                self.load_source(self._pending_source, auto_play=True)

    def _on_seek_pressed(self) -> None:
        self._is_seeking = True

    def _on_seek_moved(self, position: int) -> None:
        self.elapsed_label.setText(format_time_ms(position))

    def _on_seek_released(self) -> None:
        self._is_seeking = False
        self.player.setPosition(self.seek_slider.value())

    def _on_position_changed(self, position: int) -> None:
        if not self._is_seeking:
            self.seek_slider.setValue(position)
            self.elapsed_label.setText(format_time_ms(position))

    def _on_duration_changed(self, duration: int) -> None:
        safe_duration = max(0, duration)
        self.seek_slider.setRange(0, safe_duration)
        self.seek_slider.setEnabled(safe_duration > 0)
        self.duration_label.setText(format_time_ms(safe_duration))

    def _on_playback_state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.state_badge.setText("Playing")
        elif state == QMediaPlayer.PlaybackState.PausedState:
            self.state_badge.setText("Paused")
        else:
            if self._source_applied:
                self.state_badge.setText("Stopped")
            elif self._pending_source is not None:
                self.state_badge.setText("Ready")
            else:
                self.state_badge.setText("Idle")

    def _on_media_status_changed(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.MediaStatus.LoadingMedia:
            self.state_badge.setText("Loading")
        elif status == QMediaPlayer.MediaStatus.BufferingMedia:
            self.state_badge.setText("Buffering")
        elif status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.state_badge.setText("Ended")

    def _on_player_error(self, error: QMediaPlayer.Error, error_string: str) -> None:
        if error != QMediaPlayer.Error.NoError:
            self.state_badge.setText("Error")
            self.info_label.setText(f"Playback error: {error_string or error.name}")

"""Unit and integration tests for MediaPlayerWidget and LocalMediaProxy."""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QEvent, QPointF, Qt
from PyQt6.QtGui import QCursor, QKeyEvent, QMouseEvent
from PyQt6.QtMultimedia import QMediaPlayer
from PyQt6.QtWidgets import QApplication

from video_src_extractor.media_player import (
    FULLSCREEN_CONTROLS_HIDE_DELAY_MS,
    LocalMediaProxy,
    MediaPlayerWidget,
    format_time_ms,
)
from video_src_extractor.models import MediaFormat, MediaSource


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _wait_until(app: QApplication, predicate, timeout_s: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.03)
    app.processEvents()
    return bool(predicate())


def test_format_time_ms():
    assert format_time_ms(-500) == "00:00"
    assert format_time_ms(0) == "00:00"
    assert format_time_ms(9_000) == "00:09"
    assert format_time_ms(65_000) == "01:05"
    assert format_time_ms(3_661_000) == "1:01:01"


def test_media_player_controls_with_generated_mp4(qapp, tmp_path: Path):
    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin is None:
        pytest.skip("ffmpeg not available")

    mp4_path = tmp_path / "sample_25s.mp4"
    subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=#15803D:s=160x90:d=25:r=10",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=25",
            "-c:v",
            "mpeg4",
            "-c:a",
            "aac",
            "-shortest",
            str(mp4_path),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    player_widget = MediaPlayerWidget()
    player_widget.show()
    try:
        player_widget.load_local_file(mp4_path, auto_play=True)
        assert _wait_until(
            qapp,
            lambda: (
                player_widget.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
                and player_widget.player.duration() >= 20_000
            ),
            timeout_s=6.0,
        )
        duration = player_widget.player.duration()
        assert duration >= 24_000
        assert player_widget.seek_slider.maximum() == duration
        assert player_widget.duration_label.text() == format_time_ms(duration)
        assert player_widget.play_pause_btn.text() == "Pause"

        # Single Play / Pause toggle button
        player_widget.play_pause_btn.click()
        assert _wait_until(
            qapp,
            lambda: player_widget.player.playbackState() == QMediaPlayer.PlaybackState.PausedState,
        )
        assert player_widget.state_badge.text() == "Paused"
        assert player_widget.play_pause_btn.text() == "Play"

        player_widget.play_pause_btn.click()
        assert _wait_until(
            qapp,
            lambda: player_widget.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState,
        )
        assert player_widget.state_badge.text() == "Playing"
        assert player_widget.play_pause_btn.text() == "Pause"

        # Fullscreen toggle via button and Esc key
        assert player_widget.is_fullscreen() is False
        assert player_widget.fullscreen_btn.text() == "Fullscreen"
        player_widget.fullscreen_btn.click()
        qapp.processEvents()
        assert player_widget.is_fullscreen() is True
        assert player_widget.fullscreen_btn.isChecked() is True
        assert player_widget.fullscreen_btn.text() == "Exit Fullscreen"
        assert player_widget.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState

        # Exit via Esc key
        fs_win = player_widget._fullscreen_window
        assert fs_win is not None
        esc_event = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
        fs_win.keyPressEvent(esc_event)
        qapp.processEvents()
        assert player_widget.is_fullscreen() is False
        assert player_widget.fullscreen_btn.isChecked() is False
        assert player_widget.fullscreen_btn.text() == "Fullscreen"
        assert player_widget.player_surface.parent() is player_widget

        # Toggle fullscreen on and back off via button
        player_widget.fullscreen_btn.click()
        qapp.processEvents()
        assert player_widget.is_fullscreen() is True
        player_widget.fullscreen_btn.click()
        qapp.processEvents()
        assert player_widget.is_fullscreen() is False
        assert player_widget.player_surface.parent() is player_widget

        # Forward 10s
        player_widget.play_pause_btn.click()
        _wait_until(
            qapp,
            lambda: player_widget.player.playbackState() == QMediaPlayer.PlaybackState.PausedState,
        )
        pos_before_fwd = player_widget.player.position()
        player_widget.fwd_10s_btn.click()
        assert _wait_until(qapp, lambda: player_widget.player.position() >= pos_before_fwd + 9_000)
        pos_after_fwd = player_widget.player.position()

        # Backward 10s
        player_widget.back_10s_btn.click()
        assert _wait_until(qapp, lambda: player_widget.player.position() <= max(1_500, pos_after_fwd - 8_500))

        # Clamping at start and end
        player_widget.back_10s_btn.click()
        _wait_until(qapp, lambda: player_widget.player.position() == 0)
        assert player_widget.player.position() == 0

        player_widget.player.setPosition(duration - 2_000)
        _wait_until(qapp, lambda: player_widget.player.position() >= duration - 3_000)
        player_widget.fwd_10s_btn.click()
        _wait_until(qapp, lambda: player_widget.player.position() >= duration - 500)
        assert player_widget.player.position() <= duration

        # Mute / Unmute button
        assert player_widget.audio_output.isMuted() is False
        assert player_widget.mute_btn.text() == "Mute"
        player_widget.mute_btn.click()
        qapp.processEvents()
        assert player_widget.audio_output.isMuted() is True
        assert player_widget.mute_btn.isChecked() is True
        assert player_widget.mute_btn.text() == "Unmute"

        player_widget.mute_btn.click()
        qapp.processEvents()
        assert player_widget.audio_output.isMuted() is False
        assert player_widget.mute_btn.isChecked() is False
        assert player_widget.mute_btn.text() == "Mute"

        # Volume slider
        player_widget.volume_slider.setValue(35)
        qapp.processEvents()
        assert player_widget.volume_label.text() == "35%"
        assert pytest.approx(player_widget.audio_output.volume(), abs=0.03) == 0.35

        # Stop
        player_widget.stop_btn.click()
        assert _wait_until(
            qapp,
            lambda: player_widget.player.playbackState() == QMediaPlayer.PlaybackState.StoppedState,
        )
        assert player_widget.player.position() == 0
        assert player_widget.elapsed_label.text() == "00:00"
        assert player_widget.play_pause_btn.text() == "Play"
    finally:
        player_widget.cleanup()
        player_widget.close()


def test_hls_discontinuity_and_long_seek_via_proxy(qapp, tmp_path: Path):
    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin is None:
        pytest.skip("ffmpeg not available")

    # Build two 60s MPEG-TS HLS playlists (each starting at PTS 0) stitched with #EXT-X-DISCONTINUITY
    for part in (1, 2):
        subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-f",
                "lavfi",
                "-i",
                "color=c=#15803D:size=160x90:rate=5:duration=60",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=22050:cl=mono",
                "-t",
                "60",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-g",
                "20",
                "-keyint_min",
                "20",
                "-c:a",
                "aac",
                "-b:a",
                "16k",
                "-f",
                "hls",
                "-hls_time",
                "4",
                "-hls_playlist_type",
                "vod",
                "-hls_segment_filename",
                str(tmp_path / f"p{part}_%03d.ts"),
                str(tmp_path / f"p{part}.m3u8"),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    p1 = [l for l in (tmp_path / "p1.m3u8").read_text().splitlines() if l != "#EXT-X-ENDLIST"]
    p2 = [
        l
        for l in (tmp_path / "p2.m3u8").read_text().splitlines()
        if not l.startswith(("#EXTM3U", "#EXT-X-VERSION", "#EXT-X-TARGETDURATION", "#EXT-X-MEDIA-SEQUENCE", "#EXT-X-PLAYLIST-TYPE"))
    ]
    (tmp_path / "high.m3u8").write_text("\n".join(p1 + ["#EXT-X-DISCONTINUITY"] + p2) + "\n")
    (tmp_path / "low.m3u8").write_text((tmp_path / "p1.m3u8").read_text())
    (tmp_path / "master.m3u8").write_text(
        "#EXTM3U\n"
        "#EXT-X-VERSION:3\n"
        "#EXT-X-STREAM-INF:BANDWIDTH=250000,RESOLUTION=160x90\n"
        "low.m3u8\n"
        "#EXT-X-STREAM-INF:BANDWIDTH=1000000,RESOLUTION=1280x720\n"
        "high.m3u8\n"
    )

    required_referer = "https://stream.example.test/watch"

    class RefererHlsHandler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(tmp_path), **kwargs)

        def do_GET(self):  # noqa: N802
            if self.headers.get("Referer") != required_referer:
                self.send_response(403)
                self.end_headers()
                self.wfile.write(b"Forbidden")
                return
            super().do_GET()

        def log_message(self, fmt, *args):  # noqa: A002
            return

    srv = ThreadingHTTPServer(("127.0.0.1", 0), RefererHlsHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    player_widget = MediaPlayerWidget(allow_private_networks=True)
    player_widget.show()
    try:
        src = MediaSource(
            url=f"http://127.0.0.1:{srv.server_port}/master.m3u8",
            media_format=MediaFormat.HLS,
            resolution="720p (1280x720)",
            required_headers=f"Requires Referer: {required_referer}",
            required_headers_dict={"Referer": required_referer},
            is_stream=True,
        )
        player_widget.load_source(src, auto_play=True)
        assert _wait_until(
            qapp,
            lambda: (
                player_widget.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
                and player_widget.total_duration_ms() >= 115_000
            ),
            timeout_s=8.0,
        )

        # Jump 90s into the 120s stream, past the #EXT-X-DISCONTINUITY PTS reset
        player_widget.seek_to(90_000)
        assert _wait_until(
            qapp,
            lambda: (
                not player_widget._hls_seek_in_progress
                and player_widget.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
                and player_widget.current_position_ms() >= 88_000
            ),
            timeout_s=8.0,
        )
        pos_after_seek = player_widget.current_position_ms()
        assert 88_000 <= pos_after_seek <= 93_000

        # Ensure playback actively advances instead of freezing at the seek target
        assert _wait_until(
            qapp,
            lambda: player_widget.current_position_ms() >= pos_after_seek + 800,
            timeout_s=4.0,
        )

        # +10s and -10s relative seeks on HLS slice timeline
        pos_before_fwd = player_widget.current_position_ms()
        player_widget.fwd_10s_btn.click()
        assert _wait_until(
            qapp,
            lambda: (
                not player_widget._hls_seek_in_progress
                and player_widget.current_position_ms() >= pos_before_fwd + 6_000
            ),
            timeout_s=8.0,
        )
        pos_before_back = player_widget.current_position_ms()
        player_widget.back_10s_btn.click()
        assert _wait_until(
            qapp,
            lambda: (
                not player_widget._hls_seek_in_progress
                and player_widget.current_position_ms() <= pos_before_back - 6_000
            ),
            timeout_s=8.0,
        )
    finally:
        player_widget.cleanup()
        player_widget.close()
        srv.shutdown()
        srv.server_close()


def test_local_media_proxy_headers_range_and_hls_rewriting(fixture_server):
    proxy = LocalMediaProxy(timeout_seconds=10.0, allow_private_networks=True)
    try:
        referer = f"{fixture_server.base_url}/referer-protected"
        proxied_mp4 = proxy.register(
            f"{fixture_server.base_url}/protected/video.mp4?token=sig_abc123&exp=9999999999",
            headers={"Referer": referer},
        )
        assert proxied_mp4.endswith(".mp4")
        resp = httpx.get(proxied_mp4, headers={"Range": "bytes=0-1023"}, timeout=5.0)
        assert resp.status_code == 206
        assert len(resp.content) == 1024
        assert resp.headers.get("Content-Range", "").startswith("bytes 0-1023/")

        # Unknown token returns 404
        missing = httpx.get(f"{proxy.base_url}/media/does-not-exist", timeout=5.0)
        assert missing.status_code == 404

        # HLS playlist rewriting preserves proxy routing and .m3u8/.ts extensions
        proxied_hls = proxy.register(
            f"{fixture_server.base_url}/streams/master.m3u8",
            headers={"Referer": referer},
        )
        assert proxied_hls.endswith(".m3u8")
        hls_resp = httpx.get(proxied_hls, timeout=5.0)
        assert hls_resp.status_code == 200
        assert "application/vnd.apple.mpegurl" in hls_resp.headers.get("Content-Type", "")
        lines = [line.strip() for line in hls_resp.text.splitlines() if line.strip() and not line.startswith("#")]
        assert len(lines) == 2
        assert all(line.startswith(f"{proxy.base_url}/media/") and line.endswith(".m3u8") for line in lines)

        # Follow rewritten variant playlist URL
        variant_resp = httpx.get(lines[1], timeout=5.0)
        assert variant_resp.status_code == 200
        seg_lines = [line.strip() for line in variant_resp.text.splitlines() if line.strip() and not line.startswith("#")]
        assert len(seg_lines) == 1
        assert seg_lines[0].startswith(f"{proxy.base_url}/media/") and seg_lines[0].endswith(".ts")
    finally:
        proxy.close()


def test_fullscreen_controls_autohide_and_activity_restore(qapp):
    assert FULLSCREEN_CONTROLS_HIDE_DELAY_MS == 5_000

    default_player = MediaPlayerWidget()
    try:
        assert default_player._fullscreen_controls_timer.interval() == 5_000
    finally:
        default_player.cleanup()
        default_player.close()

    player_widget = MediaPlayerWidget(fullscreen_hide_delay_ms=120)
    player_widget.show()
    qapp.processEvents()
    try:
        # Docked mode: controls stay visible and timer is inactive
        assert player_widget.is_fullscreen() is False
        assert player_widget.controls_container.isVisible() is True
        assert player_widget._fullscreen_controls_timer.isActive() is False
        time.sleep(0.18)
        qapp.processEvents()
        assert player_widget.controls_container.isVisible() is True

        # Enter fullscreen: controls start visible and hide after inactivity timeout
        player_widget.enter_fullscreen()
        qapp.processEvents()
        fs_win = player_widget._fullscreen_window
        assert fs_win is not None
        assert player_widget.is_fullscreen() is True
        assert player_widget.controls_container.isVisible() is True
        assert player_widget._fullscreen_controls_timer.isActive() is True
        assert player_widget.player_surface_layout.contentsMargins().left() == 12

        assert _wait_until(
            qapp,
            lambda: not player_widget.controls_container.isVisible(),
            timeout_s=1.5,
        )
        assert player_widget.player_surface_layout.contentsMargins().left() == 0
        assert fs_win.cursor().shape() == Qt.CursorShape.BlankCursor
        assert player_widget.video_widget.cursor().shape() == Qt.CursorShape.BlankCursor

        # Unchanged pointer global position should not wake hidden controls
        same_pos = player_widget._last_fs_mouse_global_pos or QCursor.pos()
        stationary_move = QMouseEvent(
            QEvent.Type.MouseMove,
            QPointF(10, 10),
            QPointF(same_pos),
            Qt.MouseButton.NoButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(player_widget.video_widget, stationary_move)
        qapp.processEvents()
        assert player_widget.controls_container.isVisible() is False

        # Moving mouse to a new global position re-shows controls & cursor and restarts timer
        new_global = QPointF(same_pos.x() + 25, same_pos.y() + 15)
        active_move = QMouseEvent(
            QEvent.Type.MouseMove,
            QPointF(35, 25),
            new_global,
            Qt.MouseButton.NoButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(player_widget.video_widget, active_move)
        qapp.processEvents()
        assert player_widget.controls_container.isVisible() is True
        assert player_widget.player_surface_layout.contentsMargins().left() == 12
        assert fs_win.cursor().shape() != Qt.CursorShape.BlankCursor
        assert player_widget.video_widget.cursor().shape() != Qt.CursorShape.BlankCursor
        assert player_widget._fullscreen_controls_timer.isActive() is True

        # Hides again after another inactivity interval
        assert _wait_until(
            qapp,
            lambda: not player_widget.controls_container.isVisible(),
            timeout_s=1.5,
        )

        # Keyboard interaction wakes hidden controls and restarts timer
        right_evt = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier)
        fs_win.keyPressEvent(right_evt)
        qapp.processEvents()
        assert player_widget.controls_container.isVisible() is True
        assert player_widget._fullscreen_controls_timer.isActive() is True

        # Active slider drag keeps controls visible past timeout until released
        player_widget.seek_slider.setSliderDown(True)
        time.sleep(0.2)
        qapp.processEvents()
        assert player_widget.controls_container.isVisible() is True
        player_widget.seek_slider.setSliderDown(False)

        assert _wait_until(
            qapp,
            lambda: not player_widget.controls_container.isVisible(),
            timeout_s=1.5,
        )

        # Exiting fullscreen while controls are hidden restores controls, margins, and cursor
        esc_evt = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
        fs_win.keyPressEvent(esc_evt)
        qapp.processEvents()
        assert player_widget.is_fullscreen() is False
        assert player_widget._fullscreen_controls_timer.isActive() is False
        assert player_widget.controls_container.isVisible() is True
        assert player_widget.player_surface_layout.contentsMargins().left() == 0
        assert player_widget.video_widget.cursor().shape() != Qt.CursorShape.BlankCursor
        host_handle = player_widget.window().windowHandle()
        if host_handle is not None:
            for win in qapp.allWindows():
                if player_widget._is_descendant_window(win, host_handle):
                    assert win.cursor().shape() != Qt.CursorShape.BlankCursor
    finally:
        player_widget.cleanup()
        player_widget.close()

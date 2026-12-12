"""Unit and integration tests for MediaPlayerWidget and LocalMediaProxy."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path

import httpx
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtMultimedia import QMediaPlayer
from PyQt6.QtWidgets import QApplication

from video_src_extractor.media_player import LocalMediaProxy, MediaPlayerWidget, format_time_ms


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

        # Pause and Play
        player_widget.pause_btn.click()
        assert _wait_until(
            qapp,
            lambda: player_widget.player.playbackState() == QMediaPlayer.PlaybackState.PausedState,
        )
        assert player_widget.state_badge.text() == "Paused"

        player_widget.play_btn.click()
        assert _wait_until(
            qapp,
            lambda: player_widget.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState,
        )
        assert player_widget.state_badge.text() == "Playing"

        # Forward 10s
        player_widget.pause_btn.click()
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
    finally:
        player_widget.cleanup()
        player_widget.close()


def test_local_media_proxy_headers_range_and_hls_rewriting(fixture_server):
    proxy = LocalMediaProxy(timeout_seconds=10.0)
    try:
        referer = f"{fixture_server.base_url}/referer-protected"
        proxied_mp4 = proxy.register(
            f"{fixture_server.base_url}/protected/video.mp4?token=sig_abc123&exp=9999999999",
            headers={"Referer": referer},
        )
        resp = httpx.get(proxied_mp4, headers={"Range": "bytes=0-1023"}, timeout=5.0)
        assert resp.status_code == 206
        assert len(resp.content) == 1024
        assert resp.headers.get("Content-Range", "").startswith("bytes 0-1023/")

        # Unknown token returns 404
        missing = httpx.get(f"{proxy.base_url}/media/does-not-exist", timeout=5.0)
        assert missing.status_code == 404

        # HLS playlist rewriting preserves proxy routing for variant playlists
        proxied_hls = proxy.register(
            f"{fixture_server.base_url}/streams/master.m3u8",
            headers={"Referer": referer},
        )
        hls_resp = httpx.get(proxied_hls, timeout=5.0)
        assert hls_resp.status_code == 200
        assert "application/vnd.apple.mpegurl" in hls_resp.headers.get("Content-Type", "")
        lines = [line.strip() for line in hls_resp.text.splitlines() if line.strip() and not line.startswith("#")]
        assert len(lines) == 2
        assert all(line.startswith(f"{proxy.base_url}/media/") for line in lines)

        # Follow rewritten variant playlist URL
        variant_resp = httpx.get(lines[1], timeout=5.0)
        assert variant_resp.status_code == 200
        seg_lines = [line.strip() for line in variant_resp.text.splitlines() if line.strip() and not line.startswith("#")]
        assert len(seg_lines) == 1
        assert seg_lines[0].startswith(f"{proxy.base_url}/media/")
    finally:
        proxy.close()

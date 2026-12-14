"""Offscreen PyQt6 GUI tests and visual screenshot generation."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication

from video_src_extractor.gui import DARK_GREEN_STYLESHEET, MainWindow, SourceCard
from video_src_extractor.models import (
    DrmSignal,
    ExtractionResult,
    ExtractionStatus,
    MediaFormat,
    MediaSource,
)


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _count_source_cards(win: MainWindow) -> int:
    count = 0
    for i in range(win.sources_list_layout.count()):
        w = win.sources_list_layout.itemAt(i).widget()
        if isinstance(w, SourceCard):
            count += 1
    return count


def test_gui_defaults_and_config_mapping(qapp, tmp_path):
    win = MainWindow(
        initial_url="https://example.com/demo",
        library_db_path=tmp_path / "defaults_lib.sqlite3",
    )
    assert win.main_stack.currentIndex() == MainWindow.PAGE_LIBRARY
    assert [btn.text() for btn in win.nav_buttons] == [
        "Media Library",
        "Source Extractor",
        "Settings",
    ]
    assert win.library_tab_btn.isChecked() is True
    assert win.extractor_tab_btn.isChecked() is False
    assert win.settings_tab_btn.isChecked() is False
    assert win.now_playing_btn.isVisible() is False

    # Sidebar navigation switches between Media Library, Source Extractor, Settings
    win.extractor_tab_btn.click()
    assert win.main_stack.currentIndex() == MainWindow.PAGE_EXTRACTOR
    assert win.extractor_tab_btn.isChecked() is True

    win.settings_tab_btn.click()
    assert win.main_stack.currentIndex() == MainWindow.PAGE_SETTINGS
    assert win.settings_tab_btn.isChecked() is True

    win.library_tab_btn.click()
    assert win.main_stack.currentIndex() == MainWindow.PAGE_LIBRARY
    assert win.library_tab_btn.isChecked() is True

    assert win.url_input.text() == "https://example.com/demo"
    assert win.verify_checkbox.isChecked() is True
    assert win.headful_checkbox.isChecked() is False
    assert win.extended_wait_checkbox.isChecked() is True
    assert win.thumbnail_checkbox.isChecked() is True
    assert win.strict_js_checkbox.isChecked() is False
    assert win.json_checkbox.isChecked() is False
    assert win.fs_hide_delay_spin.value() == 5

    cfg = win.build_config()
    assert cfg.verify_urls is True
    assert cfg.headless is True
    assert cfg.interaction_wait_seconds == 5.0
    assert cfg.capture_thumbnail is True
    assert cfg.strict_js_isolation is False

    win.verify_checkbox.setChecked(False)
    win.headful_checkbox.setChecked(True)
    win.extended_wait_checkbox.setChecked(False)
    win.thumbnail_checkbox.setChecked(False)
    win.strict_js_checkbox.setChecked(True)
    win.fs_hide_delay_spin.setValue(8)

    cfg2 = win.build_config()
    assert cfg2.verify_urls is False
    assert cfg2.headless is False
    assert cfg2.interaction_wait_seconds == 2.5
    assert cfg2.capture_thumbnail is False
    assert cfg2.strict_js_isolation is True
    assert win.media_player._fullscreen_hide_delay_ms == 8_000
    win.close()


def test_gui_dark_green_theme(qapp):
    win = MainWindow()
    sheet = win.styleSheet()
    assert sheet == DARK_GREEN_STYLESHEET
    for expected_green in ("#07120E", "#0D1D17", "#15803D", "#22C55E", "#ECFDF5"):
        assert expected_green in sheet
    for removed_hex in ("#0B1120", "#111827", "#0F172A", "#1E293B", "#6366F1", "#4F46E5", "#4338CA", "#1E1B4B"):
        assert removed_hex not in sheet
    win.close()


def test_gui_apply_results_all_statuses_and_json_toggle(qapp, sample_png_bytes, tmp_path):
    win = MainWindow(library_db_path=tmp_path / "gui_lib.sqlite3")
    win.show()
    win.extractor_tab_btn.click()
    qapp.processEvents()

    # Save idle screenshot in temp dir
    idle_png = tmp_path / "gui_idle.png"
    assert win.grab().save(str(idle_png)) is True
    assert idle_png.exists()

    # 1. Partial (Stream Only) with real thumbnail bytes
    partial = ExtractionResult(
        target_url="https://example.com/watch",
        status=ExtractionStatus.PARTIAL_STREAM_ONLY,
        page_title="Example Adaptive Stream",
        thumbnail_url="https://example.com/poster.png",
        thumbnail_bytes=sample_png_bytes,
        blob_urls_detected=["blob:https://example.com/abc"],
        sources=[
            MediaSource(
                url="https://cdn.example.com/streams/master.m3u8?token=sig_999",
                media_format=MediaFormat.HLS,
                resolution="Up to 1080p (1920x1080)",
                required_headers="Requires Referer: https://example.com/watch",
                required_headers_dict={"Referer": "https://example.com/watch"},
                is_stream=True,
            ),
            MediaSource(
                url="https://cdn.example.com/streams/backup.mp4",
                media_format=MediaFormat.DIRECT_MP4,
                resolution="720p (1280x720)",
                required_headers="None",
                is_stream=False,
            ),
        ],
    )
    win.apply_result(partial)
    qapp.processEvents()

    assert win.status_pill.text() == "Partial (Stream Only)"
    assert win.title_label.text() == "Example Adaptive Stream"
    assert win.thumbnail_preview.has_image is True
    assert _count_source_cards(win) == 2
    assert win.preview_play_btn.isEnabled() is True
    assert win.media_player.source_combo.count() == 2
    assert win.media_player.source_combo.isEnabled() is True

    # Save populated screenshot in temp dir
    populated_png = tmp_path / "gui_populated.png"
    assert win.grab().save(str(populated_png)) is True
    assert populated_png.exists()

    # Test Copy URL button on first SourceCard
    first_card = win.sources_list_layout.itemAt(0).widget()
    assert isinstance(first_card, SourceCard)
    first_card.copy_btn.click()
    assert QApplication.clipboard().text() == "https://cdn.example.com/streams/master.m3u8?token=sig_999"

    # Test Play button on second SourceCard switches to full-width Media Player and loads source
    second_card = win.sources_list_layout.itemAt(1).widget()
    assert isinstance(second_card, SourceCard)
    second_card.play_btn.click()
    qapp.processEvents()
    assert win.main_stack.currentIndex() == MainWindow.PAGE_PLAYER
    assert win.now_playing_btn.isVisible() is True
    assert win.media_player.source_combo.currentIndex() == 1
    assert "backup.mp4" in win.media_player.info_label.text() or "Direct MP4" in win.media_player.info_label.text()
    win.media_player.stop()

    # Back button returns to Source Extractor
    win.player_back_btn.click()
    qapp.processEvents()
    assert win.main_stack.currentIndex() == MainWindow.PAGE_EXTRACTOR

    # Toggle JSON Output checkbox and inspect Full Report text
    assert "### Extraction Summary" in win.report_view.toPlainText()
    win.json_checkbox.setChecked(True)
    qapp.processEvents()
    parsed = json.loads(win.report_view.toPlainText())
    assert parsed["status"] == "Partial (Stream Only)"
    assert "thumbnail_bytes" not in parsed

    # 2. DRM Protected
    drm_res = ExtractionResult(
        target_url="https://example.com/drm",
        status=ExtractionStatus.FAILED_DRM_PROTECTED,
        drm_signals=[DrmSignal(kind="eme", detail="Browser EME requested Widevine.")],
    )
    win.apply_result(drm_res)
    assert win.status_pill.text() == "Failed (DRM/Protected)"
    assert _count_source_cards(win) == 0
    assert win.preview_play_btn.isEnabled() is False

    # 3. Clear / Reset
    win.reset_view()
    assert win.status_pill.text() == "Ready"
    assert win.url_input.text() == ""
    assert win.thumbnail_preview.has_image is False
    assert win.copy_report_btn.isEnabled() is False
    assert win.preview_play_btn.isEnabled() is False
    assert win.extractor_stack.currentIndex() == 0
    assert win.now_playing_btn.isVisible() is False
    assert win.media_player.state_badge.text() == "Idle"
    assert win.media_player.source_combo.isEnabled() is False
    win.close()


def test_gui_end_to_end_extraction_against_fixture_server(qapp, fixture_server):
    win = MainWindow(
        initial_url=f"{fixture_server.base_url}/direct-mp4",
        allow_private_networks=True,
    )
    win.extended_wait_checkbox.setChecked(False)
    win.show()
    win.start_extraction()

    # Wait cleanly for background ExtractionWorker QThread
    assert win._worker is not None
    assert win._worker.wait(20000) is True
    qapp.processEvents()

    assert win.status_pill.text() == "Success"
    assert win.title_label.text() == "Sample Feature Video"
    assert win.thumbnail_preview.has_image is True
    assert _count_source_cards(win) == 1
    assert f"{fixture_server.base_url}/media/main_720p.mp4" in win.report_view.toPlainText()
    win.close()

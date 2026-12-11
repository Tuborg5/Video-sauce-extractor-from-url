"""Offscreen PyQt6 GUI tests and visual screenshot generation."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication

from video_src_extractor.gui import MainWindow, SourceCard
from video_src_extractor.models import (
    DrmSignal,
    ExtractionResult,
    ExtractionStatus,
    MediaFormat,
    MediaSource,
)

_SCRATCH_DIR = Path(
    "/home/tobias/.gemini/antigravity-cli/brain/35f9b562-eb84-4cdb-91cf-a90f22b6e3bb/scratch"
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


def test_gui_defaults_and_config_mapping(qapp):
    win = MainWindow(initial_url="https://example.com/demo")
    assert win.url_input.text() == "https://example.com/demo"
    assert win.verify_checkbox.isChecked() is True
    assert win.headful_checkbox.isChecked() is False
    assert win.extended_wait_checkbox.isChecked() is True
    assert win.thumbnail_checkbox.isChecked() is True
    assert win.json_checkbox.isChecked() is False

    cfg = win.build_config()
    assert cfg.verify_urls is True
    assert cfg.headless is True
    assert cfg.interaction_wait_seconds == 5.0
    assert cfg.capture_thumbnail is True

    win.verify_checkbox.setChecked(False)
    win.headful_checkbox.setChecked(True)
    win.extended_wait_checkbox.setChecked(False)
    win.thumbnail_checkbox.setChecked(False)

    cfg2 = win.build_config()
    assert cfg2.verify_urls is False
    assert cfg2.headless is False
    assert cfg2.interaction_wait_seconds == 2.5
    assert cfg2.capture_thumbnail is False
    win.close()


def test_gui_apply_results_all_statuses_and_json_toggle(qapp, sample_png_bytes):

    win = MainWindow()
    win.show()
    qapp.processEvents()

    # Save idle screenshot for visual inspection
    _SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
    win.grab().save(str(_SCRATCH_DIR / "gui_idle.png"))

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

    # Save populated screenshot for visual inspection
    win.grab().save(str(_SCRATCH_DIR / "gui_populated.png"))

    # Test Copy URL button on first SourceCard
    first_card = win.sources_list_layout.itemAt(0).widget()
    assert isinstance(first_card, SourceCard)
    first_card.copy_btn.click()
    assert QApplication.clipboard().text() == "https://cdn.example.com/streams/master.m3u8?token=sig_999"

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

    # 3. Clear / Reset
    win.reset_view()
    assert win.status_pill.text() == "Ready"
    assert win.url_input.text() == ""
    assert win.thumbnail_preview.has_image is False
    assert win.copy_report_btn.isEnabled() is False
    win.close()


def test_gui_end_to_end_extraction_against_fixture_server(qapp, fixture_server):
    win = MainWindow(initial_url=f"{fixture_server.base_url}/direct-mp4")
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

"""Modern PyQt6 desktop GUI for video-src-extractor."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

if getattr(sys, "frozen", False):
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "0")

from PyQt6.QtCore import QPointF, QRect, QSize, Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ._version import __version__
from .extractor import ExtractionConfig, extract_media
from .formatter import _build_download_commands, format_json_report, format_markdown_report
from .library import LibraryItem
from .library_widget import MediaLibraryWidget
from .media_player import MediaPlayerWidget
from .models import ExtractionResult, ExtractionStatus, MediaSource
from .security import is_safe_image_bytes
from .ui_widgets import (
    ModernCheckBox,
    make_brand_badge_pixmap,
    make_divider,
    make_nav_icon,
)
from .updater import (
    UpdateError,
    UpdateInfo,
    check_for_updates,
    download_and_verify_update,
    is_windows_frozen_app,
    launch_windows_self_update,
)

THUMBNAIL_WIDTH = 300
THUMBNAIL_HEIGHT = 169

DARK_GREEN_STYLESHEET = """
QMainWindow, QWidget#centralRoot, QWidget#fullscreenHost {
    background-color: #07120E;
    color: #ECFDF5;
    font-family: "Inter", "Segoe UI", "Noto Sans", sans-serif;
}
QWidget#playerSurface {
    background-color: transparent;
}
QFrame#card {
    background-color: #0D1D17;
    border: 1px solid #1B382C;
    border-radius: 14px;
}
QFrame#sourceCard {
    background-color: #0A1712;
    border: 1px solid #173126;
    border-radius: 10px;
}
QFrame#sourceCard:hover {
    border-color: #254E3E;
}
QFrame#troubleshootCard {
    background-color: #0F241C;
    border: 1px solid #214637;
    border-radius: 10px;
}
QFrame#videoFrame {
    background-color: #040B08;
    border: 1px solid #1B382C;
    border-radius: 10px;
}
QWidget#videoPlaceholder {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #0B1B14, stop:1 #050E0A);
    color: #6F9986;
    border-radius: 8px;
}
QFrame#playerControlsBar {
    background-color: #0A1712;
    border: 1px solid #173126;
    border-radius: 10px;
}
QLabel#appTitle {
    color: #ECFDF5;
    font-size: 20px;
    font-weight: 700;
}
QLabel#appSubtitle {
    color: #8DB5A2;
    font-size: 12px;
}
QLabel#eyebrow {
    color: #6F9986;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.8px;
}
QLabel#previewTitle {
    color: #ECFDF5;
    font-size: 14px;
    font-weight: 600;
}
QLabel#previewSummary {
    color: #8DB5A2;
    font-size: 12px;
}
QLabel#previewMeta {
    color: #6F9986;
    font-size: 11px;
}
QLabel#emptyState {
    color: #6F9986;
    font-size: 13px;
}
QLabel#timeLabel {
    color: #8DB5A2;
    font-family: "JetBrains Mono", "DejaVu Sans Mono", monospace;
    font-size: 11px;
}
QLabel#playerInfo {
    color: #6F9986;
    font-size: 11px;
}
QLabel#playerStateBadge {
    background-color: #132A21;
    color: #8DB5A2;
    border: 1px solid #224738;
    border-radius: 8px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
}
QLineEdit#urlInput {
    background-color: #081410;
    color: #ECFDF5;
    border: 1px solid #1F3E31;
    border-radius: 10px;
    padding: 10px 14px;
    font-size: 13px;
    selection-background-color: #15803D;
}
QLineEdit#urlInput:focus {
    border: 1px solid #22C55E;
}
QLineEdit#sourceUrlLine {
    background-color: #081410;
    color: #D1E7DC;
    border: 1px solid #1F3E31;
    border-radius: 7px;
    padding: 6px 10px;
    font-family: "JetBrains Mono", "DejaVu Sans Mono", monospace;
    font-size: 11px;
    selection-background-color: #15803D;
}
QComboBox#playerSourceCombo {
    background-color: #081410;
    color: #ECFDF5;
    border: 1px solid #1F3E31;
    border-radius: 8px;
    padding: 6px 10px;
    font-size: 12px;
}
QComboBox#playerSourceCombo:focus {
    border: 1px solid #22C55E;
}
QComboBox#playerSourceCombo:disabled {
    color: #527364;
    border-color: #162E24;
}
QComboBox#playerSourceCombo QAbstractItemView {
    background-color: #081410;
    color: #ECFDF5;
    border: 1px solid #1F3E31;
    selection-background-color: #15803D;
    selection-color: #FFFFFF;
}
QPushButton#primaryBtn, QPushButton#playerPrimaryBtn {
    background-color: #15803D;
    color: #FFFFFF;
    border: none;
    border-radius: 10px;
    padding: 10px 20px;
    font-size: 13px;
    font-weight: 600;
}
QPushButton#playerPrimaryBtn {
    border-radius: 8px;
    padding: 7px 14px;
    font-size: 12px;
}
QPushButton#primaryBtn:hover, QPushButton#playerPrimaryBtn:hover {
    background-color: #16A34A;
}
QPushButton#primaryBtn:pressed, QPushButton#playerPrimaryBtn:pressed {
    background-color: #166534;
}
QPushButton#primaryBtn:disabled, QPushButton#playerPrimaryBtn:disabled {
    background-color: #1B3127;
    color: #6B8E7C;
}
QPushButton#secondaryBtn {
    background-color: #132A21;
    color: #D1E7DC;
    border: 1px solid #224738;
    border-radius: 10px;
    padding: 10px 16px;
    font-size: 13px;
    font-weight: 500;
}
QPushButton#secondaryBtn:hover {
    background-color: #1B3B2E;
    color: #ECFDF5;
}
QPushButton#smallBtn, QPushButton#playerBtn, QPushButton#playerToggleBtn, QPushButton#playerFsBtn {
    background-color: #132A21;
    color: #D1E7DC;
    border: 1px solid #224738;
    border-radius: 7px;
    padding: 5px 11px;
    font-size: 11px;
    font-weight: 600;
}
QPushButton#playerBtn, QPushButton#playerToggleBtn, QPushButton#playerFsBtn {
    border-radius: 8px;
    padding: 7px 12px;
    font-size: 12px;
}
QPushButton#smallBtn:hover, QPushButton#playerBtn:hover, QPushButton#playerToggleBtn:hover, QPushButton#playerFsBtn:hover {
    background-color: #1B3B2E;
    border-color: #2E604C;
    color: #ECFDF5;
}
QPushButton#smallBtn:disabled, QPushButton#playerBtn:disabled, QPushButton#playerToggleBtn:disabled, QPushButton#playerFsBtn:disabled {
    color: #527364;
    border-color: #162E24;
}
QPushButton#playerToggleBtn:checked {
    background-color: #450A18;
    color: #FDA4AF;
    border: 1px solid #E11D48;
}
QPushButton#playerFsBtn:checked {
    background-color: #163327;
    color: #ECFDF5;
    border: 1px solid #22C55E;
}
QPushButton#smallPrimaryBtn {
    background-color: #15803D;
    color: #FFFFFF;
    border: 1px solid #16A34A;
    border-radius: 7px;
    padding: 5px 11px;
    font-size: 11px;
    font-weight: 600;
}
QPushButton#smallPrimaryBtn:hover {
    background-color: #16A34A;
}
QPushButton#smallPrimaryBtn:pressed {
    background-color: #166534;
}
QPushButton#tabBtn {
    background-color: transparent;
    color: #86A898;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 6px 14px;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#tabBtn:hover {
    color: #ECFDF5;
    background-color: #132A21;
}
QPushButton#tabBtn:checked {
    background-color: #163327;
    color: #ECFDF5;
    border: 1px solid #285744;
}
QSlider#seekSlider::groove:horizontal, QSlider#volumeSlider::groove:horizontal {
    background: #173126;
    height: 6px;
    border-radius: 3px;
}
QSlider#seekSlider::sub-page:horizontal, QSlider#volumeSlider::sub-page:horizontal {
    background: #16A34A;
    border-radius: 3px;
}
QSlider#seekSlider::handle:horizontal, QSlider#volumeSlider::handle:horizontal {
    background: #22C55E;
    border: 1px solid #15803D;
    width: 14px;
    height: 14px;
    margin: -4px 0;
    border-radius: 7px;
}
QSlider#seekSlider::handle:horizontal:hover, QSlider#volumeSlider::handle:horizontal:hover {
    background: #4ADE80;
}
QProgressBar#scanProgress {
    background-color: #132A21;
    border: none;
    border-radius: 2px;
}
QProgressBar#scanProgress::chunk {
    background-color: #22C55E;
    border-radius: 2px;
}
QScrollArea#sourcesScroll, QScrollArea#libraryScroll, QScrollArea#settingsScroll {
    background-color: transparent;
    border: none;
}
QWidget#sourcesContainer, QWidget#libraryContainer, QWidget#settingsContainer {
    background-color: transparent;
}
QFrame#sidebar {
    background-color: #0A1712;
    border: 1px solid #173126;
    border-radius: 14px;
}
QPushButton#navBtn {
    background-color: transparent;
    color: #8DB5A2;
    border: 1px solid transparent;
    border-radius: 9px;
    padding: 10px 14px;
    text-align: left;
    font-size: 13px;
    font-weight: 600;
}
QPushButton#navBtn:hover {
    background-color: #132A21;
    color: #ECFDF5;
}
QPushButton#navBtn:checked {
    background-color: #163327;
    color: #ECFDF5;
    border: 1px solid #22C55E;
}
QPushButton#nowPlayingBtn {
    background-color: #0E3A2A;
    color: #6EE7B7;
    border: 1px solid #10B981;
    border-radius: 9px;
    padding: 9px 12px;
    text-align: left;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#nowPlayingBtn:hover {
    background-color: #164E38;
    color: #ECFDF5;
}
QSpinBox#settingsSpin {
    background-color: #081410;
    color: #ECFDF5;
    border: 1px solid #1F3E31;
    border-radius: 8px;
    padding: 5px 8px;
    font-size: 12px;
    font-weight: 600;
    min-width: 58px;
}
QSpinBox#settingsSpin:focus {
    border: 1px solid #22C55E;
}
QPushButton#stepperBtn {
    background-color: #132A21;
    color: #ECFDF5;
    border: 1px solid #224738;
    border-radius: 7px;
    font-size: 14px;
    font-weight: 700;
    min-width: 28px;
    max-width: 28px;
    min-height: 28px;
    max-height: 28px;
    padding: 0px;
}
QPushButton#stepperBtn:hover {
    background-color: #1B3B2E;
    border-color: #22C55E;
}
QFrame#libraryToolbar {
    background-color: #091510;
    border: 1px solid #162E24;
    border-radius: 10px;
}
QLabel#libraryCountPill {
    background-color: #10241C;
    color: #8DB5A2;
    border: 1px solid #1C3A2D;
    border-radius: 8px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
}
QPushButton#watchedActiveBtn {
    background-color: #064E3B;
    color: #6EE7B7;
    border: 1px solid #10B981;
    border-radius: 7px;
    padding: 5px 10px;
    font-size: 11px;
    font-weight: 600;
}
QPushButton#watchedActiveBtn:hover {
    background-color: #065F46;
    color: #ECFDF5;
}
QFrame#libraryCard, QFrame#libraryGroupCard {
    background-color: #0A1712;
    border: 1px solid #173126;
    border-radius: 10px;
}
QFrame#libraryCard:hover, QFrame#libraryGroupCard:hover {
    background-color: #0F221A;
    border: 1px solid #22C55E;
}
QLabel#librarySectionTitle {
    color: #6F9986;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.8px;
}
QLineEdit#librarySearch {
    background-color: #081410;
    color: #ECFDF5;
    border: 1px solid #1F3E31;
    border-radius: 8px;
    padding: 6px 10px;
    font-size: 12px;
    selection-background-color: #15803D;
}
QLineEdit#librarySearch:focus {
    border: 1px solid #22C55E;
}
QComboBox#libraryCombo {
    background-color: #081410;
    color: #ECFDF5;
    border: 1px solid #1F3E31;
    border-radius: 8px;
    padding: 5px 10px;
    font-size: 11px;
}
QComboBox#libraryCombo:hover {
    border-color: #285744;
}
QComboBox#libraryCombo:focus {
    border: 1px solid #22C55E;
}
QComboBox#libraryCombo QAbstractItemView {
    background-color: #081410;
    color: #ECFDF5;
    border: 1px solid #1F3E31;
    selection-background-color: #15803D;
    selection-color: #FFFFFF;
}
QPlainTextEdit#reportView {
    background-color: #081410;
    color: #D1E7DC;
    border: 1px solid #1F3E31;
    border-radius: 10px;
    padding: 12px;
    font-family: "JetBrains Mono", "DejaVu Sans Mono", monospace;
    font-size: 12px;
    selection-background-color: #15803D;
}
QScrollBar:vertical {
    background: #07120E;
    width: 8px;
    border-radius: 4px;
}
QScrollBar::handle:vertical {
    background: #224738;
    border-radius: 4px;
    min-height: 24px;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
"""

DARK_STYLESHEET = DARK_GREEN_STYLESHEET

_STATUS_PILL_STYLES: dict[str, tuple[str, str, str]] = {
    "Ready": ("#132A21", "#8DB5A2", "#224738"),
    "Scanning": ("#0E3A2A", "#6EE7B7", "#10B981"),
    ExtractionStatus.SUCCESS.value: ("#064E3B", "#6EE7B7", "#10B981"),
    ExtractionStatus.PARTIAL_STREAM_ONLY.value: ("#3F2A08", "#FCD34D", "#B45309"),
    ExtractionStatus.FAILED_DRM_PROTECTED.value: ("#450A18", "#FDA4AF", "#E11D48"),
    ExtractionStatus.NO_VIDEO_FOUND.value: ("#132A21", "#B7D4C5", "#2E5443"),
}


class ThumbnailPreview(QLabel):
    """Fixed 16:9 rounded video thumbnail widget with placeholder and resolution badge."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(THUMBNAIL_WIDTH, THUMBNAIL_HEIGHT)
        self.has_image = False
        self.set_placeholder("Video thumbnail preview")

    def set_placeholder(self, message: str = "Video thumbnail preview") -> None:
        self.has_image = False
        canvas = QPixmap(THUMBNAIL_WIDTH, THUMBNAIL_HEIGHT)
        canvas.fill(Qt.GlobalColor.transparent)

        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        clip = QPainterPath()
        clip.addRoundedRect(0, 0, THUMBNAIL_WIDTH, THUMBNAIL_HEIGHT, 12, 12)
        painter.setClipPath(clip)

        grad = QLinearGradient(0, 0, THUMBNAIL_WIDTH, THUMBNAIL_HEIGHT)
        grad.setColorAt(0.0, QColor("#0F241B"))
        grad.setColorAt(1.0, QColor("#07120E"))
        painter.fillRect(0, 0, THUMBNAIL_WIDTH, THUMBNAIL_HEIGHT, grad)

        # Subtle center play circle
        cx, cy = THUMBNAIL_WIDTH // 2, THUMBNAIL_HEIGHT // 2 - 12
        painter.setBrush(QColor("#132A21"))
        painter.setPen(QPen(QColor("#234B3B"), 1.2))
        painter.drawEllipse(cx - 20, cy - 20, 40, 40)

        triangle = QPolygonF(
            [
                QPointF(cx - 5, cy - 8),
                QPointF(cx - 5, cy + 8),
                QPointF(cx + 9, cy),
            ]
        )
        painter.setBrush(QColor("#22C55E"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPolygon(triangle)

        painter.setPen(QColor("#6F9986"))
        font = QFont(self.font())
        font.setPointSize(9)
        painter.setFont(font)
        painter.drawText(
            QRect(16, cy + 28, THUMBNAIL_WIDTH - 32, 24),
            Qt.AlignmentFlag.AlignCenter,
            message,
        )

        painter.setClipping(False)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#1B382C"), 1.2))
        painter.drawRoundedRect(1, 1, THUMBNAIL_WIDTH - 2, THUMBNAIL_HEIGHT - 2, 12, 12)
        painter.end()

        self.setPixmap(canvas)

    def set_thumbnail_bytes(
        self,
        data: bytes | None,
        *,
        badge_text: str | None = None,
        empty_message: str = "No thumbnail available",
    ) -> bool:
        if not data or not is_safe_image_bytes(data):
            self.set_placeholder(empty_message)
            return False

        raw = QPixmap()
        if not raw.loadFromData(data) or raw.isNull():
            self.set_placeholder(empty_message)
            return False

        scaled = raw.scaled(
            THUMBNAIL_WIDTH,
            THUMBNAIL_HEIGHT,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        crop_x = max(0, (scaled.width() - THUMBNAIL_WIDTH) // 2)
        crop_y = max(0, (scaled.height() - THUMBNAIL_HEIGHT) // 2)
        cropped = scaled.copy(crop_x, crop_y, THUMBNAIL_WIDTH, THUMBNAIL_HEIGHT)

        canvas = QPixmap(THUMBNAIL_WIDTH, THUMBNAIL_HEIGHT)
        canvas.fill(Qt.GlobalColor.transparent)

        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        clip = QPainterPath()
        clip.addRoundedRect(0, 0, THUMBNAIL_WIDTH, THUMBNAIL_HEIGHT, 12, 12)
        painter.setClipPath(clip)
        painter.drawPixmap(0, 0, cropped)

        scrim_top = THUMBNAIL_HEIGHT - 44
        scrim = QLinearGradient(0, scrim_top, 0, THUMBNAIL_HEIGHT)
        scrim.setColorAt(0.0, QColor(4, 11, 8, 0))
        scrim.setColorAt(1.0, QColor(4, 11, 8, 175))
        painter.fillRect(0, scrim_top, THUMBNAIL_WIDTH, 44, scrim)

        if badge_text:
            font = QFont(self.font())
            font.setPointSize(8)
            font.setBold(True)
            painter.setFont(font)
            fm = painter.fontMetrics()
            tw = fm.horizontalAdvance(badge_text)
            pill_w = min(tw + 16, THUMBNAIL_WIDTH - 20)
            pill_h = 22
            px = THUMBNAIL_WIDTH - pill_w - 10
            py = THUMBNAIL_HEIGHT - pill_h - 10
            painter.setBrush(QColor(7, 18, 14, 215))
            painter.setPen(QPen(QColor(255, 255, 255, 45), 1.0))
            painter.drawRoundedRect(px, py, pill_w, pill_h, 6, 6)
            painter.setPen(QColor("#ECFDF5"))
            painter.drawText(QRect(px, py, pill_w, pill_h), Qt.AlignmentFlag.AlignCenter, badge_text)

        painter.setClipping(False)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#224738"), 1.2))
        painter.drawRoundedRect(1, 1, THUMBNAIL_WIDTH - 2, THUMBNAIL_HEIGHT - 2, 12, 12)
        painter.end()

        self.has_image = True
        self.setPixmap(canvas)
        return True


def _make_chip(text: str, bg: str, fg: str, border: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setStyleSheet(
        f"background-color: {bg}; color: {fg}; border: 1px solid {border}; "
        "border-radius: 6px; padding: 3px 8px; font-size: 11px; font-weight: 600;"
    )
    return lbl


_RES_TOKEN_RE = re.compile(r"\b(\d{3,4}p|\d{3,4}x\d{3,4})\b", re.IGNORECASE)


def _short_resolution_label(resolution: str, media_format_value: str) -> str:
    if not resolution or resolution == "Unknown":
        return media_format_value
    m = _RES_TOKEN_RE.search(resolution)
    if m:
        return m.group(1)
    return resolution if len(resolution) <= 18 else resolution[:15] + "..."


def _short_headers_label(required_headers: str) -> str:
    if not required_headers or required_headers == "None":
        return "Headers: None"
    lower = required_headers.lower()
    if "cookies" in lower and "referer" in lower:
        return "Cookies + Referer"
    if "cookies" in lower:
        return "Requires Cookies"
    if "referer" in lower:
        return "Requires Referer"
    if "user-agent" in lower:
        return "Requires User-Agent"
    return required_headers if len(required_headers) <= 22 else required_headers[:19] + "..."


class SourceCard(QFrame):
    """Compact card displaying one detected MediaSource with Play and Copy URL actions."""

    play_requested = pyqtSignal(object)

    def __init__(self, source: MediaSource, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sourceCard")
        self.source = source

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(8)

        if source.is_stream:
            fmt_chip = _make_chip(source.media_format.value, "#3F2A08", "#FCD34D", "#B45309")
        else:
            fmt_chip = _make_chip(source.media_format.value, "#064E3B", "#6EE7B7", "#10B981")
        top.addWidget(fmt_chip)

        res_chip = _make_chip(
            _short_resolution_label(source.resolution, source.media_format.value),
            "#132A21",
            "#D1E7DC",
            "#224738",
        )
        res_chip.setToolTip(source.resolution)
        top.addWidget(res_chip)

        hdr_text = _short_headers_label(source.required_headers)
        if source.required_headers == "None":
            hdr_chip = _make_chip(hdr_text, "#081410", "#8DB5A2", "#173126")
        else:
            hdr_chip = _make_chip(hdr_text, "#0E3A2A", "#A7F3D0", "#10B981")
        hdr_chip.setToolTip(source.required_headers)
        top.addWidget(hdr_chip)

        top.addStretch(1)

        self.play_btn = QPushButton("Play")
        self.play_btn.setObjectName("smallPrimaryBtn")
        self.play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play_btn.clicked.connect(lambda: self.play_requested.emit(self.source))
        top.addWidget(self.play_btn)

        self.copy_btn = QPushButton("Copy URL")
        self.copy_btn.setObjectName("smallBtn")
        self.copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_btn.clicked.connect(self._copy_url)
        top.addWidget(self.copy_btn)
        layout.addLayout(top)

        self.url_line = QLineEdit(source.url)
        self.url_line.setObjectName("sourceUrlLine")
        self.url_line.setReadOnly(True)
        self.url_line.setCursorPosition(0)
        layout.addWidget(self.url_line)

    def _copy_url(self) -> None:
        QApplication.clipboard().setText(self.source.url)
        self.copy_btn.setText("Copied!")
        QTimer.singleShot(1200, lambda: self.copy_btn.setText("Copy URL"))


class ExtractionWorker(QThread):
    """Background worker thread executing extract_media without blocking the UI."""

    completed = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, url: str, config: ExtractionConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.url = url
        self.config = config

    def run(self) -> None:
        try:
            result = extract_media(self.url, config=self.config)
            self.completed.emit(result)
        except Exception as exc:
            self.failed.emit(str(exc))


class UpdateCheckWorker(QThread):
    """Background worker checking GitHub Releases for a newer version."""

    completed = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, current_version: str = __version__, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._current_version = current_version

    def run(self) -> None:
        try:
            info = check_for_updates(current_version=self._current_version)
            self.completed.emit(info)
        except Exception as exc:
            self.failed.emit(str(exc))


class UpdateDownloadWorker(QThread):
    """Background worker downloading and verifying a Windows release archive."""

    progress = pyqtSignal(int, int)
    completed = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, info: UpdateInfo, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._info = info
        self._cancelled = False

    def request_cancel(self) -> None:
        """Signal cooperative cancellation to the update download loop."""
        self._cancelled = True

    def run(self) -> None:
        try:
            zip_path = download_and_verify_update(
                self._info,
                progress_cb=lambda done, total: self.progress.emit(done, total),
                cancel_check=lambda: self._cancelled,
            )
            self.completed.emit(zip_path)
        except Exception as exc:
            self.failed.emit(str(exc))


class MainWindow(QMainWindow):
    """Main desktop window for video-src-extractor."""

    PAGE_LIBRARY = 0
    PAGE_EXTRACTOR = 1
    PAGE_SETTINGS = 2
    PAGE_PLAYER = 3

    def __init__(
        self,
        initial_url: str | None = None,
        *,
        allow_private_networks: bool = False,
        library_db_path: Path | None = None,
        check_updates_on_startup: bool | None = None,
    ) -> None:
        super().__init__()
        self._allow_private_networks = allow_private_networks
        self.setWindowTitle("Video Source Extractor")
        self.resize(1120, 740)
        self.setMinimumSize(900, 620)
        self.setStyleSheet(DARK_GREEN_STYLESHEET)

        self._worker: ExtractionWorker | None = None
        self._update_check_worker: UpdateCheckWorker | None = None
        self._update_download_worker: UpdateDownloadWorker | None = None
        self._update_check_silent: bool = False
        self._latest_update_info: UpdateInfo | None = None
        self._current_result: ExtractionResult | None = None
        self._player_return_page: int = self.PAGE_LIBRARY

        root = QWidget()
        root.setObjectName("centralRoot")
        self.setCentralWidget(root)

        outer = QHBoxLayout(root)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(14)

        # Left navigation sidebar
        self.sidebar = QFrame()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setFixedWidth(212)
        side_layout = QVBoxLayout(self.sidebar)
        side_layout.setContentsMargins(14, 16, 14, 14)
        side_layout.setSpacing(8)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        brand_badge = QLabel()
        brand_badge.setFixedSize(32, 32)
        brand_badge.setPixmap(make_brand_badge_pixmap(32))
        brand_row.addWidget(brand_badge, alignment=Qt.AlignmentFlag.AlignVCenter)

        brand_text = QVBoxLayout()
        brand_text.setSpacing(1)
        brand_title = QLabel("Video Extractor")
        brand_title.setStyleSheet("color: #ECFDF5; font-size: 14px; font-weight: 700;")
        brand_subtitle = QLabel("Media Library & Player")
        brand_subtitle.setStyleSheet("color: #8DB5A2; font-size: 11px;")
        brand_text.addWidget(brand_title)
        brand_text.addWidget(brand_subtitle)
        brand_row.addLayout(brand_text)
        side_layout.addLayout(brand_row)
        side_layout.addSpacing(4)
        side_layout.addWidget(make_divider())
        side_layout.addSpacing(4)

        nav_eyebrow = QLabel("NAVIGATION")
        nav_eyebrow.setObjectName("eyebrow")
        side_layout.addWidget(nav_eyebrow)

        self.library_tab_btn = QPushButton("Media Library")
        self.library_tab_btn.setIcon(make_nav_icon("library", "#8DB5A2"))
        self.extractor_tab_btn = QPushButton("Source Extractor")
        self.extractor_tab_btn.setIcon(make_nav_icon("extractor", "#8DB5A2"))
        self.settings_tab_btn = QPushButton("Settings")
        self.settings_tab_btn.setIcon(make_nav_icon("settings", "#8DB5A2"))
        self.nav_buttons = [
            self.library_tab_btn,
            self.extractor_tab_btn,
            self.settings_tab_btn,
        ]
        for btn in self.nav_buttons:
            btn.setObjectName("navBtn")
            btn.setIconSize(QSize(16, 16))
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            side_layout.addWidget(btn)

        self.library_tab_btn.clicked.connect(lambda: self._switch_page(self.PAGE_LIBRARY))
        self.extractor_tab_btn.clicked.connect(lambda: self._switch_page(self.PAGE_EXTRACTOR))
        self.settings_tab_btn.clicked.connect(lambda: self._switch_page(self.PAGE_SETTINGS))

        side_layout.addStretch(1)

        self.update_available_btn = QPushButton("Update Available")
        self.update_available_btn.setObjectName("nowPlayingBtn")
        self.update_available_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_available_btn.setVisible(False)
        self.update_available_btn.clicked.connect(lambda: self._switch_page(self.PAGE_SETTINGS))
        side_layout.addWidget(self.update_available_btn)

        self.now_playing_btn = QPushButton("Now Playing")
        self.now_playing_btn.setIcon(make_nav_icon("play", "#6EE7B7"))
        self.now_playing_btn.setIconSize(QSize(14, 14))
        self.now_playing_btn.setObjectName("nowPlayingBtn")
        self.now_playing_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.now_playing_btn.setVisible(False)
        self.now_playing_btn.clicked.connect(lambda: self._switch_page(self.PAGE_PLAYER))
        side_layout.addWidget(self.now_playing_btn)

        outer.addWidget(self.sidebar)

        # Main page stack
        self.main_stack = QStackedWidget()
        outer.addWidget(self.main_stack, stretch=1)

        # Page 0: Default Start Page — Media Library
        library_page = QFrame()
        library_page.setObjectName("card")
        lib_page_layout = QVBoxLayout(library_page)
        lib_page_layout.setContentsMargins(16, 14, 16, 14)
        lib_page_layout.setSpacing(10)

        lib_hdr = QHBoxLayout()
        lib_title_box = QVBoxLayout()
        lib_title_box.setSpacing(2)
        lib_title = QLabel("Media Library")
        lib_title.setObjectName("appTitle")
        lib_sub = QLabel("Browse and play your cataloged local videos")
        lib_sub.setObjectName("appSubtitle")
        lib_title_box.addWidget(lib_title)
        lib_title_box.addWidget(lib_sub)
        lib_hdr.addLayout(lib_title_box)
        lib_hdr.addStretch(1)
        lib_page_layout.addLayout(lib_hdr)

        self.media_library = MediaLibraryWidget(db_path=library_db_path)
        lib_page_layout.addWidget(self.media_library, stretch=1)
        self.main_stack.addWidget(library_page)

        # Page 1: Source Extractor
        extractor_page = QWidget()
        ext_layout = QVBoxLayout(extractor_page)
        ext_layout.setContentsMargins(0, 0, 0, 0)
        ext_layout.setSpacing(12)

        ext_header = QHBoxLayout()
        ext_header.setSpacing(12)
        ext_title_box = QVBoxLayout()
        ext_title_box.setSpacing(2)
        ext_title_lbl = QLabel("Source Extractor")
        ext_title_lbl.setObjectName("appTitle")
        ext_subtitle_lbl = QLabel("Inspect webpages and capture playable video streams")
        ext_subtitle_lbl.setObjectName("appSubtitle")
        ext_title_box.addWidget(ext_title_lbl)
        ext_title_box.addWidget(ext_subtitle_lbl)
        ext_header.addLayout(ext_title_box)
        ext_header.addStretch(1)

        self.status_pill = QLabel("Ready")
        self._set_status_pill("Ready")
        ext_header.addWidget(self.status_pill, alignment=Qt.AlignmentFlag.AlignVCenter)

        self.extractor_options_btn = QPushButton("Options")
        self.extractor_options_btn.setObjectName("smallBtn")
        self.extractor_options_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.extractor_options_btn.setToolTip("Open Source Extractor settings")
        self.extractor_options_btn.clicked.connect(lambda: self._switch_page(self.PAGE_SETTINGS))
        ext_header.addWidget(self.extractor_options_btn, alignment=Qt.AlignmentFlag.AlignVCenter)
        ext_layout.addLayout(ext_header)

        controls_card = QFrame()
        controls_card.setObjectName("card")
        controls_layout = QVBoxLayout(controls_card)
        controls_layout.setContentsMargins(16, 14, 16, 14)
        controls_layout.setSpacing(10)

        input_row = QHBoxLayout()
        input_row.setSpacing(10)
        self.url_input = QLineEdit()
        self.url_input.setObjectName("urlInput")
        self.url_input.setPlaceholderText("Paste webpage URL to inspect (https://...)")
        if initial_url:
            self.url_input.setText(initial_url)
        self.url_input.returnPressed.connect(self.start_extraction)
        input_row.addWidget(self.url_input, stretch=1)

        self.extract_btn = QPushButton("Extract")
        self.extract_btn.setObjectName("primaryBtn")
        self.extract_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.extract_btn.clicked.connect(self.start_extraction)
        input_row.addWidget(self.extract_btn)

        self.clear_btn = QPushButton("Clear")
        self.clear_btn.setObjectName("secondaryBtn")
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.clicked.connect(self.reset_view)
        input_row.addWidget(self.clear_btn)
        controls_layout.addLayout(input_row)

        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("scanProgress")
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(4)
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setVisible(False)
        controls_layout.addWidget(self.progress_bar)
        ext_layout.addWidget(controls_card)

        content_row = QHBoxLayout()
        content_row.setSpacing(14)

        preview_card = QFrame()
        preview_card.setObjectName("card")
        preview_card.setFixedWidth(THUMBNAIL_WIDTH + 34)
        preview_layout = QVBoxLayout(preview_card)
        preview_layout.setContentsMargins(16, 14, 16, 16)
        preview_layout.setSpacing(10)

        preview_eyebrow = QLabel("PREVIEW")
        preview_eyebrow.setObjectName("eyebrow")
        preview_layout.addWidget(preview_eyebrow)

        self.thumbnail_preview = ThumbnailPreview()
        preview_layout.addWidget(self.thumbnail_preview)

        self.title_label = QLabel("No page scanned")
        self.title_label.setObjectName("previewTitle")
        self.title_label.setWordWrap(True)
        preview_layout.addWidget(self.title_label)

        self.summary_label = QLabel("Enter a public URL and click Extract to inspect video sources.")
        self.summary_label.setObjectName("previewSummary")
        self.summary_label.setWordWrap(True)
        preview_layout.addWidget(self.summary_label)

        self.meta_label = QLabel("")
        self.meta_label.setObjectName("previewMeta")
        self.meta_label.setWordWrap(True)
        preview_layout.addWidget(self.meta_label)

        self.preview_play_btn = QPushButton("Play in Media Player")
        self.preview_play_btn.setObjectName("primaryBtn")
        self.preview_play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.preview_play_btn.setEnabled(False)
        self.preview_play_btn.clicked.connect(self._play_primary_source)
        preview_layout.addWidget(self.preview_play_btn)

        preview_layout.addStretch(1)
        content_row.addWidget(preview_card)

        results_card = QFrame()
        results_card.setObjectName("card")
        results_layout = QVBoxLayout(results_card)
        results_layout.setContentsMargins(16, 14, 16, 14)
        results_layout.setSpacing(10)

        tab_bar = QHBoxLayout()
        tab_bar.setSpacing(6)

        self.sources_tab_btn = QPushButton("Detected Sources")
        self.sources_tab_btn.setObjectName("tabBtn")
        self.sources_tab_btn.setCheckable(True)
        self.sources_tab_btn.setChecked(True)
        self.sources_tab_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        self.report_tab_btn = QPushButton("Full Report")
        self.report_tab_btn.setObjectName("tabBtn")
        self.report_tab_btn.setCheckable(True)
        self.report_tab_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        self.sources_tab_btn.clicked.connect(lambda: self._switch_extractor_tab(0))
        self.report_tab_btn.clicked.connect(lambda: self._switch_extractor_tab(1))

        tab_bar.addWidget(self.sources_tab_btn)
        tab_bar.addWidget(self.report_tab_btn)
        tab_bar.addStretch(1)

        self.copy_report_btn = QPushButton("Copy Report")
        self.copy_report_btn.setObjectName("smallBtn")
        self.copy_report_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_report_btn.setEnabled(False)
        self.copy_report_btn.clicked.connect(self._copy_report)
        tab_bar.addWidget(self.copy_report_btn)

        self.save_report_btn = QPushButton("Save Report...")
        self.save_report_btn.setObjectName("smallBtn")
        self.save_report_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_report_btn.setEnabled(False)
        self.save_report_btn.clicked.connect(self._save_report)
        tab_bar.addWidget(self.save_report_btn)

        results_layout.addLayout(tab_bar)

        self.extractor_stack = QStackedWidget()

        self.sources_scroll = QScrollArea()
        self.sources_scroll.setObjectName("sourcesScroll")
        self.sources_scroll.setWidgetResizable(True)
        self.sources_container = QWidget()
        self.sources_container.setObjectName("sourcesContainer")
        self.sources_list_layout = QVBoxLayout(self.sources_container)
        self.sources_list_layout.setContentsMargins(0, 4, 4, 4)
        self.sources_list_layout.setSpacing(10)
        self.sources_scroll.setWidget(self.sources_container)
        self.extractor_stack.addWidget(self.sources_scroll)

        self.report_view = QPlainTextEdit()
        self.report_view.setObjectName("reportView")
        self.report_view.setReadOnly(True)
        self.report_view.setPlaceholderText("Extraction report will appear here...")
        self.extractor_stack.addWidget(self.report_view)

        results_layout.addWidget(self.extractor_stack, stretch=1)
        content_row.addWidget(results_card, stretch=1)
        ext_layout.addLayout(content_row, stretch=1)
        self.main_stack.addWidget(extractor_page)

        # Page 2: Settings
        settings_scroll = QScrollArea()
        settings_scroll.setObjectName("settingsScroll")
        settings_scroll.setWidgetResizable(True)
        settings_container = QWidget()
        settings_container.setObjectName("settingsContainer")
        settings_layout = QVBoxLayout(settings_container)
        settings_layout.setContentsMargins(0, 0, 4, 4)
        settings_layout.setSpacing(14)

        settings_title = QLabel("Settings")
        settings_title.setObjectName("appTitle")
        settings_sub = QLabel("Configure your local media library, playback, and source extractor")
        settings_sub.setObjectName("appSubtitle")
        settings_layout.addWidget(settings_title)
        settings_layout.addWidget(settings_sub)

        # Card 1: Media Library Settings
        lib_settings_card = QFrame()
        lib_settings_card.setObjectName("card")
        lib_settings_card.setMaximumWidth(780)
        lib_set_layout = QVBoxLayout(lib_settings_card)
        lib_set_layout.setContentsMargins(16, 14, 16, 14)
        lib_set_layout.setSpacing(10)

        lib_set_hdr = QLabel("MEDIA LIBRARY")
        lib_set_hdr.setObjectName("eyebrow")
        lib_set_layout.addWidget(lib_set_hdr)
        lib_set_sub = QLabel("Manage local video folders and catalog database storage")
        lib_set_sub.setObjectName("previewMeta")
        lib_set_layout.addWidget(lib_set_sub)
        lib_set_layout.addWidget(make_divider())

        self.settings_db_path_label = QLabel(f"Catalog database: {self.media_library.store.db_path}")
        self.settings_db_path_label.setObjectName("previewMeta")
        self.settings_db_path_label.setWordWrap(True)
        lib_set_layout.addWidget(self.settings_db_path_label)

        self.settings_folders_label = QLabel("")
        self.settings_folders_label.setObjectName("previewSummary")
        lib_set_layout.addWidget(self.settings_folders_label)

        lib_btn_row = QHBoxLayout()
        lib_btn_row.setSpacing(8)
        self.settings_add_folder_btn = QPushButton("Add Media Folder...")
        self.settings_add_folder_btn.setObjectName("smallPrimaryBtn")
        self.settings_add_folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_add_folder_btn.clicked.connect(self.media_library._prompt_add_folder)
        lib_btn_row.addWidget(self.settings_add_folder_btn)

        self.settings_rescan_btn = QPushButton("Rescan All Folders")
        self.settings_rescan_btn.setObjectName("smallBtn")
        self.settings_rescan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_rescan_btn.clicked.connect(lambda: self.media_library.start_scan(None))
        lib_btn_row.addWidget(self.settings_rescan_btn)
        lib_btn_row.addStretch(1)
        lib_set_layout.addLayout(lib_btn_row)
        settings_layout.addWidget(lib_settings_card)

        # Card 2: Playback Settings
        pb_settings_card = QFrame()
        pb_settings_card.setObjectName("card")
        pb_settings_card.setMaximumWidth(780)
        pb_set_layout = QVBoxLayout(pb_settings_card)
        pb_set_layout.setContentsMargins(16, 14, 16, 14)
        pb_set_layout.setSpacing(10)

        pb_set_hdr = QLabel("PLAYBACK")
        pb_set_hdr.setObjectName("eyebrow")
        pb_set_layout.addWidget(pb_set_hdr)
        pb_set_sub = QLabel("Adjust fullscreen overlay and player behavior")
        pb_set_sub.setObjectName("previewMeta")
        pb_set_layout.addWidget(pb_set_sub)
        pb_set_layout.addWidget(make_divider())

        hide_delay_row = QHBoxLayout()
        hide_delay_row.setSpacing(8)
        hide_delay_lbl = QLabel("Fullscreen controls auto-hide delay")
        hide_delay_lbl.setObjectName("previewSummary")
        hide_delay_row.addWidget(hide_delay_lbl)
        hide_delay_row.addStretch(1)

        self.fs_delay_minus_btn = QPushButton("−")
        self.fs_delay_minus_btn.setObjectName("stepperBtn")
        self.fs_delay_minus_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        hide_delay_row.addWidget(self.fs_delay_minus_btn)

        self.fs_hide_delay_spin = QSpinBox()
        self.fs_hide_delay_spin.setObjectName("settingsSpin")
        self.fs_hide_delay_spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.fs_hide_delay_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.fs_hide_delay_spin.setRange(1, 60)
        self.fs_hide_delay_spin.setSuffix(" s")
        self.fs_hide_delay_spin.setValue(5)
        hide_delay_row.addWidget(self.fs_hide_delay_spin)

        self.fs_delay_plus_btn = QPushButton("+")
        self.fs_delay_plus_btn.setObjectName("stepperBtn")
        self.fs_delay_plus_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        hide_delay_row.addWidget(self.fs_delay_plus_btn)

        self.fs_delay_minus_btn.clicked.connect(
            lambda: self.fs_hide_delay_spin.setValue(self.fs_hide_delay_spin.value() - 1)
        )
        self.fs_delay_plus_btn.clicked.connect(
            lambda: self.fs_hide_delay_spin.setValue(self.fs_hide_delay_spin.value() + 1)
        )
        pb_set_layout.addLayout(hide_delay_row)
        settings_layout.addWidget(pb_settings_card)

        # Card 3: Source Extractor Settings
        ext_settings_card = QFrame()
        ext_settings_card.setObjectName("card")
        ext_settings_card.setMaximumWidth(780)
        ext_set_layout = QVBoxLayout(ext_settings_card)
        ext_set_layout.setContentsMargins(16, 14, 16, 14)
        ext_set_layout.setSpacing(10)

        ext_set_hdr = QLabel("SOURCE EXTRACTOR")
        ext_set_hdr.setObjectName("eyebrow")
        ext_set_layout.addWidget(ext_set_hdr)
        ext_set_sub = QLabel("Configure Playwright browser inspection, verification, and report output")
        ext_set_sub.setObjectName("previewMeta")
        ext_set_layout.addWidget(ext_set_sub)
        ext_set_layout.addWidget(make_divider())

        self.verify_checkbox = ModernCheckBox("Verify URLs & Headers")
        self.verify_checkbox.setChecked(True)
        self.headful_checkbox = ModernCheckBox("Show Browser Window")
        self.headful_checkbox.setChecked(False)
        self.extended_wait_checkbox = ModernCheckBox("Extended Wait (5s)")
        self.extended_wait_checkbox.setChecked(True)
        self.thumbnail_checkbox = ModernCheckBox("Capture Thumbnail")
        self.thumbnail_checkbox.setChecked(True)
        self.strict_js_checkbox = ModernCheckBox("Strict JS Isolation (Disable V8 JIT)")
        self.strict_js_checkbox.setChecked(False)
        self.json_checkbox = ModernCheckBox("JSON Output for Full Report")
        self.json_checkbox.setChecked(False)
        self.json_checkbox.toggled.connect(self._refresh_report_text)

        for cb in (
            self.verify_checkbox,
            self.headful_checkbox,
            self.extended_wait_checkbox,
            self.thumbnail_checkbox,
            self.strict_js_checkbox,
            self.json_checkbox,
        ):
            ext_set_layout.addWidget(cb)
        settings_layout.addWidget(ext_settings_card)

        # Card 4: Updates Settings
        upd_settings_card = QFrame()
        upd_settings_card.setObjectName("card")
        upd_settings_card.setMaximumWidth(780)
        upd_set_layout = QVBoxLayout(upd_settings_card)
        upd_set_layout.setContentsMargins(16, 14, 16, 14)
        upd_set_layout.setSpacing(10)

        upd_set_hdr = QLabel("UPDATES")
        upd_set_hdr.setObjectName("eyebrow")
        upd_set_layout.addWidget(upd_set_hdr)
        upd_set_sub = QLabel("Check GitHub Releases for new Windows builds and install updates")
        upd_set_sub.setObjectName("previewMeta")
        upd_set_layout.addWidget(upd_set_sub)
        upd_set_layout.addWidget(make_divider())

        self.version_label = QLabel(f"Current version: v{__version__}")
        self.version_label.setObjectName("previewSummary")
        upd_set_layout.addWidget(self.version_label)

        self.auto_update_checkbox = ModernCheckBox("Check for updates automatically on startup")
        self.auto_update_checkbox.setChecked(self._load_auto_update_setting())
        self.auto_update_checkbox.toggled.connect(self._on_auto_update_toggled)
        upd_set_layout.addWidget(self.auto_update_checkbox)

        self.update_status_label = QLabel("Click 'Check for Updates' to check GitHub Releases.")
        self.update_status_label.setObjectName("previewMeta")
        self.update_status_label.setWordWrap(True)
        upd_set_layout.addWidget(self.update_status_label)

        self.update_progress_bar = QProgressBar()
        self.update_progress_bar.setObjectName("scanProgress")
        self.update_progress_bar.setTextVisible(False)
        self.update_progress_bar.setFixedHeight(4)
        self.update_progress_bar.setVisible(False)
        upd_set_layout.addWidget(self.update_progress_bar)

        upd_btn_row = QHBoxLayout()
        upd_btn_row.setSpacing(8)
        self.check_updates_btn = QPushButton("Check for Updates")
        self.check_updates_btn.setObjectName("smallBtn")
        self.check_updates_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.check_updates_btn.clicked.connect(lambda: self.start_update_check(silent=False))
        upd_btn_row.addWidget(self.check_updates_btn)

        self.install_update_btn = QPushButton("Download & Install Update")
        self.install_update_btn.setObjectName("smallPrimaryBtn")
        self.install_update_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.install_update_btn.setVisible(False)
        self.install_update_btn.clicked.connect(self.install_available_update)
        upd_btn_row.addWidget(self.install_update_btn)
        upd_btn_row.addStretch(1)
        upd_set_layout.addLayout(upd_btn_row)
        settings_layout.addWidget(upd_settings_card)

        settings_layout.addStretch(1)

        settings_scroll.setWidget(settings_container)
        self.main_stack.addWidget(settings_scroll)

        # Page 3: Full-Width Media Player
        player_page = QFrame()
        player_page.setObjectName("card")
        player_page_layout = QVBoxLayout(player_page)
        player_page_layout.setContentsMargins(16, 14, 16, 14)
        player_page_layout.setSpacing(10)

        player_top_bar = QHBoxLayout()
        player_top_bar.setSpacing(10)
        self.player_back_btn = QPushButton("← Back to Media Library")
        self.player_back_btn.setObjectName("smallBtn")
        self.player_back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.player_back_btn.clicked.connect(self._return_from_player)
        player_top_bar.addWidget(self.player_back_btn)

        self.player_title_label = QLabel("Media Player")
        self.player_title_label.setObjectName("previewTitle")
        player_top_bar.addWidget(self.player_title_label, stretch=1)
        player_page_layout.addLayout(player_top_bar)

        self.media_player = MediaPlayerWidget(
            allow_private_networks=self._allow_private_networks
        )
        player_page_layout.addWidget(self.media_player, stretch=1)
        self.main_stack.addWidget(player_page)

        # Wire cross-component signals
        self.fs_hide_delay_spin.valueChanged.connect(
            lambda secs: self.media_player.set_fullscreen_hide_delay_ms(secs * 1000)
        )
        self.media_library.play_requested.connect(self._play_library_item)
        self.media_player.local_playback_progress.connect(
            self.media_library.record_playback_progress
        )

        self._render_empty_sources("Paste a URL above and click Extract to inspect video sources.")
        self._refresh_settings_summary()
        self._switch_page(self.PAGE_LIBRARY)

        should_auto_check = (
            check_updates_on_startup
            if check_updates_on_startup is not None
            else (is_windows_frozen_app() and self.auto_update_checkbox.isChecked())
        )
        if should_auto_check:
            QTimer.singleShot(800, lambda: self.start_update_check(silent=True))

    @property
    def _settings_file_path(self) -> Path:
        return self.media_library.store.db_path.parent / "settings.json"

    def _load_auto_update_setting(self) -> bool:
        try:
            if self._settings_file_path.is_file():
                data = json.loads(self._settings_file_path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and "auto_check_updates" in data:
                    return bool(data["auto_check_updates"])
        except (OSError, json.JSONDecodeError, ValueError):
            pass
        return True

    def _on_auto_update_toggled(self, enabled: bool) -> None:
        try:
            payload: dict[str, object] = {}
            if self._settings_file_path.is_file():
                existing = json.loads(self._settings_file_path.read_text(encoding="utf-8"))
                if isinstance(existing, dict):
                    payload.update(existing)
            payload["auto_check_updates"] = bool(enabled)
            self._settings_file_path.parent.mkdir(parents=True, exist_ok=True)
            self._settings_file_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except (OSError, json.JSONDecodeError, ValueError):
            pass

    def start_update_check(self, *, silent: bool = False) -> None:
        """Check GitHub Releases in a background thread for a newer app version."""
        if (
            self._update_check_worker is not None and self._update_check_worker.isRunning()
        ) or (
            self._update_download_worker is not None and self._update_download_worker.isRunning()
        ):
            return

        self._update_check_silent = silent
        self.check_updates_btn.setEnabled(False)
        if not silent:
            self.update_status_label.setText("Checking GitHub Releases for updates...")

        self._update_check_worker = UpdateCheckWorker(current_version=__version__, parent=self)
        self._update_check_worker.completed.connect(self._on_update_check_completed)
        self._update_check_worker.failed.connect(self._on_update_check_failed)
        self._update_check_worker.start()

    def _on_update_check_completed(self, info: UpdateInfo) -> None:
        self._latest_update_info = info
        self.check_updates_btn.setEnabled(True)

        if info.is_update_available:
            self.update_available_btn.setText(f"Update v{info.latest_version}")
            self.update_available_btn.setVisible(True)
            self.update_status_label.setText(
                f"Update available: v{info.latest_version} (current v{info.current_version})."
            )
            if is_windows_frozen_app() and info.download_url and info.checksum_url:
                self.install_update_btn.setText("Download & Install Update")
            else:
                self.install_update_btn.setText("Open Release Page")
            self.install_update_btn.setVisible(True)
        else:
            self.update_available_btn.setVisible(False)
            self.install_update_btn.setVisible(False)
            self.update_status_label.setText(
                f"You are up to date (v{info.current_version})."
            )

    def _on_update_check_failed(self, err_msg: str) -> None:
        self.check_updates_btn.setEnabled(True)
        if not self._update_check_silent:
            self.update_status_label.setText(f"Update check failed: {err_msg}")

    def install_available_update(self) -> None:
        """Download and apply the update on frozen Windows, or open the release page."""
        info = self._latest_update_info
        if info is None or not info.is_update_available:
            return

        if not (is_windows_frozen_app() and info.download_url and info.checksum_url):
            QDesktopServices.openUrl(QUrl(info.release_url))
            return

        if self._update_download_worker is not None and self._update_download_worker.isRunning():
            return

        self.check_updates_btn.setEnabled(False)
        self.install_update_btn.setEnabled(False)
        self.update_progress_bar.setRange(0, 0)
        self.update_progress_bar.setVisible(True)
        self.update_status_label.setText(f"Downloading v{info.latest_version}...")

        self._update_download_worker = UpdateDownloadWorker(info, parent=self)
        self._update_download_worker.progress.connect(self._on_update_download_progress)
        self._update_download_worker.completed.connect(self._on_update_downloaded)
        self._update_download_worker.failed.connect(self._on_update_download_failed)
        self._update_download_worker.start()

    def _on_update_download_progress(self, downloaded: int, total: int) -> None:
        if total > 0:
            self.update_progress_bar.setRange(0, total)
            self.update_progress_bar.setValue(downloaded)
            pct = int(round((downloaded / total) * 100))
            mb_done = downloaded / (1024 * 1024)
            mb_total = total / (1024 * 1024)
            self.update_status_label.setText(
                f"Downloading update... {pct}% ({mb_done:.1f} / {mb_total:.1f} MB)"
            )

    def _on_update_downloaded(self, zip_path: Path) -> None:
        self.update_progress_bar.setVisible(False)
        self.update_status_label.setText("Verified SHA-256. Restarting to apply update...")
        try:
            launch_windows_self_update(zip_path)
        except UpdateError as exc:
            self.check_updates_btn.setEnabled(True)
            self.install_update_btn.setEnabled(True)
            self.update_status_label.setText(f"Could not start updater: {exc}")
            return

        self.media_player.cleanup()
        self.media_library.cleanup()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def _on_update_download_failed(self, err_msg: str) -> None:
        self.update_progress_bar.setVisible(False)
        self.check_updates_btn.setEnabled(True)
        self.install_update_btn.setEnabled(True)
        self.update_status_label.setText(f"Update failed: {err_msg}")

    def _set_status_pill(self, label: str) -> None:
        bg, fg, border = _STATUS_PILL_STYLES.get(label, ("#132A21", "#D1E7DC", "#224738"))
        self.status_pill.setText(label)
        self.status_pill.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1px solid {border}; "
            "border-radius: 12px; padding: 5px 12px; font-size: 11px; font-weight: 700;"
        )

    def _refresh_settings_summary(self) -> None:
        folders = self.media_library.store.list_folders()
        self.settings_folders_label.setText(
            f"Cataloged folders: {len(folders)}"
            if folders
            else "Cataloged folders: None yet"
        )

    def _switch_page(self, index: int) -> None:
        current = self.main_stack.currentIndex()
        if current == self.PAGE_PLAYER and index != self.PAGE_PLAYER:
            self.media_player.pause()
        self.main_stack.setCurrentIndex(index)
        self.library_tab_btn.setChecked(index == self.PAGE_LIBRARY)
        self.extractor_tab_btn.setChecked(index == self.PAGE_EXTRACTOR)
        self.settings_tab_btn.setChecked(index == self.PAGE_SETTINGS)
        if index == self.PAGE_SETTINGS:
            self._refresh_settings_summary()

    def _switch_extractor_tab(self, index: int) -> None:
        self.extractor_stack.setCurrentIndex(index)
        self.sources_tab_btn.setChecked(index == 0)
        self.report_tab_btn.setChecked(index == 1)

    def _return_from_player(self) -> None:
        self._switch_page(self._player_return_page)

    def build_config(self) -> ExtractionConfig:
        """Build an ExtractionConfig from the current checkbox states."""
        return ExtractionConfig(
            timeout_seconds=30.0,
            interaction_wait_seconds=5.0 if self.extended_wait_checkbox.isChecked() else 2.5,
            headless=not self.headful_checkbox.isChecked(),
            verify_urls=self.verify_checkbox.isChecked(),
            capture_thumbnail=self.thumbnail_checkbox.isChecked(),
            allow_private_networks=self._allow_private_networks,
            strict_js_isolation=self.strict_js_checkbox.isChecked(),
        )

    def _clear_sources_layout(self) -> None:
        while self.sources_list_layout.count():
            item = self.sources_list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def _render_empty_sources(self, message: str) -> None:
        self._clear_sources_layout()
        lbl = QLabel(message)
        lbl.setObjectName("emptyState")
        lbl.setWordWrap(True)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.sources_list_layout.addWidget(lbl)

    def _set_busy(self, busy: bool) -> None:
        self.extract_btn.setEnabled(not busy)
        self.url_input.setEnabled(not busy)
        self.clear_btn.setEnabled(not busy)
        self.progress_bar.setVisible(busy)

    def start_extraction(self) -> None:
        """Validate input URL and launch extraction on a background thread."""
        if self._worker is not None and self._worker.isRunning():
            return

        url = self.url_input.text().strip()
        parsed = urlparse(url)
        if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
            self._set_status_pill("No Video Found")
            self.summary_label.setText("Please enter a valid URL starting with http:// or https://.")
            return

        self._switch_page(self.PAGE_EXTRACTOR)
        self._set_busy(True)
        self._set_status_pill("Scanning")
        self.preview_play_btn.setEnabled(False)
        self.media_player.stop()
        self.title_label.setText(parsed.netloc)
        self.summary_label.setText("Loading page and inspecting network & DOM...")
        self.meta_label.setText("")
        self.thumbnail_preview.set_placeholder("Capturing preview...")
        self._render_empty_sources("Scanning webpage in headless browser...")

        cfg = self.build_config()
        self._worker = ExtractionWorker(url, cfg, parent=self)
        self._worker.completed.connect(self._on_extraction_completed)
        self._worker.failed.connect(self._on_extraction_failed)
        self._worker.start()

    def _on_extraction_completed(self, result: ExtractionResult) -> None:
        self._set_busy(False)
        self.apply_result(result)

    def _on_extraction_failed(self, err_msg: str) -> None:
        self._set_busy(False)
        self._set_status_pill("No Video Found")
        self.summary_label.setText(f"Extraction error: {err_msg}")
        self.thumbnail_preview.set_placeholder("Extraction failed")
        self._render_empty_sources(f"Extraction error: {err_msg}")

    def apply_result(self, result: ExtractionResult) -> None:
        """Populate preview, thumbnail, source cards, and report text from an ExtractionResult."""
        self._current_result = result
        self._set_status_pill(result.status.value)
        self.copy_report_btn.setEnabled(True)
        self.save_report_btn.setEnabled(True)

        parsed = urlparse(result.target_url)
        display_title = result.page_title or parsed.netloc or result.target_url
        self.title_label.setText(display_title)

        count = len(result.sources)
        if result.status == ExtractionStatus.SUCCESS:
            self.summary_label.setText(f"Found {count} direct media source{'s' if count != 1 else ''}.")
        elif result.status == ExtractionStatus.PARTIAL_STREAM_ONLY:
            self.summary_label.setText(f"Found {count} adaptive stream{'s' if count != 1 else ''} (HLS / DASH).")
        elif result.status == ExtractionStatus.FAILED_DRM_PROTECTED:
            self.summary_label.setText("Protected by DRM or authenticated paywall. Stopped safely.")
        else:
            self.summary_label.setText("No playable video sources were detected.")

        meta_parts: list[str] = []
        if result.thumbnail_url:
            meta_parts.append("Thumbnail: Page poster / meta image")
        elif result.thumbnail_bytes:
            meta_parts.append("Thumbnail: Captured player frame")
        if result.blob_urls_detected:
            meta_parts.append(f"Blob URLs masked: {len(result.blob_urls_detected)}")
        self.meta_label.setText("\n".join(meta_parts))

        badge: str | None = None
        if result.sources:
            first = result.sources[0]
            badge = _short_resolution_label(first.resolution, first.media_format.value)
        self.thumbnail_preview.set_thumbnail_bytes(
            result.thumbnail_bytes,
            badge_text=badge,
            empty_message="No thumbnail available",
        )

        self._populate_sources_view(result)
        self.media_player.set_sources(result.sources)
        self.preview_play_btn.setEnabled(bool(result.sources))
        self._refresh_report_text()

    def _play_source(self, source: MediaSource) -> None:
        self._player_return_page = self.PAGE_EXTRACTOR
        self.player_back_btn.setText("← Back to Source Extractor")
        self.player_title_label.setText(f"{source.media_format.value} ({source.resolution})")
        self.now_playing_btn.setVisible(True)
        self._switch_page(self.PAGE_PLAYER)
        self.media_player.load_source(source, auto_play=True)

    def _play_library_item(self, item: LibraryItem, start_ms: int = 0) -> None:
        self._player_return_page = self.PAGE_LIBRARY
        self.player_back_btn.setText("← Back to Media Library")
        self.player_title_label.setText(item.title)
        self.now_playing_btn.setVisible(True)
        self._switch_page(self.PAGE_PLAYER)
        self.media_player.load_local_file(
            item.file_path,
            auto_play=True,
            start_position_ms=start_ms,
            title=item.title,
        )

    def _play_primary_source(self) -> None:
        if self._current_result and self._current_result.sources:
            self._play_source(self._current_result.sources[0])

    def _populate_sources_view(self, result: ExtractionResult) -> None:
        self._clear_sources_layout()

        for src in result.sources:
            card = SourceCard(src)
            card.play_requested.connect(self._play_source)
            self.sources_list_layout.addWidget(card)

        if result.status != ExtractionStatus.SUCCESS:
            card = QFrame()
            card.setObjectName("troubleshootCard")
            t_layout = QVBoxLayout(card)
            t_layout.setContentsMargins(12, 10, 12, 10)
            t_layout.setSpacing(6)

            hdr = QLabel("Troubleshooting / Next Steps")
            hdr.setStyleSheet("color: #ECFDF5; font-size: 12px; font-weight: 700;")
            t_layout.addWidget(hdr)

            if result.status == ExtractionStatus.PARTIAL_STREAM_ONLY and result.sources:
                msg = QLabel(
                    "Direct .mp4 download was unavailable; use yt-dlp or ffmpeg with the captured stream manifest."
                )
                msg.setStyleSheet("color: #8DB5A2; font-size: 11px;")
                msg.setWordWrap(True)
                t_layout.addWidget(msg)

                yt_cmd, ff_cmd = _build_download_commands(result.sources[0])
                btn_row = QHBoxLayout()
                btn_row.setSpacing(8)
                yt_btn = QPushButton("Copy yt-dlp Command")
                yt_btn.setObjectName("smallBtn")
                yt_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                yt_btn.clicked.connect(lambda _=False, c=yt_cmd, b=yt_btn: self._flash_copy(c, b, "Copy yt-dlp Command"))
                ff_btn = QPushButton("Copy ffmpeg Command")
                ff_btn.setObjectName("smallBtn")
                ff_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                ff_btn.clicked.connect(lambda _=False, c=ff_cmd, b=ff_btn: self._flash_copy(c, b, "Copy ffmpeg Command"))
                btn_row.addWidget(yt_btn)
                btn_row.addWidget(ff_btn)
                btn_row.addStretch(1)
                t_layout.addLayout(btn_row)
            elif result.status == ExtractionStatus.FAILED_DRM_PROTECTED:
                details = "\n".join(f"• {s.detail}" for s in result.drm_signals) or "Protected stream detected."
                msg = QLabel(details + "\nDRM circumvention is not supported.")
                msg.setStyleSheet("color: #FDA4AF; font-size: 11px;")
                msg.setWordWrap(True)
                t_layout.addWidget(msg)
            else:
                notes_txt = "\n".join(f"• {n}" for n in result.notes) if result.notes else "No media streams detected."
                msg = QLabel(notes_txt)
                msg.setStyleSheet("color: #8DB5A2; font-size: 11px;")
                msg.setWordWrap(True)
                t_layout.addWidget(msg)

            self.sources_list_layout.addWidget(card)

        self.sources_list_layout.addStretch(1)

    def _flash_copy(self, text: str, button: QPushButton, original_label: str) -> None:
        QApplication.clipboard().setText(text)
        button.setText("Copied!")
        QTimer.singleShot(1200, lambda: button.setText(original_label))

    def _refresh_report_text(self) -> None:
        if self._current_result is None:
            self.report_view.clear()
            return
        if self.json_checkbox.isChecked():
            self.report_view.setPlainText(format_json_report(self._current_result))
        else:
            self.report_view.setPlainText(format_markdown_report(self._current_result))

    def _copy_report(self) -> None:
        text = self.report_view.toPlainText()
        if not text:
            return
        QApplication.clipboard().setText(text)
        self.copy_report_btn.setText("Copied!")
        QTimer.singleShot(1200, lambda: self.copy_report_btn.setText("Copy Report"))

    def _save_report(self) -> None:
        text = self.report_view.toPlainText()
        if not text:
            return
        ext = "json" if self.json_checkbox.isChecked() else "md"
        path_str, _ = QFileDialog.getSaveFileName(
            self,
            "Save Extraction Report",
            f"extraction_report.{ext}",
            "JSON Files (*.json);;Markdown Files (*.md);;All Files (*)",
        )
        if path_str:
            Path(path_str).write_text(text + "\n", encoding="utf-8")

    def reset_view(self) -> None:
        """Clear input and reset preview, media player, and results back to the idle state."""
        self._current_result = None
        self.url_input.clear()
        self._set_status_pill("Ready")
        self.title_label.setText("No page scanned")
        self.summary_label.setText("Enter a public URL and click Extract to inspect video sources.")
        self.meta_label.setText("")
        self.thumbnail_preview.set_placeholder("Video thumbnail preview")
        self.preview_play_btn.setEnabled(False)
        self.media_player.clear()
        self.now_playing_btn.setVisible(False)
        self.copy_report_btn.setEnabled(False)
        self.save_report_btn.setEnabled(False)
        self.report_view.clear()
        self._render_empty_sources("Paste a URL above and click Extract to inspect video sources.")
        self._switch_extractor_tab(0)

    def closeEvent(self, event) -> None:  # noqa: N802
        self.media_player.cleanup()
        self.media_library.cleanup()
        if self._worker is not None and self._worker.isRunning():
            self._worker.wait(5000)
        if self._update_check_worker is not None and self._update_check_worker.isRunning():
            self._update_check_worker.wait(3000)
        if self._update_download_worker is not None and self._update_download_worker.isRunning():
            self._update_download_worker.request_cancel()
            self._update_download_worker.wait(5000)
        super().closeEvent(event)


def launch_gui(initial_url: str | None = None) -> int:
    """Create the QApplication, show MainWindow, and run the Qt event loop."""
    app = QApplication.instance() or QApplication(sys.argv)
    window = MainWindow(initial_url=initial_url)
    window.show()
    return app.exec()


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for `video-src-extractor-gui`."""
    parser = argparse.ArgumentParser(
        prog="video-src-extractor-gui",
        description="Launch the PyQt6 desktop GUI for video-src-extractor.",
    )
    parser.add_argument(
        "url",
        nargs="?",
        help="Optional webpage URL to pre-fill in the URL field.",
    )
    args = parser.parse_args(argv)
    return launch_gui(initial_url=args.url)


if __name__ == "__main__":
    sys.exit(main())

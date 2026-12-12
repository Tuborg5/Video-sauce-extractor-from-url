"""Modern PyQt6 desktop GUI for video-src-extractor."""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

if getattr(sys, "frozen", False):
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "0")

from PyQt6.QtCore import QPointF, QRect, QSize, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor,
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
    QCheckBox,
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
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .extractor import ExtractionConfig, extract_media
from .formatter import _build_download_commands, format_json_report, format_markdown_report
from .models import ExtractionResult, ExtractionStatus, MediaSource

THUMBNAIL_WIDTH = 300
THUMBNAIL_HEIGHT = 169

DARK_STYLESHEET = """
QMainWindow, QWidget#centralRoot {
    background-color: #0B1120;
    color: #F1F5F9;
    font-family: "Inter", "Segoe UI", "Noto Sans", sans-serif;
}
QFrame#card {
    background-color: #111827;
    border: 1px solid #1F2D45;
    border-radius: 14px;
}
QFrame#sourceCard {
    background-color: #0F172A;
    border: 1px solid #1E293B;
    border-radius: 10px;
}
QFrame#troubleshootCard {
    background-color: #131C31;
    border: 1px solid #26354F;
    border-radius: 10px;
}
QLabel#appTitle {
    color: #F8FAFC;
    font-size: 20px;
    font-weight: 700;
}
QLabel#appSubtitle {
    color: #94A3B8;
    font-size: 12px;
}
QLabel#eyebrow {
    color: #64748B;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.8px;
}
QLabel#previewTitle {
    color: #F8FAFC;
    font-size: 14px;
    font-weight: 600;
}
QLabel#previewSummary {
    color: #94A3B8;
    font-size: 12px;
}
QLabel#previewMeta {
    color: #64748B;
    font-size: 11px;
}
QLabel#emptyState {
    color: #64748B;
    font-size: 13px;
}
QLineEdit#urlInput {
    background-color: #0F172A;
    color: #F8FAFC;
    border: 1px solid #26354F;
    border-radius: 10px;
    padding: 10px 14px;
    font-size: 13px;
    selection-background-color: #4F46E5;
}
QLineEdit#urlInput:focus {
    border: 1px solid #6366F1;
}
QLineEdit#sourceUrlLine {
    background-color: #0B1221;
    color: #CBD5E1;
    border: 1px solid #1E293B;
    border-radius: 7px;
    padding: 6px 10px;
    font-family: "JetBrains Mono", "DejaVu Sans Mono", monospace;
    font-size: 11px;
}
QPushButton#primaryBtn {
    background-color: #6366F1;
    color: #FFFFFF;
    border: none;
    border-radius: 10px;
    padding: 10px 20px;
    font-size: 13px;
    font-weight: 600;
}
QPushButton#primaryBtn:hover {
    background-color: #4F46E5;
}
QPushButton#primaryBtn:pressed {
    background-color: #4338CA;
}
QPushButton#primaryBtn:disabled {
    background-color: #334155;
    color: #94A3B8;
}
QPushButton#secondaryBtn {
    background-color: #1E293B;
    color: #CBD5E1;
    border: 1px solid #2B3B54;
    border-radius: 10px;
    padding: 10px 16px;
    font-size: 13px;
    font-weight: 500;
}
QPushButton#secondaryBtn:hover {
    background-color: #273549;
    color: #F8FAFC;
}
QPushButton#smallBtn {
    background-color: #1E293B;
    color: #E2E8F0;
    border: 1px solid #2B3B54;
    border-radius: 7px;
    padding: 5px 11px;
    font-size: 11px;
    font-weight: 600;
}
QPushButton#smallBtn:hover {
    background-color: #2A3A52;
    border-color: #475569;
}
QPushButton#smallBtn:disabled {
    color: #64748B;
    border-color: #1E293B;
}
QPushButton#tabBtn {
    background-color: transparent;
    color: #94A3B8;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 6px 14px;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#tabBtn:hover {
    color: #E2E8F0;
    background-color: #1A2438;
}
QPushButton#tabBtn:checked {
    background-color: #1E293B;
    color: #F8FAFC;
    border: 1px solid #334155;
}
QProgressBar#scanProgress {
    background-color: #1E293B;
    border: none;
    border-radius: 2px;
}
QProgressBar#scanProgress::chunk {
    background-color: #6366F1;
    border-radius: 2px;
}
QScrollArea#sourcesScroll {
    background-color: transparent;
    border: none;
}
QWidget#sourcesContainer {
    background-color: transparent;
}
QPlainTextEdit#reportView {
    background-color: #0B1221;
    color: #E2E8F0;
    border: 1px solid #1E293B;
    border-radius: 10px;
    padding: 12px;
    font-family: "JetBrains Mono", "DejaVu Sans Mono", monospace;
    font-size: 12px;
    selection-background-color: #4F46E5;
}
QScrollBar:vertical {
    background: #0B1120;
    width: 8px;
    border-radius: 4px;
}
QScrollBar::handle:vertical {
    background: #2B3B54;
    border-radius: 4px;
    min-height: 24px;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
"""

_STATUS_PILL_STYLES: dict[str, tuple[str, str, str]] = {
    "Ready": ("#1E293B", "#94A3B8", "#334155"),
    "Scanning": ("#1E1B4B", "#A5B4FC", "#4338CA"),
    ExtractionStatus.SUCCESS.value: ("#064E3B", "#6EE7B7", "#059669"),
    ExtractionStatus.PARTIAL_STREAM_ONLY.value: ("#451A03", "#FCD34D", "#D97706"),
    ExtractionStatus.FAILED_DRM_PROTECTED.value: ("#4C0519", "#FDA4AF", "#E11D48"),
    ExtractionStatus.NO_VIDEO_FOUND.value: ("#1E293B", "#CBD5E1", "#475569"),
}


class ModernCheckBox(QCheckBox):
    """Styled vector checkbox with crisp rounded box, checkmark, and clean hover state."""

    _BOX_SIZE = 18
    _SPACING = 8

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        font = self.font()
        font.setPointSize(10)
        self.setFont(font)

    def sizeHint(self) -> QSize:
        fm = self.fontMetrics()
        text_w = fm.horizontalAdvance(self.text())
        width = self._BOX_SIZE + self._SPACING + text_w + 8
        height = max(24, fm.height() + 6)
        return QSize(width, height)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def hitButton(self, pos) -> bool:  # noqa: N802
        return self.rect().contains(pos)

    def paintEvent(self, event) -> None:  # noqa: N802, ARG002
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        h = self.height()
        box_y = (h - self._BOX_SIZE) // 2
        box_rect = QRect(0, box_y, self._BOX_SIZE, self._BOX_SIZE)
        hovered = self.underMouse()
        checked = self.isChecked()

        if checked:
            fill = QColor("#4F46E5") if hovered else QColor("#6366F1")
            painter.setBrush(fill)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(box_rect, 5, 5)

            pen = QPen(QColor("#FFFFFF"), 2.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            check = QPainterPath()
            check.moveTo(4.5, box_y + 9.3)
            check.lineTo(7.8, box_y + 12.6)
            check.lineTo(13.8, box_y + 5.8)
            painter.drawPath(check)
        else:
            border_color = QColor("#6366F1") if hovered else QColor("#334155")
            painter.setBrush(QColor("#0F172A"))
            painter.setPen(QPen(border_color, 1.5))
            painter.drawRoundedRect(box_rect.adjusted(1, 1, -1, -1), 5, 5)

        text_color = QColor("#F8FAFC") if hovered or checked else QColor("#CBD5E1")
        painter.setPen(text_color)
        text_rect = QRect(self._BOX_SIZE + self._SPACING, 0, self.width() - (self._BOX_SIZE + self._SPACING), h)
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())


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
        grad.setColorAt(0.0, QColor("#0F172A"))
        grad.setColorAt(1.0, QColor("#090E1A"))
        painter.fillRect(0, 0, THUMBNAIL_WIDTH, THUMBNAIL_HEIGHT, grad)

        # Subtle center play circle
        cx, cy = THUMBNAIL_WIDTH // 2, THUMBNAIL_HEIGHT // 2 - 12
        painter.setBrush(QColor("#1E293B"))
        painter.setPen(QPen(QColor("#2B3B54"), 1.2))
        painter.drawEllipse(cx - 20, cy - 20, 40, 40)

        triangle = QPolygonF(
            [
                QPointF(cx - 5, cy - 8),
                QPointF(cx - 5, cy + 8),
                QPointF(cx + 9, cy),
            ]
        )
        painter.setBrush(QColor("#6366F1"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPolygon(triangle)

        painter.setPen(QColor("#64748B"))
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
        painter.setPen(QPen(QColor("#1F2D45"), 1.2))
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
        if not data:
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
            painter.setBrush(QColor(11, 17, 32, 210))
            painter.setPen(QPen(QColor(255, 255, 255, 45), 1.0))
            painter.drawRoundedRect(px, py, pill_w, pill_h, 6, 6)
            painter.setPen(QColor("#F8FAFC"))
            painter.drawText(QRect(px, py, pill_w, pill_h), Qt.AlignmentFlag.AlignCenter, badge_text)

        painter.setClipping(False)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#26354F"), 1.2))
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
    """Compact card displaying one detected MediaSource with one-click Copy URL."""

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
            fmt_chip = _make_chip(source.media_format.value, "#451A03", "#FCD34D", "#B45309")
        else:
            fmt_chip = _make_chip(source.media_format.value, "#064E3B", "#6EE7B7", "#059669")
        top.addWidget(fmt_chip)

        res_chip = _make_chip(
            _short_resolution_label(source.resolution, source.media_format.value),
            "#1E293B",
            "#E2E8F0",
            "#334155",
        )
        res_chip.setToolTip(source.resolution)
        top.addWidget(res_chip)

        hdr_text = _short_headers_label(source.required_headers)
        if source.required_headers == "None":
            hdr_chip = _make_chip(hdr_text, "#0F172A", "#94A3B8", "#1E293B")
        else:
            hdr_chip = _make_chip(hdr_text, "#1E1B4B", "#C7D2FE", "#4338CA")
        hdr_chip.setToolTip(source.required_headers)
        top.addWidget(hdr_chip)

        top.addStretch(1)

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


class MainWindow(QMainWindow):
    """Main desktop window for video-src-extractor."""

    def __init__(self, initial_url: str | None = None) -> None:
        super().__init__()
        self.setWindowTitle("Video Source Extractor")
        self.resize(940, 660)
        self.setMinimumSize(780, 560)
        self.setStyleSheet(DARK_STYLESHEET)

        self._worker: ExtractionWorker | None = None
        self._current_result: ExtractionResult | None = None

        root = QWidget()
        root.setObjectName("centralRoot")
        self.setCentralWidget(root)

        outer = QVBoxLayout(root)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(14)

        # Header
        header = QHBoxLayout()
        header.setSpacing(12)
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title_lbl = QLabel("Video Source Extractor")
        title_lbl.setObjectName("appTitle")
        subtitle_lbl = QLabel("Inspect webpages, capture video streams & preview thumbnails")
        subtitle_lbl.setObjectName("appSubtitle")
        title_box.addWidget(title_lbl)
        title_box.addWidget(subtitle_lbl)
        header.addLayout(title_box)
        header.addStretch(1)

        self.status_pill = QLabel("Ready")
        self._set_status_pill("Ready")
        header.addWidget(self.status_pill, alignment=Qt.AlignmentFlag.AlignVCenter)
        outer.addLayout(header)

        # Input & Controls Card
        controls_card = QFrame()
        controls_card.setObjectName("card")
        controls_layout = QVBoxLayout(controls_card)
        controls_layout.setContentsMargins(16, 14, 16, 14)
        controls_layout.setSpacing(12)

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

        checks_row = QHBoxLayout()
        checks_row.setSpacing(18)

        self.verify_checkbox = ModernCheckBox("Verify URLs & Headers")
        self.verify_checkbox.setChecked(True)
        self.headful_checkbox = ModernCheckBox("Show Browser Window")
        self.headful_checkbox.setChecked(False)
        self.extended_wait_checkbox = ModernCheckBox("Extended Wait (5s)")
        self.extended_wait_checkbox.setChecked(True)
        self.thumbnail_checkbox = ModernCheckBox("Capture Thumbnail")
        self.thumbnail_checkbox.setChecked(True)
        self.json_checkbox = ModernCheckBox("JSON Output")
        self.json_checkbox.setChecked(False)
        self.json_checkbox.toggled.connect(self._refresh_report_text)

        for cb in (
            self.verify_checkbox,
            self.headful_checkbox,
            self.extended_wait_checkbox,
            self.thumbnail_checkbox,
            self.json_checkbox,
        ):
            checks_row.addWidget(cb)
        checks_row.addStretch(1)
        controls_layout.addLayout(checks_row)

        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("scanProgress")
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(4)
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setVisible(False)
        controls_layout.addWidget(self.progress_bar)

        outer.addWidget(controls_card)

        # Main 2-column content area
        content_row = QHBoxLayout()
        content_row.setSpacing(14)

        # Left column: Preview Card
        preview_card = QFrame()
        preview_card.setObjectName("card")
        preview_card.setFixedWidth(332)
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

        preview_layout.addStretch(1)
        content_row.addWidget(preview_card)

        # Right column: Results Card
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

        self.sources_tab_btn.clicked.connect(lambda: self._switch_tab(0))
        self.report_tab_btn.clicked.connect(lambda: self._switch_tab(1))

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

        self.stack = QStackedWidget()

        # Page 0: Scrollable Source Cards + Troubleshooting
        self.sources_scroll = QScrollArea()
        self.sources_scroll.setObjectName("sourcesScroll")
        self.sources_scroll.setWidgetResizable(True)
        self.sources_container = QWidget()
        self.sources_container.setObjectName("sourcesContainer")
        self.sources_list_layout = QVBoxLayout(self.sources_container)
        self.sources_list_layout.setContentsMargins(0, 4, 4, 4)
        self.sources_list_layout.setSpacing(10)
        self.sources_scroll.setWidget(self.sources_container)
        self.stack.addWidget(self.sources_scroll)

        # Page 1: Monospace Full Report
        self.report_view = QPlainTextEdit()
        self.report_view.setObjectName("reportView")
        self.report_view.setReadOnly(True)
        self.report_view.setPlaceholderText("Extraction report will appear here...")
        self.stack.addWidget(self.report_view)

        results_layout.addWidget(self.stack, stretch=1)
        content_row.addWidget(results_card, stretch=1)
        outer.addLayout(content_row, stretch=1)

        self._render_empty_sources("Paste a URL above and click Extract to inspect video sources.")

    def _set_status_pill(self, label: str) -> None:
        bg, fg, border = _STATUS_PILL_STYLES.get(label, ("#1E293B", "#CBD5E1", "#334155"))
        self.status_pill.setText(label)
        self.status_pill.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1px solid {border}; "
            "border-radius: 12px; padding: 5px 12px; font-size: 11px; font-weight: 700;"
        )

    def _switch_tab(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.sources_tab_btn.setChecked(index == 0)
        self.report_tab_btn.setChecked(index == 1)

    def build_config(self) -> ExtractionConfig:
        """Build an ExtractionConfig from the current checkbox states."""
        return ExtractionConfig(
            timeout_seconds=30.0,
            interaction_wait_seconds=5.0 if self.extended_wait_checkbox.isChecked() else 2.5,
            headless=not self.headful_checkbox.isChecked(),
            verify_urls=self.verify_checkbox.isChecked(),
            capture_thumbnail=self.thumbnail_checkbox.isChecked(),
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

        self._set_busy(True)
        self._set_status_pill("Scanning")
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
        self._refresh_report_text()

    def _populate_sources_view(self, result: ExtractionResult) -> None:
        self._clear_sources_layout()

        for src in result.sources:
            self.sources_list_layout.addWidget(SourceCard(src))

        if result.status != ExtractionStatus.SUCCESS:
            card = QFrame()
            card.setObjectName("troubleshootCard")
            t_layout = QVBoxLayout(card)
            t_layout.setContentsMargins(12, 10, 12, 10)
            t_layout.setSpacing(6)

            hdr = QLabel("Troubleshooting / Next Steps")
            hdr.setStyleSheet("color: #E2E8F0; font-size: 12px; font-weight: 700;")
            t_layout.addWidget(hdr)

            if result.status == ExtractionStatus.PARTIAL_STREAM_ONLY and result.sources:
                msg = QLabel(
                    "Direct .mp4 download was unavailable; use yt-dlp or ffmpeg with the captured stream manifest."
                )
                msg.setStyleSheet("color: #94A3B8; font-size: 11px;")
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
                msg.setStyleSheet("color: #94A3B8; font-size: 11px;")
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
        """Clear input and reset preview and results back to the idle state."""
        self._current_result = None
        self.url_input.clear()
        self._set_status_pill("Ready")
        self.title_label.setText("No page scanned")
        self.summary_label.setText("Enter a public URL and click Extract to inspect video sources.")
        self.meta_label.setText("")
        self.thumbnail_preview.set_placeholder("Video thumbnail preview")
        self.copy_report_btn.setEnabled(False)
        self.save_report_btn.setEnabled(False)
        self.report_view.clear()
        self._render_empty_sources("Paste a URL above and click Extract to inspect video sources.")
        self._switch_tab(0)

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._worker is not None and self._worker.isRunning():
            self._worker.wait(5000)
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

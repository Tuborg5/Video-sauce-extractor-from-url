"""PyQt6 Media Library widget with poster cards, grouping, filters, and background scanning."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QPointF, QRect, Qt, QThread, pyqtSignal
from PyQt6.QtGui import (
    QAction,
    QColor,
    QFont,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)
from PyQt6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMenu,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .library import LibraryItem, MediaLibraryStore, ScanSummary, format_file_size
from .media_player import format_time_ms
from .themes import ThemePalette, get_active_palette
from .ui_widgets import ModernCheckBox

CARD_POSTER_WIDTH = 228
CARD_POSTER_HEIGHT = 128
CARD_TOTAL_WIDTH = 248
CARD_TOTAL_HEIGHT = 234


class LibraryScanWorker(QThread):
    """Background worker scanning local library folders without blocking the GUI thread."""

    progress = pyqtSignal(int, int, str)
    completed = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(
        self,
        db_path: Path,
        thumbnail_cache_dir: Path,
        folder_path: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._db_path = db_path
        self._thumbnail_cache_dir = thumbnail_cache_dir
        self._folder_path = folder_path
        self._cancelled = False

    def request_cancel(self) -> None:
        """Signal cooperative cancellation to the running scan loop."""
        self._cancelled = True

    def run(self) -> None:
        store = MediaLibraryStore(
            db_path=self._db_path,
            thumbnail_cache_dir=self._thumbnail_cache_dir,
        )
        try:
            def _on_progress(cur: int, total: int, name: str) -> None:
                self.progress.emit(cur, total, name)

            def _is_cancelled() -> bool:
                return self._cancelled

            if self._folder_path:
                summary = store.scan_folder(
                    self._folder_path,
                    progress_cb=_on_progress,
                    cancel_check=_is_cancelled,
                )
            else:
                summary = store.scan_all_folders(
                    progress_cb=_on_progress,
                    cancel_check=_is_cancelled,
                )
            self.completed.emit(summary)
        except Exception as exc:
            self.failed.emit(str(exc))
        finally:
            store.close()


class LibraryPosterLabel(QLabel):
    """16:9 rounded poster/thumbnail widget with resolution, duration, watched, and progress overlays."""

    clicked = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._last_poster_args: dict[str, object] | None = None
        self.setFixedSize(CARD_POSTER_WIDTH, CARD_POSTER_HEIGHT)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)

    def set_poster(
        self,
        thumbnail_path: str | None,
        *,
        top_left_badge: str | None = None,
        top_left_accent: bool = False,
        top_right_badge: str | None = None,
        bottom_right_badge: str | None = None,
        progress_ratio: float = 0.0,
        palette: ThemePalette | None = None,
    ) -> None:
        """Render the thumbnail or fallback poster canvas with crisp corner badges."""
        self._last_poster_args = {
            "thumbnail_path": thumbnail_path,
            "top_left_badge": top_left_badge,
            "top_left_accent": top_left_accent,
            "top_right_badge": top_right_badge,
            "bottom_right_badge": bottom_right_badge,
            "progress_ratio": progress_ratio,
        }
        pal = palette or get_active_palette()

        canvas = QPixmap(CARD_POSTER_WIDTH, CARD_POSTER_HEIGHT)
        canvas.fill(Qt.GlobalColor.transparent)

        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        clip = QPainterPath()
        clip.addRoundedRect(0, 0, CARD_POSTER_WIDTH, CARD_POSTER_HEIGHT, 9, 9)
        painter.setClipPath(clip)

        loaded = False
        if thumbnail_path:
            raw = QPixmap(thumbnail_path)
            if not raw.isNull():
                scaled = raw.scaled(
                    CARD_POSTER_WIDTH,
                    CARD_POSTER_HEIGHT,
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
                cx = max(0, (scaled.width() - CARD_POSTER_WIDTH) // 2)
                cy = max(0, (scaled.height() - CARD_POSTER_HEIGHT) // 2)
                painter.drawPixmap(0, 0, scaled.copy(cx, cy, CARD_POSTER_WIDTH, CARD_POSTER_HEIGHT))
                loaded = True

        if not loaded:
            grad = QLinearGradient(0, 0, CARD_POSTER_WIDTH, CARD_POSTER_HEIGHT)
            grad.setColorAt(0.0, QColor(pal.placeholder_grad_start))
            grad.setColorAt(1.0, QColor(pal.placeholder_grad_end))
            painter.fillRect(0, 0, CARD_POSTER_WIDTH, CARD_POSTER_HEIGHT, grad)

            cx, cy = CARD_POSTER_WIDTH // 2, CARD_POSTER_HEIGHT // 2
            painter.setBrush(QColor(pal.bg_elevated))
            painter.setPen(QPen(QColor(pal.border_elevated), 1.2))
            painter.drawEllipse(cx - 18, cy - 18, 36, 36)

            triangle = QPolygonF(
                [
                    QPointF(cx - 4, cy - 7),
                    QPointF(cx - 4, cy + 7),
                    QPointF(cx + 8, cy),
                ]
            )
            painter.setBrush(QColor(pal.accent_bright))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPolygon(triangle)

        # Bottom gradient scrim so duration badges and progress bar remain readable
        scrim_top = CARD_POSTER_HEIGHT - 40
        scrim = QLinearGradient(0, scrim_top, 0, CARD_POSTER_HEIGHT)
        scrim.setColorAt(0.0, QColor(4, 11, 8, 0))
        scrim.setColorAt(1.0, QColor(4, 11, 8, 175))
        painter.fillRect(0, scrim_top, CARD_POSTER_WIDTH, 40, scrim)

        def _draw_badge(text: str, x: int, y: int, *, bg: QColor, fg: QColor, border: QColor) -> int:
            font = QFont(self.font())
            font.setPointSize(8)
            font.setBold(True)
            painter.setFont(font)
            fm = painter.fontMetrics()
            w = min(fm.horizontalAdvance(text) + 12, CARD_POSTER_WIDTH - 16)
            h = 19
            painter.setBrush(bg)
            painter.setPen(QPen(border, 1.0))
            painter.drawRoundedRect(x, y, w, h, 5, 5)
            painter.setPen(fg)
            painter.drawText(QRect(x, y, w, h), Qt.AlignmentFlag.AlignCenter, text)
            return w

        if top_left_badge:
            if top_left_accent:
                bg = QColor(pal.success_bg)
                bg.setAlpha(235)
                fg = QColor(pal.success_fg)
                border = QColor(pal.success_border)
                border.setAlpha(210)
            else:
                bg = QColor(7, 18, 14, 215)
                fg = QColor("#ECFDF5")
                border = QColor(255, 255, 255, 45)
            _draw_badge(top_left_badge, 7, 7, bg=bg, fg=fg, border=border)

        if top_right_badge and top_right_badge != "Unknown":
            font = QFont(self.font())
            font.setPointSize(8)
            font.setBold(True)
            painter.setFont(font)
            tw = painter.fontMetrics().horizontalAdvance(top_right_badge) + 12
            _draw_badge(
                top_right_badge,
                CARD_POSTER_WIDTH - tw - 7,
                7,
                bg=QColor(7, 18, 14, 215),
                fg=QColor("#D1E7DC"),
                border=QColor(255, 255, 255, 45),
            )

        if bottom_right_badge:
            font = QFont(self.font())
            font.setPointSize(8)
            font.setBold(True)
            painter.setFont(font)
            tw = painter.fontMetrics().horizontalAdvance(bottom_right_badge) + 12
            by = CARD_POSTER_HEIGHT - 27 if progress_ratio > 0.0 else CARD_POSTER_HEIGHT - 25
            _draw_badge(
                bottom_right_badge,
                CARD_POSTER_WIDTH - tw - 7,
                by,
                bg=QColor(7, 18, 14, 220),
                fg=QColor("#ECFDF5"),
                border=QColor(255, 255, 255, 40),
            )

        if progress_ratio > 0.0:
            bar_h = 4
            bar_y = CARD_POSTER_HEIGHT - bar_h
            painter.setPen(Qt.PenStyle.NoPen)
            track_color = QColor(pal.bg_video)
            track_color.setAlpha(215)
            painter.setBrush(track_color)
            painter.drawRect(0, bar_y, CARD_POSTER_WIDTH, bar_h)
            fill_w = max(6, int(round(CARD_POSTER_WIDTH * min(1.0, progress_ratio))))
            painter.setBrush(QColor(pal.accent_bright))
            painter.drawRect(0, bar_y, fill_w, bar_h)

        painter.setClipping(False)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(pal.border_elevated), 1.0))
        painter.drawRoundedRect(0, 0, CARD_POSTER_WIDTH - 1, CARD_POSTER_HEIGHT - 1, 9, 9)
        painter.end()

        self.setPixmap(canvas)

    def apply_theme(self, palette: ThemePalette | None = None) -> None:
        """Re-render the poster canvas using the supplied or active ThemePalette."""
        if self._last_poster_args is not None:
            self.set_poster(**self._last_poster_args, palette=palette)


class LibraryItemCard(QFrame):
    """Poster card representing one cataloged video with Play/Resume and Watched controls."""

    play_requested = pyqtSignal(object, int)
    watched_toggled = pyqtSignal(str, bool)

    def __init__(self, item: LibraryItem, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.item = item
        self.setObjectName("libraryCard")
        self.setFixedSize(CARD_TOTAL_WIDTH, CARD_TOTAL_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(0)

        self.poster = LibraryPosterLabel()
        top_left = "Watched" if item.watched else item.episode_code
        duration_badge = format_time_ms(item.duration_ms) if item.duration_ms > 0 else None
        self.poster.set_poster(
            item.thumbnail_path,
            top_left_badge=top_left,
            top_left_accent=item.watched,
            top_right_badge=item.resolution_label,
            bottom_right_badge=duration_badge,
            progress_ratio=item.progress_ratio if item.is_in_progress else 0.0,
        )
        self.poster.clicked.connect(self._emit_default_play)
        layout.addWidget(self.poster)
        layout.addSpacing(8)

        self.title_label = QLabel()
        self.title_label.setObjectName("libraryCardTitle")
        self.title_label.setFixedHeight(20)
        fm = self.title_label.fontMetrics()
        elided_title = fm.elidedText(item.title, Qt.TextElideMode.ElideRight, CARD_POSTER_WIDTH)
        self.title_label.setText(elided_title)
        tooltip_lines = [item.title, item.file_path]
        if item.video_codec or item.audio_codec:
            tooltip_lines.append(
                f"Codecs: {item.video_codec or '?'} / {item.audio_codec or 'none'}"
            )
        self.title_label.setToolTip("\n".join(tooltip_lines))
        layout.addWidget(self.title_label)
        layout.addSpacing(2)

        meta_parts: list[str] = []
        if item.year:
            meta_parts.append(str(item.year))
        if item.container_format:
            meta_parts.append(item.container_format)
        if item.video_codec:
            meta_parts.append(item.video_codec.upper())
        if item.file_size_bytes > 0:
            meta_parts.append(format_file_size(item.file_size_bytes))
        meta_text = " • ".join(meta_parts) if meta_parts else "Local video"
        self.meta_label = QLabel(meta_text)
        self.meta_label.setObjectName("libraryCardMeta")
        self.meta_label.setFixedHeight(16)
        self.meta_label.setText(
            self.meta_label.fontMetrics().elidedText(meta_text, Qt.TextElideMode.ElideRight, CARD_POSTER_WIDTH)
        )
        layout.addWidget(self.meta_label)
        layout.addSpacing(10)

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 0, 0, 0)
        btn_row.setSpacing(6)

        play_label = f"Resume {format_time_ms(item.position_ms)}" if item.is_in_progress else "Play"
        self.play_btn = QPushButton(play_label)
        self.play_btn.setObjectName("smallPrimaryBtn")
        self.play_btn.setFixedHeight(28)
        self.play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play_btn.clicked.connect(self._emit_default_play)
        btn_row.addWidget(self.play_btn, stretch=1)

        self.watched_btn = QPushButton("✓ Watched" if item.watched else "Mark Seen")
        self.watched_btn.setObjectName("watchedActiveBtn" if item.watched else "smallBtn")
        self.watched_btn.setFixedHeight(28)
        self.watched_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.watched_btn.setToolTip(
            "Mark as unwatched" if item.watched else "Mark as watched"
        )
        self.watched_btn.clicked.connect(
            lambda: self.watched_toggled.emit(self.item.file_path, not self.item.watched)
        )
        btn_row.addWidget(self.watched_btn)

        layout.addLayout(btn_row)

    def _emit_default_play(self) -> None:
        start_ms = self.item.position_ms if self.item.is_in_progress else 0
        self.play_requested.emit(self.item, start_ms)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        menu = QMenu(self)
        if self.item.is_in_progress:
            resume_act = QAction(f"Resume from {format_time_ms(self.item.position_ms)}", self)
            resume_act.triggered.connect(lambda: self.play_requested.emit(self.item, self.item.position_ms))
            menu.addAction(resume_act)

        restart_act = QAction("Play from Beginning", self)
        restart_act.triggered.connect(lambda: self.play_requested.emit(self.item, 0))
        menu.addAction(restart_act)

        toggle_label = "Mark as Unwatched" if self.item.watched else "Mark as Watched"
        toggle_act = QAction(toggle_label, self)
        toggle_act.triggered.connect(
            lambda: self.watched_toggled.emit(self.item.file_path, not self.item.watched)
        )
        menu.addAction(toggle_act)
        menu.exec(event.globalPos())


class LibraryGroupCard(QFrame):
    """Poster card representing a TV Show or subfolder collection."""

    opened = pyqtSignal(str)

    def __init__(
        self,
        group_name: str,
        items: list[LibraryItem],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.group_name = group_name
        self.items = items
        self.setObjectName("libraryGroupCard")
        self.setFixedSize(CARD_TOTAL_WIDTH, CARD_TOTAL_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(0)

        cover_thumb = next((it.thumbnail_path for it in items if it.thumbnail_path), None)
        unwatched_count = sum(1 for it in items if not it.watched)
        all_watched = unwatched_count == 0
        is_episodes = any(it.media_type == "episode" for it in items)
        noun = "episode" if is_episodes else "video"
        count_badge = f"{len(items)} {noun}{'s' if len(items) != 1 else ''}"

        self.poster = LibraryPosterLabel()
        self.poster.set_poster(
            cover_thumb,
            top_left_badge="Watched" if all_watched else count_badge,
            top_left_accent=all_watched,
            top_right_badge=items[0].resolution_label if items else None,
            bottom_right_badge="Series" if is_episodes else "Folder",
        )
        self.poster.clicked.connect(lambda: self.opened.emit(self.group_name))
        layout.addWidget(self.poster)
        layout.addSpacing(8)

        self.title_label = QLabel()
        self.title_label.setObjectName("libraryCardTitle")
        self.title_label.setFixedHeight(20)
        elided = self.title_label.fontMetrics().elidedText(
            group_name, Qt.TextElideMode.ElideRight, CARD_POSTER_WIDTH
        )
        self.title_label.setText(elided)
        self.title_label.setToolTip(group_name)
        layout.addWidget(self.title_label)
        layout.addSpacing(2)

        sub_parts = [count_badge]
        if unwatched_count > 0:
            sub_parts.append(f"{unwatched_count} unwatched")
        else:
            sub_parts.append("All watched")
        self.meta_label = QLabel(" • ".join(sub_parts))
        self.meta_label.setObjectName("libraryCardMeta")
        self.meta_label.setFixedHeight(16)
        layout.addWidget(self.meta_label)
        layout.addSpacing(10)

        self.open_btn = QPushButton("Open Collection")
        self.open_btn.setObjectName("smallBtn")
        self.open_btn.setFixedHeight(28)
        self.open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_btn.clicked.connect(lambda: self.opened.emit(self.group_name))
        layout.addWidget(self.open_btn)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.opened.emit(self.group_name)
            event.accept()
            return
        super().mousePressEvent(event)


class MediaLibraryWidget(QWidget):
    """Offline local media library browser with scanning, search, filters, grouping, and resume."""

    play_requested = pyqtSignal(object, int)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        db_path: Path | None = None,
        thumbnail_cache_dir: Path | None = None,
    ) -> None:
        super().__init__(parent)
        self.store = MediaLibraryStore(db_path=db_path, thumbnail_cache_dir=thumbnail_cache_dir)
        self._scan_worker: LibraryScanWorker | None = None
        self._active_group: str | None = None
        self._last_cols = 0

        self._build_ui()
        self._refresh_folder_combo()
        self.refresh_view()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 2, 0, 0)
        root.setSpacing(10)

        # Recessed 2-row library toolbar & filter bar
        toolbar = QFrame()
        toolbar.setObjectName("libraryToolbar")
        tb_layout = QVBoxLayout(toolbar)
        tb_layout.setContentsMargins(12, 10, 12, 10)
        tb_layout.setSpacing(8)

        # Folder management row
        folder_row = QHBoxLayout()
        folder_row.setSpacing(8)

        self.add_folder_btn = QPushButton("Add Folder...")
        self.add_folder_btn.setObjectName("smallPrimaryBtn")
        self.add_folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_folder_btn.clicked.connect(self._prompt_add_folder)
        folder_row.addWidget(self.add_folder_btn)

        self.rescan_btn = QPushButton("Rescan")
        self.rescan_btn.setObjectName("smallBtn")
        self.rescan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.rescan_btn.clicked.connect(lambda: self.start_scan(self._selected_folder_filter()))
        folder_row.addWidget(self.rescan_btn)

        self.folder_combo = QComboBox()
        self.folder_combo.setObjectName("libraryCombo")
        self.folder_combo.setMinimumWidth(140)
        self.folder_combo.currentIndexChanged.connect(self._on_folder_combo_changed)
        folder_row.addWidget(self.folder_combo, stretch=1)

        self.remove_folder_btn = QPushButton("Remove")
        self.remove_folder_btn.setObjectName("smallBtn")
        self.remove_folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.remove_folder_btn.setEnabled(False)
        self.remove_folder_btn.clicked.connect(self.remove_selected_folder)
        folder_row.addWidget(self.remove_folder_btn)

        self.status_label = QLabel("0 items")
        self.status_label.setObjectName("libraryCountPill")
        folder_row.addWidget(self.status_label)
        tb_layout.addLayout(folder_row)

        # Search, filter, sort, and grouping row
        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)

        self.search_input = QLineEdit()
        self.search_input.setObjectName("librarySearch")
        self.search_input.setPlaceholderText("Search movies, shows, codecs...")
        self.search_input.setMinimumWidth(140)
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self.refresh_view)
        filter_row.addWidget(self.search_input, stretch=1)

        self.watched_combo = QComboBox()
        self.watched_combo.setObjectName("libraryCombo")
        self.watched_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.watched_combo.setMinimumWidth(104)
        self.watched_combo.addItem("All Status", "all")
        self.watched_combo.addItem("Unwatched", "unwatched")
        self.watched_combo.addItem("In Progress", "in_progress")
        self.watched_combo.addItem("Watched", "watched")
        self.watched_combo.currentIndexChanged.connect(self.refresh_view)
        filter_row.addWidget(self.watched_combo)

        self.resolution_combo = QComboBox()
        self.resolution_combo.setObjectName("libraryCombo")
        self.resolution_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.resolution_combo.setMinimumWidth(108)
        for label, val in (
            ("All Quality", "all"),
            ("4K", "4K"),
            ("1080p", "1080p"),
            ("720p", "720p"),
            ("SD (<720p)", "SD"),
        ):
            self.resolution_combo.addItem(label, val)
        self.resolution_combo.currentIndexChanged.connect(self.refresh_view)
        filter_row.addWidget(self.resolution_combo)

        self.sort_combo = QComboBox()
        self.sort_combo.setObjectName("libraryCombo")
        self.sort_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.sort_combo.setMinimumWidth(120)
        for label, val in (
            ("Title (A-Z)", "title"),
            ("Date Added", "date_added"),
            ("Recently Watched", "recently_watched"),
            ("Duration", "duration"),
            ("Resolution", "resolution"),
            ("File Size", "file_size"),
        ):
            self.sort_combo.addItem(label, val)
        self.sort_combo.currentIndexChanged.connect(self.refresh_view)
        filter_row.addWidget(self.sort_combo)

        self.group_checkbox = ModernCheckBox("Group")
        self.group_checkbox.setChecked(True)
        self.group_checkbox.setToolTip("Group TV shows and subfolders")
        self.group_checkbox.toggled.connect(self._on_group_toggled)
        filter_row.addWidget(self.group_checkbox)
        tb_layout.addLayout(filter_row)
        root.addWidget(toolbar)

        self.scan_progress = QProgressBar()
        self.scan_progress.setObjectName("scanProgress")
        self.scan_progress.setTextVisible(False)
        self.scan_progress.setFixedHeight(4)
        self.scan_progress.setVisible(False)
        root.addWidget(self.scan_progress)

        # Group drill-down bar
        self.group_bar = QFrame()
        self.group_bar.setObjectName("sourceCard")
        gb_layout = QHBoxLayout(self.group_bar)
        gb_layout.setContentsMargins(10, 6, 10, 6)
        gb_layout.setSpacing(10)

        self.back_btn = QPushButton("← Back to Library")
        self.back_btn.setObjectName("smallBtn")
        self.back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_btn.clicked.connect(self._exit_group)
        gb_layout.addWidget(self.back_btn)

        self.group_title_label = QLabel("")
        self.group_title_label.setObjectName("libraryCardTitle")
        gb_layout.addWidget(self.group_title_label, stretch=1)

        self.group_bar.setVisible(False)
        root.addWidget(self.group_bar)

        # Scrollable responsive card grid
        self.library_scroll = QScrollArea()
        self.library_scroll.setObjectName("libraryScroll")
        self.library_scroll.setWidgetResizable(True)
        self.library_container = QWidget()
        self.library_container.setObjectName("libraryContainer")
        self.library_container.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.MinimumExpanding,
        )
        self.library_layout = QVBoxLayout(self.library_container)
        self.library_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.library_layout.setContentsMargins(0, 4, 8, 8)
        self.library_layout.setSpacing(16)
        self.library_scroll.setWidget(self.library_container)
        root.addWidget(self.library_scroll, stretch=1)

    def _selected_folder_filter(self) -> str | None:
        data = self.folder_combo.currentData()
        return str(data) if data and data != "all" else None

    def _refresh_folder_combo(self) -> None:
        prev = self.folder_combo.currentData()
        folders = self.store.list_folders()
        self.folder_combo.blockSignals(True)
        self.folder_combo.clear()
        self.folder_combo.addItem(
            f"All Folders ({len(folders)})" if folders else "All Folders",
            "all",
        )
        for folder in folders:
            self.folder_combo.addItem(folder, folder)

        if prev and prev in folders:
            idx = self.folder_combo.findData(prev)
            if idx >= 0:
                self.folder_combo.setCurrentIndex(idx)
        else:
            self.folder_combo.setCurrentIndex(0)
        self.folder_combo.blockSignals(False)

        self.rescan_btn.setEnabled(bool(folders))
        self.remove_folder_btn.setEnabled(self._selected_folder_filter() is not None)

    def _on_folder_combo_changed(self) -> None:
        self.remove_folder_btn.setEnabled(self._selected_folder_filter() is not None)
        self._active_group = None
        self.refresh_view()

    def _on_group_toggled(self) -> None:
        if not self.group_checkbox.isChecked():
            self._active_group = None
        self.refresh_view()

    def _prompt_add_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Select Movie or Media Folder")
        if chosen:
            self.add_folder(chosen, auto_scan=True)

    def add_folder(self, folder_path: str | Path, *, auto_scan: bool = True) -> None:
        """Register a local folder in the catalog and optionally trigger a background scan."""
        norm = self.store.add_folder(folder_path)
        self._refresh_folder_combo()
        idx = self.folder_combo.findData(norm)
        if idx >= 0:
            self.folder_combo.setCurrentIndex(idx)
        if auto_scan:
            self.start_scan(norm)
        else:
            self.refresh_view()

    def remove_selected_folder(self) -> None:
        """Unregister the currently selected folder and remove its cataloged items."""
        selected = self._selected_folder_filter()
        if not selected:
            return
        self.store.remove_folder(selected)
        self._active_group = None
        self._refresh_folder_combo()
        self.refresh_view()

    def start_scan(self, folder_path: str | None = None) -> None:
        """Scan the selected folder (or all folders) on a background QThread."""
        if self._scan_worker is not None and self._scan_worker.isRunning():
            return
        folders = self.store.list_folders()
        if not folders:
            self.status_label.setText("Add a folder first")
            return

        self.add_folder_btn.setEnabled(False)
        self.rescan_btn.setEnabled(False)
        self.remove_folder_btn.setEnabled(False)
        self.scan_progress.setRange(0, 0)
        self.scan_progress.setVisible(True)
        self.status_label.setText("Scanning folder...")

        self._scan_worker = LibraryScanWorker(
            self.store.db_path,
            self.store.thumbnail_cache_dir,
            folder_path=folder_path,
            parent=self,
        )
        self._scan_worker.progress.connect(self._on_scan_progress)
        self._scan_worker.completed.connect(self._on_scan_completed)
        self._scan_worker.failed.connect(self._on_scan_failed)
        self._scan_worker.start()

    def _on_scan_progress(self, current: int, total: int, filename: str) -> None:
        if total > 0:
            self.scan_progress.setRange(0, total)
            self.scan_progress.setValue(current)
            self.status_label.setText(f"Scanning {current}/{total}: {filename}")

    def _on_scan_completed(self, summary: ScanSummary) -> None:
        self._set_scan_idle()
        self.refresh_view()
        self.status_label.setText(
            f"Scanned {summary.scanned} • +{summary.added} new • {summary.skipped} cached"
        )

    def _on_scan_failed(self, err_msg: str) -> None:
        self._set_scan_idle()
        self.status_label.setText(f"Scan error: {err_msg}")

    def _set_scan_idle(self) -> None:
        self.scan_progress.setVisible(False)
        self.add_folder_btn.setEnabled(True)
        self.rescan_btn.setEnabled(bool(self.store.list_folders()))
        self.remove_folder_btn.setEnabled(self._selected_folder_filter() is not None)

    def _open_group(self, group_name: str) -> None:
        self._active_group = group_name
        self.refresh_view()

    def _exit_group(self) -> None:
        self._active_group = None
        self.refresh_view()

    def _on_watched_toggled(self, file_path: str, watched: bool) -> None:
        self.store.set_watched(file_path, watched)
        self.refresh_view()

    def record_playback_progress(self, file_path: str, position_ms: int, duration_ms: int) -> None:
        """Persist playback progress for a cataloged local video and refresh the library view."""
        updated = self.store.update_playback_progress(
            file_path,
            position_ms,
            duration_ms=duration_ms if duration_ms > 0 else None,
        )
        if updated is not None:
            self.refresh_view()

    def _grid_column_count(self) -> int:
        vp_w = self.library_scroll.viewport().width()
        if vp_w <= 0:
            vp_w = max(self.width(), 600)
        return max(1, (vp_w - 8) // (CARD_TOTAL_WIDTH + 12))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        cols = self._grid_column_count()
        if cols != self._last_cols:
            self.refresh_view()

    def _clear_grid(self) -> None:
        while self.library_layout.count():
            item = self.library_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def _add_section(self, title: str, cards: list[QWidget], cols: int) -> None:
        hdr = QLabel(title)
        hdr.setObjectName("librarySectionTitle")
        self.library_layout.addWidget(hdr)

        grid_host = QWidget()
        grid_host.setObjectName("libraryContainer")
        grid_host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        grid.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

        for idx, card in enumerate(cards):
            row, col = divmod(idx, cols)
            grid.addWidget(card, row, col)
        grid.setColumnStretch(cols, 1)
        self.library_layout.addWidget(grid_host)

    def _make_item_card(self, item: LibraryItem) -> LibraryItemCard:
        card = LibraryItemCard(item)
        card.play_requested.connect(self.play_requested.emit)
        card.watched_toggled.connect(self._on_watched_toggled)
        return card

    def refresh_view(self) -> None:
        """Query the catalog using active filters and rebuild the responsive poster grid."""
        self._clear_grid()
        cols = self._grid_column_count()
        self._last_cols = cols

        folder_filter = str(self.folder_combo.currentData() or "all")
        sort_by = str(self.sort_combo.currentData() or "title")
        watched_filter = str(self.watched_combo.currentData() or "all")
        resolution_filter = str(self.resolution_combo.currentData() or "all")
        search = self.search_input.text()

        items = self.store.list_items(
            search=search,
            watched_filter=watched_filter,
            resolution_filter=resolution_filter,
            folder_filter=folder_filter,
            sort_by=sort_by,
        )

        folders = self.store.list_folders()
        if not folders:
            self.group_bar.setVisible(False)
            self.status_label.setText("0 items")
            empty = QLabel(
                "No media folders added yet.\nClick 'Add Folder...' to catalog your local movies and shows."
            )
            empty.setObjectName("emptyState")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setWordWrap(True)
            empty.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            self.library_layout.addWidget(empty)
            return

        if self._active_group is not None:
            group_items = [it for it in items if it.group_name == self._active_group]
            if not group_items:
                self._active_group = None
            else:
                if sort_by == "title":
                    group_items.sort(
                        key=lambda it: (
                            it.season_number if it.season_number is not None else 9999,
                            it.episode_number if it.episode_number is not None else 9999,
                            it.title.lower(),
                        )
                    )
                self.group_bar.setVisible(True)
                self.group_title_label.setText(
                    f"{self._active_group} • {len(group_items)} item{'s' if len(group_items) != 1 else ''}"
                )
                self._add_section(
                    self._active_group.upper(),
                    [self._make_item_card(it) for it in group_items],
                    cols,
                )
                self.library_layout.addStretch(1)
                self.status_label.setText(f"{len(group_items)} in {self._active_group}")
                return

        self.group_bar.setVisible(False)
        if not items:
            self.status_label.setText("0 matching items")
            empty = QLabel("No videos match the current search or filters.")
            empty.setObjectName("emptyState")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setWordWrap(True)
            empty.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            self.library_layout.addWidget(empty)
            return

        self.status_label.setText(f"{len(items)} video{'s' if len(items) != 1 else ''}")

        continue_items = [it for it in items if it.is_in_progress]
        if continue_items:
            continue_items.sort(key=lambda it: it.last_played_at or 0.0, reverse=True)
            self._add_section(
                "CONTINUE WATCHING",
                [self._make_item_card(it) for it in continue_items],
                cols,
            )

        if self.group_checkbox.isChecked():
            grouped: dict[str, list[LibraryItem]] = {}
            standalone: list[LibraryItem] = []

            for it in items:
                gname = it.group_name
                if gname:
                    grouped.setdefault(gname, []).append(it)
                else:
                    standalone.append(it)

            show_or_folder_groups: list[tuple[str, list[LibraryItem]]] = []
            for gname, gitems in grouped.items():
                if len(gitems) >= 2 or any(it.media_type == "episode" for it in gitems):
                    show_or_folder_groups.append((gname, gitems))
                else:
                    standalone.extend(gitems)

            if show_or_folder_groups:
                show_or_folder_groups.sort(key=lambda pair: pair[0].lower())
                group_cards: list[QWidget] = []
                for gname, gitems in show_or_folder_groups:
                    card = LibraryGroupCard(gname, gitems)
                    card.opened.connect(self._open_group)
                    group_cards.append(card)
                self._add_section("TV SHOWS & FOLDERS", group_cards, cols)

            if standalone:
                self._add_section(
                    "MOVIES & VIDEOS",
                    [self._make_item_card(it) for it in standalone],
                    cols,
                )
        else:
            self._add_section(
                "ALL VIDEOS",
                [self._make_item_card(it) for it in items],
                cols,
            )

        self.library_layout.addStretch(1)

    def apply_theme(self, palette: ThemePalette) -> None:
        """Re-render custom-painted library posters and checkboxes for the active theme."""
        for poster in self.findChildren(LibraryPosterLabel):
            poster.apply_theme(palette)
        for checkbox in self.findChildren(ModernCheckBox):
            checkbox.update()

    def cleanup(self) -> None:
        """Cancel any active background scan and close the SQLite catalog store."""
        if self._scan_worker is not None and self._scan_worker.isRunning():
            self._scan_worker.request_cancel()
            self._scan_worker.wait(5000)
        self.store.close()

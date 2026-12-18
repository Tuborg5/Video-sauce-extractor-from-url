"""Shared PyQt6 vector UI components, icons, checkboxes, swatches, and dividers."""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRect, QSize, Qt
from PyQt6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)
from PyQt6.QtWidgets import QCheckBox, QFrame, QPushButton, QSizePolicy, QWidget

from .themes import ThemeDefinition, ThemePalette, get_active_palette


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
        palette = get_active_palette()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        h = self.height()
        box_y = (h - self._BOX_SIZE) // 2
        box_rect = QRect(0, box_y, self._BOX_SIZE, self._BOX_SIZE)
        hovered = self.underMouse()
        checked = self.isChecked()

        if checked:
            fill = QColor(palette.accent_bright) if hovered else QColor(palette.accent_hover)
            painter.setBrush(fill)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(box_rect, 5, 5)

            pen = QPen(
                QColor(palette.text_on_accent),
                2.1,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
            painter.setPen(pen)
            check = QPainterPath()
            check.moveTo(4.5, box_y + 9.3)
            check.lineTo(7.8, box_y + 12.6)
            check.lineTo(13.8, box_y + 5.8)
            painter.drawPath(check)
        else:
            border_color = QColor(palette.accent_bright) if hovered else QColor(palette.border_checkbox)
            painter.setBrush(QColor(palette.bg_input))
            painter.setPen(QPen(border_color, 1.5))
            painter.drawRoundedRect(box_rect.adjusted(1, 1, -1, -1), 5, 5)

        text_color = (
            QColor(palette.text_primary)
            if hovered or checked
            else QColor(palette.text_checkbox)
        )
        painter.setPen(text_color)
        text_rect = QRect(
            self._BOX_SIZE + self._SPACING,
            0,
            self.width() - (self._BOX_SIZE + self._SPACING),
            h,
        )
        painter.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            self.text(),
        )
        painter.end()


class ThemeSwatchButton(QPushButton):
    """Checkable swatch card showing a live 4-color preview of a theme in the active mode."""

    def __init__(
        self,
        theme_def: ThemeDefinition,
        preview_mode: str = "dark",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.theme_def = theme_def
        self._preview_mode = preview_mode
        self.setText(theme_def.name)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setToolTip(theme_def.description)
        self.setFixedHeight(66)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_preview_mode(self, mode: str) -> None:
        """Switch the swatch preview strip between 'dark' and 'light' mode."""
        self._preview_mode = "light" if mode == "light" else "dark"
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802, ARG002
        active = get_active_palette()
        preview = self.theme_def.for_mode(self._preview_mode)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        checked = self.isChecked()
        hovered = self.underMouse()

        if checked:
            bg_color = QColor(active.bg_active)
            border_color = QColor(active.accent_bright)
            border_width = 2.0
        elif hovered:
            bg_color = QColor(active.bg_surface_hover)
            border_color = QColor(active.border_surface_hover)
            border_width = 1.2
        else:
            bg_color = QColor(active.bg_surface)
            border_color = QColor(active.border_surface)
            border_width = 1.0

        rect = self.rect().adjusted(1, 1, -1, -1)
        painter.setBrush(bg_color)
        painter.setPen(QPen(border_color, border_width))
        painter.drawRoundedRect(rect, 10, 10)

        # Mini 4-color preview strip at top of swatch
        strip_margin_x = 10
        strip_y = 9
        strip_h = 20
        strip_w = max(24, self.width() - (strip_margin_x * 2))
        strip_rect = QRect(strip_margin_x, strip_y, strip_w, strip_h)

        strip_clip = QPainterPath()
        strip_clip.addRoundedRect(
            float(strip_rect.x()),
            float(strip_rect.y()),
            float(strip_rect.width()),
            float(strip_rect.height()),
            6.0,
            6.0,
        )
        painter.save()
        painter.setClipPath(strip_clip)
        colors = (
            preview.bg_window,
            preview.bg_card,
            preview.accent,
            preview.accent_bright,
        )
        seg_w = strip_w / len(colors)
        for idx, hex_color in enumerate(colors):
            x0 = int(round(strip_margin_x + idx * seg_w))
            x1 = int(round(strip_margin_x + (idx + 1) * seg_w))
            painter.fillRect(x0, strip_y, max(1, x1 - x0), strip_h, QColor(hex_color))
        painter.restore()

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(active.border_surface), 1.0))
        painter.drawRoundedRect(strip_rect, 6, 6)

        # Theme name and active dot
        font = QFont(self.font())
        font.setPointSize(9)
        font.setBold(checked)
        painter.setFont(font)
        painter.setPen(QColor(active.text_primary))

        label_y = strip_y + strip_h + 6
        label_h = max(16, self.height() - label_y - 6)
        right_pad = 22 if checked else 10
        label_rect = QRect(strip_margin_x, label_y, max(10, self.width() - strip_margin_x - right_pad), label_h)
        painter.drawText(
            label_rect,
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            self.theme_def.name,
        )

        if checked:
            dot_r = 4.0
            dot_cx = float(self.width() - 14)
            dot_cy = float(label_y + label_h / 2.0)
            painter.setBrush(QColor(active.accent_bright))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(dot_cx, dot_cy), dot_r, dot_r)

        painter.end()


def make_brand_badge_pixmap(
    size: int = 32,
    palette: ThemePalette | None = None,
) -> QPixmap:
    """Render a rounded-square brand badge with a crisp play glyph in the active theme."""
    pal = palette or get_active_palette()
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, QColor(pal.brand_grad_start))
    grad.setColorAt(1.0, QColor(pal.brand_grad_end))

    painter.setBrush(grad)
    painter.setPen(QPen(QColor(pal.brand_border), 1.0))
    painter.drawRoundedRect(1, 1, size - 2, size - 2, 8, 8)

    cx = size * 0.52
    cy = size * 0.50
    r = size * 0.22
    tri = QPolygonF(
        [
            QPointF(cx - r * 0.72, cy - r),
            QPointF(cx - r * 0.72, cy + r),
            QPointF(cx + r * 0.95, cy),
        ]
    )
    painter.setBrush(QColor(pal.text_on_accent))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawPolygon(tri)
    painter.end()
    return pm


def make_nav_icon(kind: str, color: str | None = None) -> QIcon:
    """Paint a crisp 16x16 vector icon for navigation buttons."""
    icon_color = color or get_active_palette().text_secondary
    size = 16
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(QColor(icon_color), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    if kind == "library":
        for rx, ry in ((2, 2), (9, 2), (2, 9), (9, 9)):
            painter.drawRoundedRect(rx, ry, 5, 5, 1.3, 1.3)
    elif kind == "extractor":
        painter.drawEllipse(2, 2, 9, 9)
        painter.drawLine(QPointF(9.8, 9.8), QPointF(14.0, 14.0))
    elif kind == "settings":
        for y, knob_x in ((3.5, 5.5), (8.0, 10.5), (12.5, 6.5)):
            painter.drawLine(QPointF(2.0, y), QPointF(14.0, y))
            painter.setBrush(QColor(icon_color))
            painter.drawEllipse(QPointF(knob_x, y), 1.8, 1.8)
            painter.setBrush(Qt.BrushStyle.NoBrush)
    elif kind == "play":
        tri = QPolygonF(
            [
                QPointF(4.0, 2.5),
                QPointF(4.0, 13.5),
                QPointF(13.0, 8.0),
            ]
        )
        painter.setBrush(QColor(icon_color))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPolygon(tri)

    painter.end()
    return QIcon(pm)


def make_divider() -> QFrame:
    """Create a subtle 1px horizontal divider styled by the active theme stylesheet."""
    line = QFrame()
    line.setObjectName("divider")
    line.setFrameShape(QFrame.Shape.HLine)
    line.setFixedHeight(1)
    return line

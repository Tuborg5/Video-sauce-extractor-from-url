"""Shared PyQt6 vector UI components, icons, checkboxes, and dividers."""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRect, QSize, Qt
from PyQt6.QtGui import (
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)
from PyQt6.QtWidgets import QCheckBox, QFrame, QWidget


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
            fill = QColor("#22C55E") if hovered else QColor("#16A34A")
            painter.setBrush(fill)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(box_rect, 5, 5)

            pen = QPen(
                QColor("#FFFFFF"),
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
            border_color = QColor("#22C55E") if hovered else QColor("#254A3B")
            painter.setBrush(QColor("#081410"))
            painter.setPen(QPen(border_color, 1.5))
            painter.drawRoundedRect(box_rect.adjusted(1, 1, -1, -1), 5, 5)

        text_color = QColor("#ECFDF5") if hovered or checked else QColor("#B7D4C5")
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


def make_brand_badge_pixmap(size: int = 32) -> QPixmap:
    """Render an emerald rounded-square brand badge with a crisp play glyph."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, QColor("#15803D"))
    grad.setColorAt(1.0, QColor("#10B981"))

    painter.setBrush(grad)
    painter.setPen(QPen(QColor("#34D399"), 1.0))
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
    painter.setBrush(QColor("#FFFFFF"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawPolygon(tri)
    painter.end()
    return pm


def make_nav_icon(kind: str, color: str = "#8DB5A2") -> QIcon:
    """Paint a crisp 16x16 vector icon for navigation buttons."""
    size = 16
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(QColor(color), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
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
            painter.setBrush(QColor(color))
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
        painter.setBrush(QColor(color))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPolygon(tri)

    painter.end()
    return QIcon(pm)


def make_divider() -> QFrame:
    """Create a subtle 1px horizontal divider matching the dark emerald palette."""
    line = QFrame()
    line.setFrameShape(QFrame.Shape.HLine)
    line.setFixedHeight(1)
    line.setStyleSheet("background-color: #162E24; border: none;")
    return line

"""The moving picture: a cell that fills or empties, with the current flowing."""

import math
import random

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from ebx_studio.ui.theme import Palette

FRAME_MS = 33
BUBBLES = 26
ARROWS = 5
SLOWEST, FASTEST = 0.12, 0.75  # heights of the cell per second


class BatteryPicture(QWidget):
    def __init__(self, palette: Palette, scale: float = 1.0) -> None:
        super().__init__()
        self._scale = scale
        self.setMinimumSize(round(160 * scale), round(220 * scale))
        self._palette = palette
        self._color = QColor(palette.muted)
        self._target = 0.0
        self._shown = 0.0
        self._flow = 0.0  # -1 to 1: out of the cell or into it, relative to the largest current
        self._moved = 0.0  # how far the flow has come, in heights
        self._wave = 0.0
        chance = random.Random(4)
        self._bubbles = [
            (chance.random(), chance.random(), chance.uniform(2.0, 5.0), chance.uniform(0.6, 1.4))
            for _ in range(BUBBLES)
        ]
        self._clock = QElapsedTimer()
        self._timer = QTimer(self, interval=FRAME_MS)
        self._timer.timeout.connect(self._advance)

    def show_state(self, level: float, flow: float, color: str) -> None:
        self._target = min(1.0, max(0.0, level))
        self._flow = min(1.0, max(-1.0, flow))
        self._color = QColor(color)
        self.update()

    def jump(self) -> None:
        """Another run: start from its level instead of moving there."""
        self._shown = self._target

    def showEvent(self, event: object) -> None:  # noqa: N802
        self._clock.start()
        self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event: object) -> None:  # noqa: N802 - also when minimised
        self._timer.stop()
        super().hideEvent(event)

    def _advance(self) -> None:
        passed_s = min(0.2, self._clock.restart() / 1000)
        near = abs(self._target - self._shown) < 1e-4
        if self._flow == 0 and near:
            return  # still, so nothing to draw
        self._shown += (self._target - self._shown) * min(1.0, passed_s * 2.5)
        if self._flow:
            speed = SLOWEST + (FASTEST - SLOWEST) * abs(self._flow)
            self._moved += math.copysign(speed, self._flow) * passed_s
            self._wave += passed_s * (1.5 + 2.5 * abs(self._flow))
        self.update()

    def paintEvent(self, _: object) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.scale(self._scale, self._scale)
        room_x, room_y = self.width() / self._scale, self.height() / self._scale
        height = min(room_y - 20.0, 560.0)
        width = min(room_x - 100.0, height * 0.5)
        body = QRectF((room_x - width) / 2, (room_y - height) / 2 + 9, width, height)
        cap = QRectF(body.center().x() - width * 0.19, body.top() - 14, width * 0.38, 20)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(self._palette.muted))
        painter.drawRoundedRect(cap, 5, 5)
        painter.setBrush(QColor(self._palette.sunken))
        painter.setPen(QPen(QColor(self._palette.muted), 4))
        painter.drawRoundedRect(body, 20, 20)

        inside = body.adjusted(8, 8, -8, -8)
        shape = QPainterPath()
        shape.addRoundedRect(inside, 13, 13)
        painter.save()
        painter.setClipPath(shape)
        self._paint_liquid(painter, inside)
        painter.restore()
        self._paint_marks(painter, inside)
        if self._flow:
            self._paint_arrows(painter, body.left() - 28, body)
            self._paint_arrows(painter, body.right() + 28, body)
        painter.end()

    def _paint_liquid(self, painter: QPainter, inside: QRectF) -> None:
        top = inside.bottom() - inside.height() * self._shown
        swell = 5.0 if self._flow else 0.0
        painter.setPen(Qt.PenStyle.NoPen)
        for shift, strength in ((1.7, 0.35), (0.0, 1.0)):
            path = QPainterPath(QPointF(inside.left(), inside.bottom()))
            for part in range(41):
                x = inside.left() + inside.width() * part / 40
                y = top + swell * math.sin(part / 40 * math.tau * 1.3 + self._wave + shift)
                path.lineTo(x, y)
            path.lineTo(inside.right(), inside.bottom())
            wash = QLinearGradient(0, top, 0, inside.bottom())
            light, deep = QColor(self._color).lighter(135), QColor(self._color)
            light.setAlphaF(0.85 * strength)
            deep.setAlphaF(0.95 * strength)
            wash.setColorAt(0, light)
            wash.setColorAt(1, deep)
            painter.setBrush(wash)
            painter.drawPath(path)
        if self._flow:
            painter.setBrush(QColor(255, 255, 255, 110))
            deep = inside.bottom() - top
            for x, start, size, pace in self._bubbles:
                y = inside.bottom() - (start + self._moved * pace) % 1.0 * inside.height()
                if y - size > top + swell and deep > 0:
                    painter.drawEllipse(QPointF(inside.left() + x * inside.width(), y), size, size)

    def _paint_marks(self, painter: QPainter, inside: QRectF) -> None:
        painter.setPen(QPen(QColor(self._palette.line), 1.5))
        for quarter in (0.25, 0.5, 0.75):
            y = inside.bottom() - inside.height() * quarter
            painter.drawLine(QPointF(inside.right() - 16, y), QPointF(inside.right() - 3, y))

    def _paint_arrows(self, painter: QPainter, x: float, body: QRectF) -> None:
        """Up while charging and down while discharging."""
        up = -1 if self._flow > 0 else 1
        for number in range(ARROWS):
            place = (number / ARROWS + self._moved) % 1.0
            y = body.bottom() - place * body.height()
            color = QColor(self._color)
            color.setAlphaF(math.sin(place * math.pi) ** 0.7)  # fades in and out at the ends
            pen = QPen(color, 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            tip = QPointF(x, y + 5 * up)
            painter.drawLine(QPointF(x - 9, y - 5 * up), tip)
            painter.drawLine(QPointF(x + 9, y - 5 * up), tip)

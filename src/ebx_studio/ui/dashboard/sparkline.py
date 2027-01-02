"""The voltage of a run as a small line."""

from bisect import bisect_right
from itertools import pairwise

from PySide6.QtCore import QPointF, QSize
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from ebx_studio.storage.history import Curve
from ebx_studio.ui.live_store import Trace

MIN_SPAN_V = 0.02  # so that noise does not look like a change


class Sparkline(QWidget):
    def __init__(self, color: str) -> None:
        super().__init__()
        self._color = color
        self._trace: Trace | Curve | None = None
        self.setFixedHeight(34)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(120, 34)

    def show_trace(self, trace: Trace | Curve) -> None:
        self._trace = trace
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        if self._trace is None or len(self._trace.seconds) < 2:
            return
        stride = max(1, len(self._trace.seconds) // max(1, self.width()))
        seconds = self._trace.seconds[::stride]
        volts = self._trace.voltage_v[::stride]
        middle = (min(volts) + max(volts)) / 2
        span = max(max(volts) - min(volts), MIN_SPAN_V)
        width = (self.width() - 2) / max(seconds[-1] - seconds[0], 1e-9)
        height = self.height() - 4
        points = [
            QPointF(1 + (s - seconds[0]) * width, 2 + height * (0.5 - (v - middle) / span))
            for s, v in zip(seconds, volts, strict=True)
        ]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(self._color), 2))
        # Nothing is drawn over a time in which nothing was measured.
        edges = [0, *(bisect_right(seconds, at) for at in self._trace.breaks), len(points)]
        for first, last in pairwise(edges):
            painter.drawPolyline(QPolygonF(points[first:last]))

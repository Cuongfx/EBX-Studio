"""The whole test in a low strip; the frame in it is what the charts show."""

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Signal
from PySide6.QtGui import QColor

from ebx_studio.ui.curves.quantities import Quantity, color_of, values
from ebx_studio.ui.curves.selection import DrawnLine
from ebx_studio.ui.theme import Palette

HEIGHT = 64


class Strip(pg.PlotWidget):
    moved = Signal(float, float)

    def __init__(self, palette: Palette) -> None:
        super().__init__()
        self._palette = palette
        self._curves: list[pg.PlotDataItem] = []
        self.setBackground(palette.sunken)
        self.setFixedHeight(HEIGHT)
        self.setMenuEnabled(False)
        self.hideButtons()
        self.setMouseEnabled(x=False, y=False)
        self.hideAxis("bottom")
        self.getAxis("left").setWidth(52)  # in line with the charts
        self.getAxis("left").setStyle(showValues=False)
        self.getAxis("left").setPen(None)
        fill = QColor(palette.action)
        fill.setAlphaF(0.18)
        self._frame = pg.LinearRegionItem(brush=fill, hoverBrush=fill, pen=palette.action)
        self._frame.setZValue(10)
        self.addItem(self._frame, ignoreBounds=True)
        self._frame.sigRegionChanged.connect(self._tell)
        self._quiet = False

    def show_lines(self, lines: list[DrawnLine]) -> None:
        while len(self._curves) > len(lines):
            self.removeItem(self._curves.pop())
        while len(self._curves) < len(lines):
            self._curves.append(self.plot(autoDownsample=True))
        for curve, line in zip(self._curves, lines, strict=True):
            color = line.color or color_of(Quantity.VOLTAGE, self._palette)
            curve.setData(line.piece.x, values(line.piece, Quantity.VOLTAGE), pen=color)
        ends = [(line.piece.x.min(), line.piece.x.max()) for line in lines]
        if ends:
            low, high = min(a for a, _ in ends), max(b for _, b in ends)
            self.setXRange(low, max(high, np.nextafter(low, np.inf)), padding=0.01)

    def show_view(self, low: float, high: float) -> None:
        self._quiet = True
        self._frame.setRegion((low, high))
        self._quiet = False

    def _tell(self) -> None:
        if not self._quiet:
            self.moved.emit(*self._frame.getRegion())

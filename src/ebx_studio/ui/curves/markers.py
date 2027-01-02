"""The lines A and B, the same in every chart."""

import pyqtgraph as pg
from PySide6.QtCore import QObject, Qt, Signal

from ebx_studio.ui.theme import Palette

_NAMES = ("A", "B")


class Markers(QObject):
    moved = Signal()

    def __init__(self, palette: Palette) -> None:
        super().__init__()
        self._palette = palette
        self._at = [0.0, 1.0]
        self._shown = False
        self._lines: list[tuple[pg.PlotItem, list[pg.InfiniteLine]]] = []

    @property
    def shown(self) -> bool:
        return self._shown

    @property
    def at(self) -> tuple[float, float]:
        return self._at[0], self._at[1]

    def enter(self, plots: list[pg.PlotItem]) -> None:
        for number, plot in enumerate(plots):
            lines = [self._line(place, number == 0) for place in range(2)]
            for line in lines:
                plot.addItem(line, ignoreBounds=True)
            self._lines.append((plot, lines))

    def leave(self) -> None:
        for plot, lines in self._lines:
            for line in lines:
                plot.removeItem(line)
        self._lines = []

    def place(self, a: float, b: float) -> None:
        self._at = [a, b]
        self._put()
        self.moved.emit()

    def show(self, shown: bool) -> None:
        self._shown = shown
        self._put()

    def _line(self, place: int, named: bool) -> pg.InfiniteLine:
        style = Qt.PenStyle.DashLine
        line = pg.InfiniteLine(
            self._at[place],
            movable=True,
            pen=pg.mkPen(self._palette.ink, width=1.5, style=style),
            hoverPen=pg.mkPen(self._palette.action, width=3),
            label=_NAMES[place] if named else None,
            labelOpts={
                "position": 0.93,
                "color": self._palette.surface,
                "fill": self._palette.ink,
            },
        )
        line.setZValue(20)
        line.setVisible(self._shown)
        line.sigDragged.connect(lambda dragged: self._dragged(place, dragged.value()))
        return line

    def _dragged(self, place: int, value: float) -> None:
        self._at[place] = float(value)
        self._put()
        self.moved.emit()

    def _put(self) -> None:
        for _, lines in self._lines:
            for line, at in zip(lines, self._at, strict=True):
                line.setValue(at)
                line.setVisible(self._shown)

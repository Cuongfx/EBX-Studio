"""Several runs on top of each other, in two charts with one horizontal axis."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from html import escape

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QPointF, Qt
from PySide6.QtWidgets import QLabel, QSizePolicy, QVBoxLayout, QWidget

from ebx_studio.ui.charts import add_plot, with_gaps
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.theme import Palette
from ebx_studio.ui.widgets import button, row

MOST_DOTS = 60  # with more, the points run into each other


@dataclass(frozen=True)
class Line:
    name: str
    color: str
    x: Sequence[float]
    upper: Sequence[float]
    lower: Sequence[float]
    breaks: Sequence[float] = ()


class CountAxis(pg.AxisItem):
    """Whole numbers only."""

    def tickSpacing(self, low: float, high: float, size: float) -> list[tuple[float, float]]:  # noqa: N802
        wanted = (high - low) / max(2, size / 60)
        steps = (n * 10**power for power in range(9) for n in (1, 2, 5))
        return [(next(step for step in steps if step >= wanted), 0)]

    def tickStrings(self, values: list[float], scale: float, spacing: float) -> list[str]:  # noqa: N802
        return [f"{value:.0f}" for value in values]


class OverlayChart(QWidget):
    """``say_x`` and ``say_values`` write what is under the mouse."""

    def __init__(
        self,
        palette: Palette,
        t: Texts,
        titles: tuple[str, str],
        axis: type[pg.AxisItem],
        say_x: Callable[[float], str],
        say_values: Callable[[float, float], str],
        dots: bool = False,
        on_expand: Callable[[], object] | None = None,
    ) -> None:
        super().__init__()
        self._say_x, self._say_values, self._dots = say_x, say_values, dots
        self._lines: list[Line] = []
        self._at: float | None = None  # where the mouse is
        self._where = QLabel(" ")
        self._where.setObjectName("muted")
        self._legend = QLabel()
        self._legend.setTextFormat(Qt.TextFormat.RichText)
        # A long name is cut off instead of widening the window.
        self._legend.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._all = button(t("chart.all"), self.show_all)
        self._all.hide()
        self._area = pg.GraphicsLayoutWidget()
        self._area.setBackground(palette.surface)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        top = row(self._where, None, self._all)
        if on_expand is not None:
            top.addWidget(button(t("chart.expand"), on_expand, tip=t("tip.chart.expand")))
        layout.addLayout(top)
        layout.addWidget(self._legend)
        layout.addWidget(self._area, 1)
        self._plots = [
            add_plot(self._area, number, title, palette, axis("bottom"))
            for number, title in enumerate(titles)
        ]
        self._plots[1].setXLink(self._plots[0])
        self._cursors = [pg.InfiniteLine(pen=pg.mkPen(palette.muted)) for _ in self._plots]
        self._curves: list[list[pg.PlotDataItem]] = [[], []]
        for plot, cursor in zip(self._plots, self._cursors, strict=True):
            cursor.hide()
            plot.addItem(cursor, ignoreBounds=True)
            plot.vb.sigRangeChangedManually.connect(lambda _: self._all.show())
        self._area.scene().sigMouseMoved.connect(self._hover)

    def show_lines(self, lines: list[Line]) -> None:
        self._lines = lines
        for place, plot in enumerate(self._plots):
            for curve in self._curves[place]:
                plot.removeItem(curve)
            self._curves[place] = [self._draw(plot, line, place) for line in lines]
        self._write_legend()

    def show_all(self) -> None:
        for plot in self._plots:
            plot.vb.enableAutoRange()
        self._all.hide()

    def _draw(self, plot: pg.PlotItem, line: Line, place: int) -> pg.PlotDataItem:
        dots = {}
        if self._dots and len(line.x) <= MOST_DOTS:
            dots = {"symbol": "o", "symbolSize": 8, "symbolBrush": line.color, "symbolPen": None}
        values = line.lower if place else line.upper
        curve = plot.plot(
            *with_gaps(
                np.asarray(line.x, dtype=float), np.asarray(values, dtype=float), line.breaks
            ),
            connect="finite",
            pen=pg.mkPen(line.color, width=2),
            **dots,
        )
        curve.setDownsampling(auto=True)
        curve.setClipToView(True)
        return curve

    def _hover(self, position: QPointF) -> None:
        inside = next((p for p in self._plots if p.sceneBoundingRect().contains(position)), None)
        self._at = None
        if inside is not None and any(len(line.x) for line in self._lines):
            self._at = self._nearest(inside.vb.mapSceneToView(position).x())
        for cursor in self._cursors:
            cursor.setVisible(self._at is not None)
            if self._at is not None:
                cursor.setValue(self._at)
        self._write_legend()

    def _nearest(self, x: float) -> float:
        found = [line.x[_index(line.x, x)] for line in self._lines if len(line.x)]
        return min(found, key=lambda value: abs(value - x))

    def _write_legend(self) -> None:
        """The latest values, or those under the mouse. A run that had ended by
        then shows none."""
        self._where.setText(" " if self._at is None else self._say_x(self._at))
        rows = []
        for line in self._lines:
            index = len(line.x) - 1 if self._at is None else -1
            if self._at is not None and len(line.x) and line.x[0] <= self._at <= line.x[-1]:
                index = _index(line.x, self._at)
            values = self._say_values(line.upper[index], line.lower[index]) if index >= 0 else "–"
            rows.append(
                f'<tr><td><span style="color:{line.color}">●</span>&nbsp;</td>'
                f"<td>{escape(values)}&nbsp;&nbsp;</td><td>{escape(line.name)}</td></tr>"
            )
        self._legend.setText(f"<table>{''.join(rows)}</table>" if rows else "")
        self._legend.setToolTip("\n".join(line.name for line in self._lines))


def _index(x: Sequence[float], wanted: float) -> int:
    """Of the point nearest to ``wanted``."""
    right = min(int(np.searchsorted(x, wanted)), len(x) - 1)
    left = max(0, right - 1)
    return left if abs(x[left] - wanted) < abs(x[right] - wanted) else right

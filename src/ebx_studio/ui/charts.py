"""Voltage and current over time, as two charts with one time axis."""

from collections.abc import Callable, Sequence

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QPointF, Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from ebx_studio.ui.describe import clock
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.theme import Palette
from ebx_studio.ui.widgets import button, row


class ClockAxis(pg.AxisItem):
    """Seconds shown as h:mm:ss, with ticks on round times."""

    _DAY = 86400
    _STEPS = (
        *(1, 2, 5, 10, 30, 60, 120, 300, 600, 1800, 3600, 7200, 21600, 43200),
        *(_DAY, 2 * _DAY, 4 * _DAY, 7 * _DAY, 14 * _DAY, 28 * _DAY),
    )

    def tickSpacing(self, low: float, high: float, size: float) -> list[tuple[float, float]]:  # noqa: N802
        wanted = (high - low) / max(2, size / 90)
        return [(next((s for s in self._STEPS if s >= wanted), self._STEPS[-1] * 4), 0)]

    def tickStrings(self, values: list[float], scale: float, spacing: float) -> list[str]:  # noqa: N802
        return [clock(value) if value >= 0 else "" for value in values]


def with_gaps(
    x: np.ndarray, y: np.ndarray, breaks: Sequence[float]
) -> tuple[np.ndarray, np.ndarray]:
    """No line is drawn over a time in which nothing was measured."""
    if not len(breaks):
        return x, y
    places = np.searchsorted(x, breaks, side="right")
    return np.insert(x, places, breaks), np.insert(y, places, np.nan)


def add_plot(
    area: pg.GraphicsLayoutWidget,
    place: int,
    title: str,
    palette: Palette,
    axis: pg.AxisItem,
    view: pg.ViewBox | None = None,
) -> pg.PlotItem:
    plot = area.addPlot(row=place, col=0, axisItems={"bottom": axis}, viewBox=view)
    plot.setTitle(title, color=palette.muted, size="9pt", justify="left")
    plot.showGrid(x=False, y=True, alpha=0.12)
    plot.setMenuEnabled(False)
    plot.hideButtons()
    plot.setMouseEnabled(y=False)
    for name in ("left", "bottom"):
        plot.getAxis(name).setPen(palette.line)
        plot.getAxis(name).setTextPen(palette.muted)
        plot.getAxis(name).enableAutoSIPrefix(False)
    plot.getAxis("left").setWidth(52)
    return plot


class ElectricalChart(QWidget):
    """``on_expand`` adds the button that opens the window for curves."""

    def __init__(
        self, palette: Palette, t: Texts, on_expand: Callable[[], object] | None = None
    ) -> None:
        super().__init__()
        self._t = t
        self._seconds = np.empty(0)
        self._series: list[np.ndarray] = [np.empty(0), np.empty(0)]
        self._readout = QLabel()
        self._readout.setObjectName("muted")
        self._area = pg.GraphicsLayoutWidget()
        self._area.setBackground(palette.surface)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._all = button(t("chart.all"), self.show_all)
        self._all.hide()
        top = row(self._readout, None, self._all)
        if on_expand is not None:
            top.addWidget(button(t("chart.expand"), on_expand, tip=t("tip.chart.expand")))
        layout.addLayout(top)
        layout.addWidget(self._area)
        self._plots = [
            add_plot(self._area, 0, f"{t('voltage')} (V)", palette, ClockAxis("bottom")),
            add_plot(self._area, 1, f"{t('current')} (A)", palette, ClockAxis("bottom")),
        ]
        self._plots[1].setXLink(self._plots[0])
        self._curves = [
            plot.plot(pen=pg.mkPen(color, width=2), autoDownsample=True, clipToView=True)
            for plot, color in zip(self._plots, (palette.voltage, palette.current), strict=True)
        ]
        self._cursors = [pg.InfiniteLine(pen=pg.mkPen(palette.muted)) for _ in self._plots]
        for plot, cursor in zip(self._plots, self._cursors, strict=True):
            cursor.hide()
            plot.addItem(cursor, ignoreBounds=True)
        for plot in self._plots:
            plot.vb.sigRangeChangedManually.connect(lambda _: self._all.show())
        self._area.scene().sigMouseMoved.connect(self._hover)

    def show_data(
        self,
        seconds: Sequence[float],
        voltage_v: Sequence[float],
        current_a: Sequence[float],
        breaks: Sequence[float] = (),
    ) -> None:
        self._seconds = np.array(seconds, dtype=float)  # a copy: the source keeps growing
        self._series = [np.array(voltage_v, dtype=float), np.array(current_a, dtype=float)]
        for curve, values in zip(self._curves, self._series, strict=True):
            curve.setData(*with_gaps(self._seconds, values, breaks), connect="finite")
        if not any(cursor.isVisible() for cursor in self._cursors):
            self._show_reading(len(self._seconds) - 1)

    def show_all(self) -> None:
        """Undo zooming; the chart then follows new readings again."""
        for plot in self._plots:
            plot.vb.enableAutoRange()
        self._all.hide()

    def _hover(self, position: QPointF) -> None:
        inside = next((p for p in self._plots if p.sceneBoundingRect().contains(position)), None)
        for cursor in self._cursors:
            cursor.setVisible(inside is not None and len(self._seconds) > 0)
        if inside is None or not len(self._seconds):
            self._show_reading(len(self._seconds) - 1)
            return
        x = inside.vb.mapSceneToView(position).x()
        right = int(np.clip(np.searchsorted(self._seconds, x), 0, len(self._seconds) - 1))
        left = max(0, right - 1)
        nearer_left = abs(self._seconds[left] - x) < abs(self._seconds[right] - x)
        index = left if nearer_left else right
        for cursor in self._cursors:
            cursor.setValue(self._seconds[index])
        self._show_reading(index)

    def _show_reading(self, index: int) -> None:
        if index < 0:
            self._readout.setText(" ")
            return
        voltage_v, current_a = (series[index] for series in self._series)
        self._readout.setText(
            f"{clock(self._seconds[index])}    {voltage_v:.3f} V    {current_a:+.3f} A"
        )


class ProgramChart(pg.PlotWidget):
    """The expected current of a program."""

    def __init__(self, palette: Palette) -> None:
        super().__init__(axisItems={"bottom": ClockAxis("bottom")})
        self.setBackground(palette.surface)
        self.setMenuEnabled(False)
        self.hideButtons()
        self.setMouseEnabled(y=False)
        self.showGrid(x=False, y=True, alpha=0.12)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        for name in ("left", "bottom"):
            self.getAxis(name).setPen(palette.line)
            self.getAxis(name).setTextPen(palette.muted)
            self.getAxis(name).enableAutoSIPrefix(False)
        self.getAxis("left").setLabel("A", color=palette.muted)
        self._curve = self.plot(pen=pg.mkPen(palette.current, width=2))

    def show_segments(self, durations_s: list[float], currents_a: list[float]) -> None:
        edges = np.concatenate([[0.0], np.cumsum(durations_s)])
        self._curve.setData(np.repeat(edges, 2)[1:-1], np.repeat(currents_a, 2))
        self.autoRange()

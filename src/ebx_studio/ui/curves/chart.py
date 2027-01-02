"""The charts of the window: any of the quantities above each other, one horizontal axis."""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtWidgets import QGraphicsSceneWheelEvent, QVBoxLayout, QWidget

from ebx_studio.ui.charts import ClockAxis, add_plot, with_gaps
from ebx_studio.ui.curves.markers import Markers
from ebx_studio.ui.curves.quantities import UNITS, Quantity, color_of, values
from ebx_studio.ui.curves.selection import DrawnLine
from ebx_studio.ui.curves.step_bands import Band, StepBands
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.theme import Palette
from ebx_studio.ui.view_history import ViewHistory

SETTLED_MS = 350  # a turn of the wheel is one step back, not ten
type Range = tuple[float, float]


@dataclass(frozen=True)
class View:
    """What is looked at; no ``x`` is everything, no ``y`` is as high as the lines are."""

    x: Range | None = None
    y: tuple[tuple[Quantity, Range], ...] = ()


class Follow(Enum):
    """What new readings do to the view."""

    ALL = "all"
    END = "end"  # same width, along with the newest
    NO = "no"


class _ViewBox(pg.ViewBox):
    """The wheel zooms both ways, with Ctrl only the time and with Shift only upwards."""

    double_clicked = Signal()

    def __init__(self) -> None:
        super().__init__(enableMenu=False)

    def wheelEvent(self, event: QGraphicsSceneWheelEvent, axis: int | None = None) -> None:  # noqa: N802
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            axis = 0
        elif event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            axis = 1
        super().wheelEvent(event, axis)

    def showAxRect(self, ax: QRectF, **options: object) -> None:  # noqa: N802, N803
        """Exactly the frame that was drawn, without the usual margin."""
        super().showAxRect(ax, **({"padding": 0} | options))

    def mouseClickEvent(self, event: object) -> None:  # noqa: N802
        if event.double() and event.button() is Qt.MouseButton.LeftButton:
            event.accept()
            self.double_clicked.emit()


class CurveChart(QWidget):
    hovered = Signal(object)  # the place on the horizontal axis, or None
    view_changed = Signal()
    history_changed = Signal()
    markers_moved = Signal()

    def __init__(self, palette: Palette, t: Texts) -> None:
        super().__init__()
        self._palette, self._t = palette, t
        self._lines: list[DrawnLine] = []
        self._bands: list[Band] = []
        self._over_time = True
        self._boxes = True
        self._plots: dict[Quantity, pg.PlotItem] = {}
        self._curves: dict[Quantity, list[pg.PlotDataItem]] = {}
        self._backgrounds: list[StepBands] = []
        self._cursors: list[pg.InfiniteLine] = []
        self.follow = Follow.ALL
        self.history = ViewHistory(View())
        self.markers = Markers(palette)
        self.markers.moved.connect(self.markers_moved)
        self._area = pg.GraphicsLayoutWidget()
        self._area.setBackground(palette.surface)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._area)
        self._settled = QTimer(self, interval=SETTLED_MS, singleShot=True)
        self._settled.timeout.connect(self._remember)
        self._area.scene().sigMouseMoved.connect(self._hover)
        self.show_quantities((Quantity.VOLTAGE, Quantity.CURRENT), over_time=True)

    def show_quantities(self, wanted: Sequence[Quantity], over_time: bool) -> None:
        """Another axis starts from the whole view again."""
        view = self._view() if self._plots and over_time == self._over_time else View()
        if over_time != self._over_time:
            self.reset_history()
        self._over_time = over_time
        self.markers.leave()
        self._area.clear()
        self._plots, self._curves, self._backgrounds, self._cursors = {}, {}, [], []
        for place, quantity in enumerate(wanted):
            box = _ViewBox()
            axis = ClockAxis("bottom") if over_time else pg.AxisItem("bottom")
            title = f"{self._t(quantity.value)} ({UNITS[quantity]})"
            plot = add_plot(self._area, place, title, self._palette, axis, box)
            plot.setMouseEnabled(x=True, y=True)
            plot.showGrid(x=True, y=True, alpha=0.12)
            background = StepBands()
            plot.addItem(background, ignoreBounds=True)
            background.show_bands(self._bands)
            cursor = pg.InfiniteLine(pen=pg.mkPen(self._palette.muted))
            cursor.hide()
            plot.addItem(cursor, ignoreBounds=True)
            if self._plots:
                plot.setXLink(self._first)
            box.sigRangeChangedManually.connect(self._moved_by_hand)
            box.double_clicked.connect(self.show_all)
            self._plots[quantity], self._curves[quantity] = plot, []
            self._backgrounds.append(background)
            self._cursors.append(cursor)
        if not over_time:
            plot.getAxis("bottom").setLabel("Ah", color=self._palette.muted)
        self._first.vb.sigXRangeChanged.connect(lambda *_: self.view_changed.emit())
        self.markers.enter(list(self._plots.values()))
        self.use_boxes(self._boxes)
        self._draw()
        self._show_view(View(view.x, tuple(it for it in view.y if it[0] in self._plots)))

    @property
    def _first(self) -> pg.PlotItem:
        return next(iter(self._plots.values()))

    @property
    def x_range(self) -> Range:
        low, high = self._first.vb.viewRange()[0]
        return float(low), float(high)

    def show_lines(self, lines: list[DrawnLine], bands: list[Band]) -> None:
        self._lines, self._bands = lines, bands
        self._draw()
        for background in self._backgrounds:
            background.show_bands(bands)
        if self.follow is Follow.END and lines:
            low, high = self.x_range
            end = max(float(line.piece.x.max()) for line in lines)
            self._first.vb.setXRange(end - (high - low), end, padding=0)

    def use_boxes(self, boxes: bool) -> None:
        """A drag draws a frame to zoom into, else it moves the curves."""
        self._boxes = boxes
        mode = pg.ViewBox.RectMode if boxes else pg.ViewBox.PanMode
        for plot in self._plots.values():
            plot.vb.setMouseMode(mode)

    def show_all(self) -> None:
        self._remember_now()
        self._show_view(View())
        self._remember()

    def show_x(self, low: float, high: float, settled: bool = True) -> None:
        """This stretch, as high as the lines are in it."""
        margin = 0.02 * (high - low) if settled else 0.0
        self._show_view(View((low - margin, high + margin)))
        self._settled.start(0 if settled else SETTLED_MS)

    def follow_end(self) -> None:
        """Keeps the width, or everything if everything is shown."""
        if self.follow is Follow.NO:
            self.follow = Follow.END
            for plot in self._plots.values():
                plot.vb.setAutoVisible(y=True)
                plot.vb.enableAutoRange(y=True)
            self.show_lines(self._lines, self._bands)
            self.view_changed.emit()

    def back(self) -> None:
        self._remember_now()
        self._show_view(self.history.back())
        self.history_changed.emit()

    def forward(self) -> None:
        self._show_view(self.history.forward())
        self.history_changed.emit()

    def reset_history(self) -> None:
        self._settled.stop()
        self.history = ViewHistory(View())
        self.follow = Follow.ALL
        self.history_changed.emit()

    def place_markers(self) -> None:
        self._first.vb.updateAutoRange()  # else it waits for the next time it is drawn
        low, high = self.x_range
        self.markers.place(low + (high - low) / 3, high - (high - low) / 3)

    def _show_view(self, view: View) -> None:
        self._settled.stop()
        self.follow = Follow.ALL if view.x is None else Follow.NO
        heights = dict(view.y)
        for quantity, plot in self._plots.items():
            box = plot.vb
            box.setAutoVisible(y=view.x is not None)
            box.enableAutoRange(x=view.x is None, y=quantity not in heights)
            if quantity in heights:
                box.setYRange(*heights[quantity], padding=0)
        if view.x is not None:
            self._first.vb.setXRange(*view.x, padding=0)
        self.view_changed.emit()

    def _view(self) -> View:
        if self.follow is Follow.ALL:
            return View()
        heights = tuple(
            (quantity, tuple(map(float, plot.vb.viewRange()[1])))
            for quantity, plot in self._plots.items()
            if not plot.vb.autoRangeEnabled()[1]
        )
        return View(self.x_range, heights)

    def _moved_by_hand(self, _: object) -> None:
        """Zooming one chart upwards leaves the others as high as their lines."""
        if self.follow is not Follow.NO:
            self.follow = Follow.NO
            for plot in self._plots.values():
                plot.vb.enableAutoRange(x=False)
                plot.vb.setAutoVisible(y=True)
        self._settled.start()
        self.view_changed.emit()

    def _remember(self) -> None:
        self.history.add(self._view())
        self.history_changed.emit()

    def _remember_now(self) -> None:
        """Do not wait for more of a movement that is not in the history yet."""
        if self._settled.isActive():
            self._settled.stop()
            self._remember()

    def _draw(self) -> None:
        for quantity, plot in self._plots.items():
            curves = self._curves[quantity]
            while len(curves) > len(self._lines):
                plot.removeItem(curves.pop())
            while len(curves) < len(self._lines):
                curves.append(plot.plot())
            for curve, line in zip(curves, self._lines, strict=True):
                self._draw_one(curve, line, quantity)

    def _draw_one(self, curve: pg.PlotDataItem, line: DrawnLine, quantity: Quantity) -> None:
        piece, x, y = line.piece, line.piece.x, values(line.piece, quantity)
        if self._over_time:
            breaks = piece.curve.samples.breaks
            start = piece.curve.samples.seconds[piece.first]
            inside = [at - start for at in breaks if start <= at < start + x[-1]]
            x, y = with_gaps(x, y, inside)
        # Both need points that only go to the right; a slow charge and discharge go back.
        rising = bool(np.all(np.diff(x) >= 0))
        curve.setDownsampling(auto=rising)
        curve.setClipToView(rising)
        color = line.color or color_of(quantity, self._palette)
        curve.setData(x, y, connect="finite", pen=pg.mkPen(color, width=2))

    def _hover(self, position: QPointF) -> None:
        plots = self._plots.values()
        inside = next((p for p in plots if p.sceneBoundingRect().contains(position)), None)
        x = None if inside is None else float(inside.vb.mapSceneToView(position).x())
        for cursor in self._cursors:
            cursor.setVisible(x is not None and bool(self._lines))
            if x is not None:
                cursor.setValue(x)
        self.hovered.emit(x)

    def leaveEvent(self, event: object) -> None:  # noqa: N802
        for cursor in self._cursors:
            cursor.hide()
        self.hovered.emit(None)
        super().leaveEvent(event)

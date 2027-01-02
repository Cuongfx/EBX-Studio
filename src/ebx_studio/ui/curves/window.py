"""The window: curves of one or more runs, to zoom into, to measure and to compare. It only
reads what is saved and never talks to a tester."""

from PySide6.QtCore import QTimer, Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QMainWindow, QSplitter, QVBoxLayout, QWidget

from ebx_studio.analysis.pieces import Axis, cycles_of
from ebx_studio.storage.history import RunSummary
from ebx_studio.ui.context import Context
from ebx_studio.ui.curves.chart import CurveChart, Follow
from ebx_studio.ui.curves.controls import Controls
from ebx_studio.ui.curves.data import LoadedRun, offered_runs, read_runs
from ebx_studio.ui.curves.readings import Readings
from ebx_studio.ui.curves.save import Points, Saver
from ebx_studio.ui.curves.selection import (
    Compare,
    DrawnLine,
    Selection,
    lines,
    spread_out,
)
from ebx_studio.ui.curves.side_list import SideList
from ebx_studio.ui.curves.step_bands import Band
from ebx_studio.ui.curves.strip import Strip
from ebx_studio.ui.history.run_colors import RunColors
from ebx_studio.ui.step_colors import step_color, tint
from ebx_studio.ui.widgets import label, panel, tell

REFRESH_MS = 2_000


class CurveWindow(QMainWindow):
    closed = Signal()

    def __init__(self, context: Context, run_ids: list[int]) -> None:
        super().__init__()
        self._context, self.run_ids = context, run_ids
        t, palette = context.texts, context.palette
        self._offered: list[RunSummary] = []
        self._runs: dict[int, LoadedRun] = {}
        self._lines: list[DrawnLine] = []
        self._colors = RunColors(palette.series)
        self._selection = Selection()
        self._cycles_touched = False  # until then the choice follows the test
        self._reading = self._closed = False
        self._gone: set[int] = set()  # deleted while this window was open
        self._saver = Saver(context, self)
        self._x: float | None = None
        self.setWindowTitle(f"EBX Studio – {t('curves.title')}")
        self.resize(1400, 860)
        self.setMinimumSize(1000, 600)

        self._controls = controls = Controls(t, self)
        self._note = label(t("curves.reading"), "muted", wrap=True)
        self._chart = chart = CurveChart(palette, t)
        self._strip = Strip(palette)
        self._side = SideList(palette, t)
        self._readings = Readings(t)
        middle = QVBoxLayout()
        middle.addWidget(chart, 1)
        middle.addWidget(self._strip)
        numbers = QVBoxLayout()
        numbers.addWidget(self._readings)
        body = QSplitter()
        body.setHandleWidth(10)
        for widget in (self._side, panel(middle), panel(numbers)):
            body.addWidget(widget)
        body.setStretchFactor(1, 1)
        body.setSizes([270, 850, 250])
        central = QWidget()
        central.setObjectName("page")
        layout = QVBoxLayout(central)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.addWidget(controls)
        layout.addWidget(self._note)
        layout.addWidget(body, 1)
        self.setCentralWidget(central)

        controls.box.toggled.connect(chart.use_boxes)
        controls.markers.toggled.connect(self._use_markers)
        controls.back.clicked.connect(chart.back)
        controls.forward.clicked.connect(chart.forward)
        controls.all.clicked.connect(chart.show_all)
        controls.live.clicked.connect(self._go_live)
        controls.picture.clicked.connect(
            lambda: self._saver.picture(chart.grab(), self._lines, self._file_name())
        )
        controls.points.clicked.connect(self._save_points)
        controls.chosen.connect(self._chosen)
        controls.quantities_changed.connect(self._show_quantities)
        chart.hovered.connect(self._hovered)
        chart.markers_moved.connect(self._show_numbers)
        chart.view_changed.connect(self._view_changed)
        chart.history_changed.connect(self._show_history)
        self._strip.moved.connect(lambda low, high: chart.show_x(low, high, settled=False))
        self._side.jump.connect(self._jump)
        self._side.checked.connect(self._ticked)
        self._numbers_due = QTimer(self, interval=30, singleShot=True)
        self._numbers_due.timeout.connect(self._show_numbers)
        self._timer = QTimer(self, interval=REFRESH_MS)
        self._timer.timeout.connect(self._refresh)
        self._show_history()
        context.background.run(lambda: offered_runs(context.database, run_ids), self._offer)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        self._closed = True
        self._timer.stop()
        self.closed.emit()
        super().closeEvent(event)

    # What is shown

    def _offer(self, runs: list[RunSummary]) -> None:
        if self._closed:
            return
        t, chosen, controls = self._context.texts, self._selection, self._controls
        self._offered = runs
        if not runs:
            self._note.setText(t("curves.deleted"))
            return
        controls.run.blockSignals(True)
        for run in runs:
            controls.run.addItem(f"{t('channel', n=run.channel + 1)}  {run.file_name}", run.id)
        controls.run.setCurrentIndex(controls.run.findData(self.run_ids[0]))
        controls.run.blockSignals(False)
        most = len(self._context.palette.series)
        chosen.runs = tuple(run.id for run in runs[:most])
        several = len(self.run_ids) > 1
        if several:
            controls.compare.setCurrentIndex(controls.compare.findData(Compare.RUNS))
        self._chosen()
        self._timer.start()

    def _chosen(self) -> None:
        controls, chosen = self._controls, self._selection
        before = (chosen.axis, chosen.compare, chosen.run_id, chosen.cycle)
        if chosen.run_id != controls.run.currentData():
            self._cycles_touched = False
        chosen.run_id = controls.run.currentData()
        chosen.compare = controls.compare.currentData()
        chosen.axis = controls.axis.currentData()
        chosen.show = controls.steps.currentData()
        chosen.cycle = controls.cycle.currentData()
        controls.run.setEnabled(chosen.compare is not Compare.RUNS)
        controls.steps.setVisible(chosen.axis is Axis.CAPACITY)
        controls.cycle.setVisible(chosen.compare is Compare.RUNS)
        if before[0] is not chosen.axis:
            self._show_quantities()
        moved = before != (chosen.axis, chosen.compare, chosen.run_id, chosen.cycle)
        if moved:
            self._chart.reset_history()
            self._chart.show_all()
        self._show()
        if moved and self._chart.markers.shown:
            self._chart.place_markers()
        self._refresh()

    def _ticked(self, keys: tuple) -> None:
        chosen, most = self._selection, len(self._context.palette.series)
        if len(keys) > most:
            tell(self, self._context.texts, self._context.texts("curves.most", n=most))
        elif chosen.compare is Compare.RUNS:
            chosen.runs = keys
        else:
            self._cycles_touched = True
            chosen.cycles = keys
        # After the list is done with the click that led here.
        QTimer.singleShot(0, self, self._ticks_changed)

    def _ticks_changed(self) -> None:
        self._show()
        self._refresh()

    def _refresh(self) -> None:
        """Fetch runs that are not known yet, and what is new of those that go on."""
        wanted = [
            run_id
            for run_id in self._selection.needed_runs
            if run_id not in self._gone and (run_id not in self._runs or self._runs[run_id].runs)
        ]
        if self._reading or self._closed or not wanted or self.isMinimized():
            return
        self._reading = True
        known, database = dict(self._runs), self._context.database

        def done(found: dict[int, LoadedRun]) -> None:
            if self._closed:
                return
            self._reading = False
            self._runs |= found
            self._gone |= set(wanted) - set(found)
            self._show()
            self._refresh_rest()

        def failed(error: Exception) -> None:
            if not self._closed:
                self._reading = False
                self._note.setText(f"{self._context.texts('error')}: {error}")
                self._note.show()

        self._context.background.run(lambda: read_runs(database, wanted, known), done, failed)

    def _refresh_rest(self) -> None:
        """Runs that were chosen while others were read."""
        if set(self._selection.needed_runs) - set(self._runs) - self._gone:
            self._refresh()

    def _show(self) -> None:
        chosen, context = self._selection, self._context
        run = self._runs.get(chosen.run_id)
        if run is not None and not self._cycles_touched:
            most = len(context.palette.series)
            chosen.cycles = spread_out(cycles_of(run.curve), most)
        comparing_runs = chosen.compare is Compare.RUNS
        self._colors.assign(list(chosen.runs if comparing_runs else chosen.cycles))
        self._lines = lines(chosen, self._runs, self._colors, context.palette, context.texts)
        self._chart.show_lines(self._lines, self._bands())
        self._strip.show_lines(self._lines)
        if comparing_runs:
            self._side.show_runs(self._offered, chosen.runs, self._colors.of)
            loaded = [self._runs[n].curve for n in chosen.runs if n in self._runs]
            longest = max(map(cycles_of, loaded), key=len, default=[])
            self._controls.show_cycles(longest)
        elif run is not None:
            ticked = chosen.cycles if chosen.compare is Compare.CYCLES else None
            self._side.show_steps(chosen.run_id, run.curve, ticked, self._colors.of)
        self._show_note()
        self._view_changed()

    def _bands(self) -> list[Band]:
        run = self._runs.get(self._selection.run_id)
        if run is None or not self._selection.is_plain or not len(run.curve.samples):
            return []
        seconds, listed = run.curve.samples.seconds, run.curve.program.listed
        palette = self._context.palette
        return [
            Band(
                float(seconds[part.first]),
                float(seconds[min(part.last + 1, len(seconds) - 1)]),
                tint(step_color(listed[part.step], palette), 0.08),
            )
            for part in run.curve.parts
        ]

    def _show_note(self) -> None:
        t, chosen = self._context.texts, self._selection
        shown = [self._runs[n] for n in chosen.needed_runs if n in self._runs]
        stride = max((run.curve.samples.stride for run in shown), default=1)
        if self._gone & set(chosen.needed_runs):
            text = t("curves.deleted")
        elif len(shown) < len(chosen.needed_runs):
            text = t("curves.reading")
        elif chosen.compare is Compare.CYCLES and shown and not cycles_of(shown[0].curve):
            text = t("history.no_loop")
        else:
            text = t("curves.thinned", n=stride) if stride > 1 else ""
        self._note.setText(text)
        self._note.setVisible(bool(text))
        self._controls.live.setEnabled(any(run.runs for run in shown))

    def _show_quantities(self) -> None:
        over_time = self._selection.axis is Axis.TIME
        self._chart.show_quantities(self._controls.quantities, over_time)

    # Moving about

    def _jump(self, low: float, high: float) -> None:
        if self._selection.is_plain:
            self._chart.show_x(low, high)

    def _go_live(self) -> None:
        self._chart.follow_end()
        self._view_changed()

    def _view_changed(self) -> None:
        self._strip.show_view(*self._chart.x_range)
        live = self._controls.live
        live.setChecked(live.isEnabled() and self._chart.follow is not Follow.NO)
        self._numbers_due.start()

    def _show_history(self) -> None:
        self._controls.back.setEnabled(self._chart.history.can_go_back)
        self._controls.forward.setEnabled(self._chart.history.can_go_forward)

    def _use_markers(self, shown: bool) -> None:
        if shown:
            self._chart.place_markers()
        self._chart.markers.show(shown)
        self._show_numbers()

    def _hovered(self, x: float | None) -> None:
        self._x = x
        self._numbers_due.start()

    def _show_numbers(self) -> None:
        markers = self._chart.markers
        stretch = markers.at if markers.shown else self._chart.x_range
        self._readings.show_numbers(
            self._lines, self._selection.axis, self._x, stretch, markers.shown
        )

    # Saving

    def _file_name(self) -> str:
        run = self._runs.get(self._selection.run_id)
        return run.summary.file_name if run else "curves"

    def _save_points(self) -> None:
        names = {id(run.curve): run.summary for run in self._runs.values()}
        points = Points(self._lines, names, self._selection.axis, *self._chart.x_range)
        self._saver.points(points, self._file_name())

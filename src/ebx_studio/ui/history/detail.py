"""The chosen run, or several compared: over time or cycle by cycle."""

from dataclasses import dataclass

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget

from ebx_studio.core.cycle_totals import cycle_totals, loops
from ebx_studio.core.program import Program
from ebx_studio.storage.history import Curve, History, RunSummary, StepRow
from ebx_studio.storage.run_repository import RunState
from ebx_studio.ui.charts import ClockAxis, ElectricalChart
from ebx_studio.ui.context import Context
from ebx_studio.ui.describe import clock
from ebx_studio.ui.history.overlay_chart import CountAxis, Line, OverlayChart
from ebx_studio.ui.history.run_colors import RunColors
from ebx_studio.ui.i18n.fault_text import fault_text
from ebx_studio.ui.results_table import ResultRow, ResultsTable
from ebx_studio.ui.widgets import Choice, label, row, tell


@dataclass(frozen=True)
class RunData:
    program: Program
    steps: list[StepRow]
    curve: Curve


class RunDetail(QWidget):
    expand_requested = Signal(list)  # the ids of the runs

    def __init__(self, context: Context) -> None:
        super().__init__()
        self._context = context
        self._runs: list[RunSummary] = []
        self._data: dict[int, RunData] = {}
        self._asked = 0  # answers to older requests are dropped
        self._colors = RunColors(context.palette.series)
        t = context.texts
        self._title = label(t("history.pick"), "section", wrap=True)
        self._about = label("", "muted", wrap=True)
        self._fault = label("", "problem", wrap=True)
        self._view = Choice()
        self._view.addItem(t("history.over_time"), False)
        self._view.addItem(t("history.per_cycle"), True)
        self._view.currentIndexChanged.connect(self._show)
        self._loop = Choice()
        self._loop.currentIndexChanged.connect(self._show)
        self._note = label("", "muted", wrap=True)
        self._chart = ElectricalChart(context.palette, t, self._expand)
        self._overlay = OverlayChart(
            context.palette,
            t,
            (f"{t('voltage')} (V)", f"{t('current')} (A)"),
            ClockAxis,
            clock,
            lambda volts, amps: f"{volts:.3f} V  {amps:+.3f} A",
            on_expand=self._expand,
        )
        self._cycles = OverlayChart(
            context.palette,
            t,
            (t("history.cycle_out"), t("history.cycle_in")),
            CountAxis,
            lambda number: f"{t('col.cycle')} {number:.0f}",
            lambda out_ah, in_ah: t("history.cycle_values", out=out_ah, into=in_ah),
            dots=True,
            on_expand=self._expand,
        )
        self._charts = QStackedWidget()
        self._charts.setMinimumHeight(260)
        for chart in (self._chart, self._overlay, self._cycles):
            self._charts.addWidget(chart)
        self._results = ResultsTable(t)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._title)
        layout.addWidget(self._about)
        layout.addWidget(self._fault)
        layout.addLayout(row(self._view, self._loop, None))
        layout.addWidget(self._note)
        layout.addWidget(self._charts, 3)
        layout.addWidget(self._results, 2)
        self.clear()

    @property
    def run_ids(self) -> list[int]:
        return [run.id for run in self._runs]

    def _expand(self) -> None:
        if self._runs:
            self.expand_requested.emit(self.run_ids)
        else:
            tell(self, self._context.texts, self._title.text())

    def clear(self, text: str = "") -> None:
        self._runs, self._data = [], {}
        self._asked += 1
        self._title.setText(text or self._context.texts("history.pick"))
        for widget in (self._about, self._fault, self._view, self._loop, self._note):
            widget.hide()
        self._chart.show_data([], [], [])
        self._charts.setCurrentWidget(self._chart)
        self._results.reset()

    def show_runs(self, runs: list[RunSummary]) -> None:
        """Called again whenever the list was read again."""
        t, most = self._context.texts, len(self._context.palette.series)
        shown = runs[:most]
        if shown == self._runs and all(run.state is not RunState.RUNNING for run in shown):
            return
        if [run.id for run in shown] != self.run_ids:
            self._data = {}
            self._results.reset()
            for chart in (self._chart, self._overlay, self._cycles):
                chart.show_all()
        self._runs = shown
        self._colors.assign(self.run_ids)
        if len(shown) == 1:
            run = shown[0]
            self._title.setText(run.file_name)
            place = f"{run.tester}, {t('channel', n=run.channel + 1)}"
            self._about.setText(f"{t('run.program')}: {run.name}  ·  {place}")
        else:
            self._title.setText(t("history.compare", n=len(shown)))
            self._about.setText(t("history.compare.most", n=most) if len(runs) > most else "")
        self._about.setVisible(bool(self._about.text()))
        fault = shown[0].fault if len(shown) == 1 else None
        self._fault.setText(fault_text(fault, t.language) if fault else "")
        self._fault.setVisible(fault is not None)
        self._load()

    def _load(self) -> None:
        self._asked += 1
        asked, run_ids = self._asked, self.run_ids

        def done(data: dict[int, RunData]) -> None:
            # With one missing, the list is about to be read again.
            if asked == self._asked and len(data) == len(run_ids):
                self._data = data
                self._fill_loops()
                self._show()

        self._context.background.run(lambda: self._read(run_ids), done)

    def _read(self, run_ids: list[int]) -> dict[int, RunData]:
        history = History(self._context.database)
        try:
            data = {}
            for run_id in run_ids:
                program = history.program(run_id)
                if program is not None:  # else it was deleted a moment ago
                    data[run_id] = RunData(program, history.steps(run_id), history.curve(run_id))
            return data
        finally:
            history.close()

    def _fill_loops(self) -> None:
        """Named after the first run; in the others it is the loop at the same place."""
        t, program = self._context.texts, self._data[self._runs[0].id].program
        names = [
            t(
                "history.loop",
                step=program.number(program.position(at).step),
                n=program.steps[at].count,
            )
            for at in loops(program)
        ]
        if names == [self._loop.itemText(n) for n in range(self._loop.count())]:
            return
        self._loop.blockSignals(True)
        self._loop.clear()
        self._loop.addItems(names)
        self._loop.blockSignals(False)

    def _show(self) -> None:
        if not self._data:
            return
        per_cycle, one = bool(self._view.currentData()), len(self._runs) == 1
        self._view.show()
        self._loop.setVisible(per_cycle and self._loop.count() > 1)
        self._note.hide()
        self._results.setVisible(one)
        if one:
            self._show_results(self._data[self._runs[0].id])
        if per_cycle:
            self._show_cycles()
        elif one:
            curve = self._data[self._runs[0].id].curve
            self._chart.show_data(curve.seconds, curve.voltage_v, curve.current_a, curve.breaks)
            self._charts.setCurrentWidget(self._chart)
        else:
            curves = [(run, self._data[run.id].curve) for run in self._runs]
            self._overlay.show_lines(
                [
                    self._line(run, c.seconds, c.voltage_v, c.current_a, c.breaks)
                    for run, c in curves
                ]
            )
            self._charts.setCurrentWidget(self._overlay)

    def _show_cycles(self) -> None:
        t, lines = self._context.texts, []
        place = max(0, self._loop.currentIndex())
        for run in self._runs:
            data = self._data[run.id]
            found = loops(data.program)
            if place < len(found):
                finished = run.state is RunState.FINISHED
                cycles = cycle_totals(data.program, data.steps, found[place], finished)
                numbers = [cycle.number for cycle in cycles]
                out_ah = [cycle.discharged_ah for cycle in cycles]
                in_ah = [cycle.charged_ah for cycle in cycles]
                lines.append(self._line(run, numbers, out_ah, in_ah))
        self._cycles.show_lines(lines)
        self._charts.setCurrentWidget(self._cycles)
        if not lines:
            self._note.setText(t("history.no_loop"))
        elif not any(len(line.x) for line in lines):
            self._note.setText(t("history.no_cycle"))
        else:
            return
        self._note.show()

    def _line(
        self, run: RunSummary, x: list, upper: list, lower: list, breaks: tuple[float, ...] = ()
    ) -> Line:
        return Line(run.file_name, self._colors.of(run.id), x, upper, lower, breaks)

    def _show_results(self, data: RunData) -> None:
        rows = [
            ResultRow(
                step.step_index,
                step.reason,
                step.elapsed_s,
                step.capacity_ah,
                step.energy_wh,
                step.end_voltage_v,
                step.completed_passes,
            )
            for step in data.steps
        ]
        self._results.show_rows(rows, data.program)

"""One channel: large readings, live chart, steps, results and faults."""

from PySide6.QtCore import Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QHBoxLayout, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from ebx_studio.core.cell_level import StepCharge, cell_level, since_known
from ebx_studio.core.run_types import END_PHASES, Phase
from ebx_studio.storage.assignments import Assignment
from ebx_studio.storage.history import latest_run
from ebx_studio.ui.battery_picture import BatteryPicture
from ebx_studio.ui.channel_actions import ChannelActions
from ebx_studio.ui.channel_state import SYMBOLS, ChannelState, state_color, state_style
from ebx_studio.ui.charts import ElectricalChart
from ebx_studio.ui.context import Context
from ebx_studio.ui.describe import (
    amps,
    clock,
    cycle_text,
    duration,
    next_index,
    part_text,
    step_detail,
    step_name,
)
from ebx_studio.ui.i18n.fault_text import fault_text
from ebx_studio.ui.live_store import LiveChannel, RunInfo
from ebx_studio.ui.results_table import ResultRow, ResultsTable
from ebx_studio.ui.step_colors import swatch
from ebx_studio.ui.widgets import button, clear, label, panel, row, tell

CELL_WIDTH = 200
WIDTH_FOR_CELL = 960

_TILES = {
    "voltage": "voltage",
    "current": "current",
    "capacity": "step_capacity",
    "energy": "step_energy",
    "time": "step_time",
}

_STYLES = {"stop": "danger", "run": "primary", "start": "primary", "resume": "primary"}

_LONG = {"change": "change.long", "clear": "clear.long"}


class ChannelPage(QWidget):
    closed = Signal()
    expand_requested = Signal(list)  # the ids of the runs

    def __init__(self, context: Context, actions: ChannelActions) -> None:
        super().__init__()
        self.setObjectName("page")
        self._context = context
        self._actions = actions
        self._key: tuple[str, int] | None = None
        self._shown_actions: tuple[str, ...] | None = None
        self._has_run = False
        self._shown_run: RunInfo | Assignment | None = None
        t = context.texts
        self._title = label("", "title")
        self._state = label("", "section")
        self._fault = label("", "problem", wrap=True)
        self._buttons = row()
        self._tiles = {name: label("–", "number") for name in _TILES}
        self._battery = BatteryPicture(context.palette)
        self._level_note = label("", "muted", wrap=True)
        self._chart = ElectricalChart(context.palette, t, self._expand)
        self._program = label("", "section", wrap=True)
        self._saved_as = label("", "muted", wrap=True)
        self._steps = QListWidget()
        self._now = label("", "muted", wrap=True)  # inside a Pulse, OCV or HPPC step
        self._results = ResultsTable(t)

        tiles = QHBoxLayout()
        for name, value in self._tiles.items():
            box = QVBoxLayout()
            box.addWidget(label(t(_TILES[name]), "muted"))
            box.addWidget(value)
            tiles.addLayout(box, 1)
        self._overall = label("", "section")
        numbers = QVBoxLayout()
        numbers.setSpacing(10)
        numbers.addLayout(tiles)
        numbers.addWidget(self._overall)
        header = row(button(t("back"), self.closed.emit), self._title, self._state, None)
        header.addLayout(self._buttons)
        chart = QVBoxLayout()
        chart.addWidget(self._chart)
        side = QVBoxLayout()
        side.addWidget(self._program)
        side.addWidget(self._saved_as)
        side.addWidget(self._steps, 3)
        side.addWidget(self._now)
        side.addWidget(self._results, 2)
        body = QHBoxLayout()
        body.setSpacing(12)
        picture = QVBoxLayout()
        picture.addWidget(self._battery, 1)
        picture.addWidget(self._level_note)
        self._cell = panel(picture)
        self._cell.setFixedWidth(CELL_WIDTH)
        body.addWidget(self._cell)
        body.addWidget(panel(chart), 3)
        body.addLayout(side, 2)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(12)
        layout.addLayout(header)
        layout.addWidget(self._fault)
        layout.addWidget(panel(numbers))
        layout.addLayout(body, 1)
        context.store.channel_changed.connect(self._changed)
        context.store.link_changed.connect(self._link_changed)
        actions.assigned.connect(self._changed)

    def open(self, tester: str, channel: int) -> None:
        self._key = (tester, channel)
        self._title.setText(f"{tester}  ·  {self._context.texts('channel', n=channel + 1)}")
        self._shown_actions = self._shown_run = None
        self._results.reset()
        self._chart.show_all()
        self._refresh()
        self._battery.jump()

    def _expand(self) -> None:
        """After a restart the channel has no run until Start: then its latest saved one."""
        run_id = self._context.store.channel(*self._key).run_id
        if run_id is not None:
            self.expand_requested.emit([run_id])
            return
        key, database = self._key, self._context.database
        self._context.background.run(lambda: latest_run(database, key), self._expand_saved)

    def _expand_saved(self, run_id: int | None) -> None:
        if run_id is None:
            tell(self, self._context.texts, self._context.texts("curves.no_runs"))
        else:
            self.expand_requested.emit([run_id])

    def _changed(self, tester: str, channel: int) -> None:
        if self._key == (tester, channel) and self.isVisible():
            self._refresh()

    def _link_changed(self, tester: str) -> None:
        if self._key is not None and self._key[0] == tester and self.isVisible():
            self._refresh()

    def _refresh(self) -> None:
        t, store = self._context.texts, self._context.store
        live = store.channel(*self._key)
        state = store.state(*self._key)
        self._state.setText(f"{SYMBOLS[state]}  {t('state.' + state.value)}")
        self._state.setStyleSheet(state_style(state, self._context.palette))
        faults = list(dict.fromkeys(fault_text(fault, t.language) for fault in live.faults))
        self._fault.setText("\n".join(faults))
        self._fault.setVisible(bool(faults))
        self._show_numbers(live)
        self._show_overall(live)
        self._show_level(live, state)
        trace = live.trace
        self._chart.show_data(trace.seconds, trace.voltage_v, trace.current_a, trace.breaks)
        self._show_program(live)
        self._results.show_rows(live.results, live.run.program if live.run else None, ResultRow.of)
        self._show_actions()

    def _show_numbers(self, live: LiveChannel) -> None:
        if live.sample is None:
            for tile in self._tiles.values():
                tile.setText("–")
            return
        reading, run = live.sample.reading, live.sample.run
        self._tiles["voltage"].setText(f"{reading.voltage_v:.3f} V")
        self._tiles["current"].setText(amps(reading.current_a))
        progress = run.progress if run else None
        self._tiles["capacity"].setText(f"{progress.capacity_ah:.3f} Ah" if progress else "–")
        self._tiles["energy"].setText(f"{progress.energy_wh:.3f} Wh" if progress else "–")
        self._tiles["time"].setText(clock(progress.elapsed_s) if progress else "–")

    def _show_overall(self, live: LiveChannel) -> None:
        """Of the whole run, while the tiles are of the current step."""
        t, run, texts = self._context.texts, live.sample.run if live.sample else None, []
        if run is not None and live.run is not None:
            passes = cycle_text(live.run.program, run.step_index, run.completed_passes)
            if passes:
                texts.append(t("cycle", text=passes))
            texts.append(t("since_start", time=duration(round(live.lasted_s))))
            if run.phase not in END_PHASES and live.timeline is not None:
                left = live.timeline.left_s(
                    run.step_index, run.completed_passes, run.progress.elapsed_s
                )
                if left is not None:
                    texts.append(t("time_left", time=duration(round(left))))
        self._overall.setText("     ".join(texts))
        self._overall.setVisible(bool(texts))

    def _show_level(self, live: LiveChannel, state: ChannelState) -> None:
        run, found, flow = live.sample.run if live.sample else None, None, 0.0
        if run is not None and live.run is not None:
            ended = [
                StepCharge(it.step_index, it.completed_passes, it.progress.capacity_ah, it.reason)
                for it in since_known(live.run.program, live.results)
            ]
            now = StepCharge(run.step_index, run.completed_passes, run.progress.capacity_ah)
            found = cell_level(live.run.program, ended, now)
        if state in (ChannelState.CHARGING, ChannelState.DISCHARGING):
            most = max(map(abs, live.trace.current_a), default=0.0) or 1.0
            flow = (live.sample.reading.current_a or 0.0) / most
        color = state_color(state, self._context.palette)
        self._battery.show_state(found.fraction if found else 0.0, flow, color)
        key = "level.counted" if found and found.known else "level.from_start"
        self._level_note.setText(self._context.texts(key) if found else "")
        self._has_run = run is not None
        self._show_cell()

    def _show_cell(self) -> None:
        """The numbers and the curves come first in a narrow window. Without a run nothing
        is known about the level, and an empty picture would say otherwise."""
        self._cell.setVisible(self._has_run and self.width() >= WIDTH_FOR_CELL)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        self._show_cell()
        super().resizeEvent(event)

    @staticmethod
    def _paused(live: LiveChannel) -> bool:
        return live.sample.run.phase is Phase.PAUSED

    def _waiting(self, live: LiveChannel) -> Assignment | None:
        """The program that Start would run, unless it is the one that just ran."""
        assigned = self._context.assignments.get(*self._key)
        if assigned is None or not self._actions.idle(*self._key):
            return None
        same = live.run is not None and live.run.name == assigned.name
        return None if same else assigned

    def _show_program(self, live: LiveChannel) -> None:
        t = self._context.texts
        waiting = self._waiting(live)
        shown = waiting or live.run
        if shown is not self._shown_run or shown is None:
            self._shown_run = shown
            self._steps.clear()
            name = shown.name if shown else t("no_program")
            self._program.setText(t("assigned", name=name) if waiting else name)
            saved_as = live.run.saved_as if live.run and not waiting else ""
            self._saved_as.setText(t("saved_as", name=saved_as))
            self._saved_as.setVisible(bool(saved_as))
            for number, step in enumerate(shown.program.latest if shown else (), 1):
                text = f"{number}.  {step_name(step, t)}   {step_detail(step, t)}"
                icon = swatch(step, self._context.palette)
                self._steps.addItem(QListWidgetItem(icon, text))
        run, now = live.sample.run if live.sample else None, ""
        if run is not None and live.run is not None and waiting is None:
            program = live.run.program
            saved = live.sample.checkpoint
            index = next_index(program, saved) if saved and self._paused(live) else run.step_index
            self._steps.setCurrentRow(program.position(index).step - program.latest_start)
            if index != run.step_index and index < len(program.steps):
                number = program.number(program.position(index).step)
                now = self._context.texts("run_edit.next", n=number)
            elif part := part_text(program, run.step_index):
                step = program.steps[run.step_index]
                now = f"{t('part_now')} {part}:  {step_name(step, t)} {step_detail(step, t)}"
        self._now.setText(now)
        self._now.setVisible(bool(now))

    def _show_actions(self) -> None:
        available = self._actions.available(*self._key)
        if not available and self._actions.idle(*self._key):
            available = ("change",)  # it can be set before there is a cell
        if available == self._shown_actions:
            return
        self._shown_actions = available
        clear(self._buttons)
        for action in available:
            style = _STYLES.get(action, "")
            self._buttons.addWidget(
                button(
                    self._context.texts(_LONG.get(action, action)),
                    lambda action=action: self._actions.perform(action, *self._key),
                    style,
                    self._context.texts(f"tip.{action}"),
                )
            )

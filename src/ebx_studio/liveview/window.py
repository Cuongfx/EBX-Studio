"""The window: the moving cell, the numbers, the curves and the steps of one test."""

import time
from datetime import datetime
from functools import partial
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QVBoxLayout,
    QWidget,
)

from ebx_studio.core.c_rate import to_amps
from ebx_studio.core.cell_level import CellLevel, StepCharge, cell_level
from ebx_studio.core.program import ChargeStep, RestStep
from ebx_studio.core.run_types import END_PHASES, Phase
from ebx_studio.liveview.reader import Followed, Look, look
from ebx_studio.storage.history import RunSummary
from ebx_studio.storage.run_repository import RunState
from ebx_studio.ui.background import Background
from ebx_studio.ui.battery_picture import BatteryPicture
from ebx_studio.ui.channel_state import SYMBOLS, ChannelState, state_color, state_in, state_style
from ebx_studio.ui.charts import ElectricalChart
from ebx_studio.ui.describe import (
    amps,
    clock,
    cycle_text,
    duration,
    part_text,
    step_detail,
    step_name,
)
from ebx_studio.ui.i18n.fault_text import fault_text
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.results_table import ResultRow, ResultsTable
from ebx_studio.ui.step_colors import swatch
from ebx_studio.ui.theme import Palette
from ebx_studio.ui.widgets import Choice, label, panel, row

LOOK_EVERY_MS = 500
QUIET_S = 6.0  # the app writes about once a second

_TILES = {
    "voltage": "voltage",
    "current": "current",
    "capacity": "step_capacity",
    "energy": "step_energy",
    "time": "step_time",
}
_ENDED = {
    RunState.FINISHED: ChannelState.FINISHED,
    RunState.STOPPED_BY_USER: ChannelState.STOPPED,
    RunState.INTERRUPTED: ChannelState.STOPPED,
    RunState.ERROR: ChannelState.FAULT,
}


class LiveWindow(QMainWindow):
    def __init__(self, folder: Path, t: Texts, palette: Palette, run_id: int | None = None) -> None:
        super().__init__()
        self._database = folder / "runs.sqlite"
        self._t = t
        self._palette = palette
        self._followed: Followed | None = None
        self._wanted = run_id
        self._listed: list[tuple[int, str]] = []
        self._looking = False
        self._background = Background(self._failed)
        self.setWindowTitle(f"EBX Studio – {t('live.title')}")
        self.resize(1240, 780)

        self._runs = Choice()
        self._runs.setMinimumWidth(320)
        self._runs.addItem(t("live.latest"), None)
        self._runs.activated.connect(self._choose)
        self._name = label("", "title")
        self._state = label("", "section")
        self._warning = label("", "problem", wrap=True)
        self._empty = label(t("live.none", folder=folder), "muted", wrap=True)
        self._battery = BatteryPicture(palette)
        self._level_note = label("", "muted", wrap=True)
        self._tiles = {name: label("–", "number") for name in _TILES}
        self._overall = label("", "section")
        self._chart = ElectricalChart(palette, t)
        self._steps = QListWidget()
        self._steps.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._now = label("", "muted", wrap=True)
        self._results = ResultsTable(t)
        self._last = label("", "muted")
        self._build()
        self._show(Look((), None))

        self._timer = QTimer(self, interval=LOOK_EVERY_MS)
        self._timer.timeout.connect(self._look)
        self._timer.start()
        self._look()

    def _build(self) -> None:
        t = self._t
        tiles = QHBoxLayout()
        for name, value in self._tiles.items():
            box = QVBoxLayout()
            box.addWidget(label(t(_TILES[name]), "muted"))
            box.addWidget(value)
            tiles.addLayout(box, 1)
        numbers = QVBoxLayout()
        numbers.setSpacing(8)
        numbers.addLayout(tiles)
        numbers.addWidget(self._overall)
        picture = QVBoxLayout()
        picture.addWidget(self._battery, 1)
        picture.addWidget(self._level_note)
        chart = QVBoxLayout()
        chart.addWidget(self._chart)
        side = QVBoxLayout()
        side.addWidget(self._steps, 3)
        side.addWidget(self._now)
        side.addWidget(self._results, 2)
        middle = QVBoxLayout()
        middle.setSpacing(12)
        middle.addWidget(panel(numbers))
        lower = QHBoxLayout()
        lower.setSpacing(12)
        lower.addWidget(panel(chart), 3)
        lower.addLayout(side, 2)
        middle.addLayout(lower, 1)
        cell = panel(picture)
        cell.setFixedWidth(270)
        body = QHBoxLayout()
        body.setSpacing(12)
        body.addWidget(cell)
        body.addLayout(middle, 1)
        self._body = QWidget()
        body.setContentsMargins(0, 0, 0, 0)
        self._body.setLayout(body)
        page = QWidget()
        page.setObjectName("page")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(12)
        layout.addLayout(row(self._name, self._state, None, self._last, self._runs))
        layout.addWidget(self._warning)
        layout.addWidget(self._empty)
        layout.addWidget(self._body, 1)
        self.setCentralWidget(page)

    # Reading

    def _choose(self) -> None:
        self._wanted = self._runs.currentData()
        self._look()

    def _look(self) -> None:
        if self._looking or self.isMinimized():
            return
        self._looking = True
        read = partial(look, self._database, self._wanted, self._followed)
        self._background.run(read, self._looked)

    def _looked(self, found: Look) -> None:
        self._looking = False
        self._show(found)

    def _failed(self, error: Exception) -> None:
        self._looking = False
        self._warn(self._t("live.unread", error=error))

    # Showing

    def _show(self, found: Look) -> None:
        followed, before = found.followed, self._followed
        self._followed = followed
        self._empty.setVisible(followed is None)
        self._body.setVisible(followed is not None)
        self._list_runs(found.runs)
        if followed is None:
            self._name.setText(self._t("live.title"))
            for widget in (self._state, self._last, self._warning):
                widget.setText("")
            return
        another = before is None or before.run.id != followed.run.id
        if another or before.program != followed.program:
            self._show_program(followed)
        changed = another or before.latest != followed.latest or before.steps != followed.steps
        if changed:
            self._show_numbers(followed)
            curve = followed.curve
            self._chart.show_data(curve.seconds, curve.voltage_v, curve.current_a, curve.breaks)
            self._results.show_rows([_result(it) for it in followed.steps], followed.program)
        self._show_state(followed)
        if another:
            self._battery.jump()

    def _list_runs(self, runs: tuple[RunSummary, ...]) -> None:
        t = self._t
        listed = [
            (run.id, f"{run.file_name or run.name}  ·  {t(f'run_state.{run.state.value}')}")
            for run in runs
        ]
        if listed == self._listed or self._runs.view().isVisible():
            return
        self._listed = listed
        self._runs.clear()
        self._runs.addItem(t("live.latest"), None)
        for run_id, text in listed:
            self._runs.addItem(text, run_id)
        place = self._runs.findData(self._wanted) if self._wanted is not None else 0
        if place < 0:  # deleted, or no longer among the latest
            self._wanted, place = None, 0
        self._runs.setCurrentIndex(place)

    def _show_program(self, followed: Followed) -> None:
        run, t = followed.run, self._t
        self._name.setText(run.file_name or run.name)
        self._name.setToolTip(f"{run.name}, {run.tester}, {t('channel', n=run.channel + 1)}")
        self._chart.show_all()
        self._results.reset()
        self._steps.clear()
        for number, step in enumerate(followed.program.latest, 1):
            text = f"{number}.  {step_name(step, t)}   {step_detail(step, t)}"
            self._steps.addItem(QListWidgetItem(swatch(step, self._palette), text))

    def _show_numbers(self, followed: Followed) -> None:
        latest, program, t = followed.latest, followed.program, self._t
        if latest is None:
            for tile in self._tiles.values():
                tile.setText("–")
            self._overall.setText("")
            self._now.setText("")
            self._last.setText("")
            return
        self._tiles["voltage"].setText(f"{latest.voltage_v:.3f} V")
        self._tiles["current"].setText(amps(latest.current_a))
        self._tiles["capacity"].setText(f"{latest.capacity_ah:.3f} Ah")
        self._tiles["energy"].setText(f"{latest.energy_wh:.3f} Wh")
        self._tiles["time"].setText(clock(latest.elapsed_s))
        texts = []
        inside = latest.step_index < len(program.steps)
        if inside:
            at = program.position(latest.step_index).step
            total = program.version_length(at)
            texts.append(t("step_of", n=program.number(at), total=total))
            self._steps.setCurrentRow(at - program.latest_start)
            if passes := cycle_text(program, latest.step_index, latest.completed_passes):
                texts.append(t("cycle", text=passes))
        texts.append(t("since_start", time=clock(latest.at - followed.run.started_at.timestamp())))
        step = program.steps[latest.step_index] if inside else None
        if latest.phase is Phase.RESTING and isinstance(step, RestStep):
            left = max(0.0, step.duration_s - latest.elapsed_s)
            texts.append(t("time_left", time=clock(left)))
        self._overall.setText("     ".join(texts))
        part = part_text(program, latest.step_index) if inside else ""
        now = f"{part}:  {step_name(step, t)} {step_detail(step, t)}" if part else ""
        self._now.setText(f"{t('part_now')} {now}" if now else "")
        self._now.setVisible(bool(part))
        self._last.setText(t("live.last", time=f"{datetime.fromtimestamp(latest.at):%H:%M:%S}"))

    def _show_state(self, followed: Followed) -> None:
        run, latest, t = followed.run, followed.latest, self._t
        if run.state is not RunState.RUNNING:
            state = _ENDED[run.state]
            word = t(f"run_state.{run.state.value}")
        else:
            phase, current_a = Phase.WAIT_OFF, 0.0
            if latest is not None:
                phase, current_a = latest.phase, latest.current_a
            state = ChannelState.FAULT if run.fault else state_in(phase, current_a)
            word = t(f"state.{state.value}")
        quiet_s = self._quiet_s(followed)
        mode = charge_mode(followed) if state is ChannelState.CHARGING else ""
        self._state.setText(f"{SYMBOLS[state]}  {word}{mode}")
        self._state.setStyleSheet(state_style(state, self._palette))
        if run.fault:
            self._warn(fault_text(run.fault, t.language))
        else:
            self._warn(t("live.stale", time=duration(round(quiet_s))) if quiet_s else "")
        flowing = latest is not None and state in (ChannelState.CHARGING, ChannelState.DISCHARGING)
        most = max(map(abs, followed.curve.current_a), default=0.0) or 1.0
        flow = latest.current_a / most if flowing and not quiet_s else 0.0
        found = cell_level_of(followed)
        self._battery.show_state(
            found.fraction if found else 0.0, flow, state_color(state, self._palette)
        )
        note = ""
        if found:
            note = t("level.counted" if found.known else "level.from_start")
        self._level_note.setText(note)

    def _quiet_s(self, followed: Followed) -> float:
        """How long nothing came although it should have; 0 if all is well."""
        latest = followed.latest
        since = latest.at if latest else followed.run.started_at.timestamp()
        if followed.run.state is not RunState.RUNNING:
            return 0.0
        if latest and (latest.phase is Phase.PAUSED or latest.phase in END_PHASES):
            return 0.0  # nothing is saved then
        every_s = 0.0
        if latest and latest.step_index < len(followed.program.steps):
            step = followed.program.steps[latest.step_index]
            every_s = getattr(step, "sample_every_s", None) or 0.0
        quiet_s = time.time() - since
        return quiet_s if quiet_s > QUIET_S + 1.5 * every_s else 0.0

    def _warn(self, text: str) -> None:
        self._warning.setText(text)
        self._warning.setVisible(bool(text))


def cell_level_of(followed: Followed) -> CellLevel | None:
    ended = [
        StepCharge(it.step_index, it.completed_passes, it.capacity_ah, it.reason)
        for it in followed.steps
    ]
    at = followed.latest
    now = StepCharge(at.step_index, at.completed_passes, at.capacity_ah) if at else None
    return cell_level(followed.program, ended, now)


def charge_mode(followed: Followed) -> str:
    """CV once the voltage is at its limit and the current has begun to fall."""
    latest, program = followed.latest, followed.program
    step = program.steps[latest.step_index]
    if not isinstance(step, ChargeStep):
        return ""
    set_a = to_amps(step.current, program.cell_capacity_ah)
    holds = step.constant_voltage and latest.voltage_v >= step.ceiling_v - 0.02
    return "  ·  CV" if holds and latest.current_a < 0.98 * set_a else "  ·  CC"


def _result(step: object) -> ResultRow:
    return ResultRow(
        step.step_index,
        step.reason,
        step.elapsed_s,
        step.capacity_ah,
        step.energy_wh,
        step.end_voltage_v,
        step.completed_passes,
    )

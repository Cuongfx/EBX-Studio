"""One channel among all of them: a moving cell, its numbers and its curves."""

from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout

from ebx_studio.app.live_feed import ChannelNow
from ebx_studio.core.run_types import Phase
from ebx_studio.liveview.reader import Followed
from ebx_studio.liveview.window import cell_level_of, charge_mode
from ebx_studio.storage.history import Curve
from ebx_studio.ui.battery_picture import BatteryPicture
from ebx_studio.ui.channel_state import (
    SYMBOLS,
    ChannelState,
    state_color,
    state_now,
    state_style,
)
from ebx_studio.ui.dashboard.sparkline import Sparkline
from ebx_studio.ui.describe import amps, clock, cycle_text, progress, step_detail, step_name
from ebx_studio.ui.i18n.fault_text import fault_text
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.theme import Palette
from ebx_studio.ui.widgets import label, row

NO_CURVE = Curve([], [], [])
BATTERY_SCALE = 0.62


class ChannelTile(QFrame):
    opened = Signal(int)  # the run to show in full

    def __init__(self, t: Texts, palette: Palette, channel: int) -> None:
        super().__init__()
        self._t = t
        self._palette = palette
        self._run_id: int | None = None
        self.setObjectName("card")
        self.setMinimumSize(250, 280)
        self._state = label()
        self._strip = QFrame()
        self._strip.setFixedHeight(3)
        self._battery = BatteryPicture(palette, BATTERY_SCALE)
        self._battery.setFixedWidth(104)
        self._level = label("", "muted")
        self._level.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._voltage = label("", "cardNumber")
        self._current = label("", "cardNumber")
        self._name = label("", "section")
        self._step = label("", "muted", wrap=True)
        self._amount = label("", "muted")
        self._time = label("", "muted")
        self._problem = label("", "problem", wrap=True)
        self._volts = Sparkline(palette.voltage)
        self._amps = Sparkline(palette.current)
        cell = QVBoxLayout()
        cell.addWidget(self._battery, 1)
        cell.addWidget(self._level)
        numbers = QVBoxLayout()
        numbers.setSpacing(3)
        for widget in (
            *(self._voltage, self._current, self._name),
            *(self._step, self._amount, self._time, self._problem),
        ):
            numbers.addWidget(widget)
        numbers.addStretch()
        body = QHBoxLayout()
        body.addLayout(cell)
        body.addLayout(numbers, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(6)
        layout.addLayout(row(label(t("channel", n=channel + 1), "section"), None, self._state))
        layout.addWidget(self._strip)
        layout.addLayout(body, 1)
        layout.addWidget(self._volts)
        layout.addWidget(self._amps)
        self.show_channel(None, None, False)

    def show_channel(
        self, now: ChannelNow | None, followed: Followed | None, contact: bool
    ) -> None:
        """Without ``contact`` the numbers are the last ones known, and nothing moves."""
        state = ChannelState.DISCONNECTED
        if now is not None and contact:
            phase = Phase(now.phase) if now.phase else None
            state = state_now(phase, now.fault is not None, now.voltage_v, now.current_a)
        self._voltage.setText(f"{now.voltage_v:.3f} V" if now else "– V")
        self._current.setText(amps(now.current_a) if now else "– A")
        self._show_state(state, followed)
        self._show_run(followed)
        self._show_cell(now, state, followed)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._run_id is not None and self.rect().contains(event.position().toPoint()):
            self.opened.emit(self._run_id)

    def _show_state(self, state: ChannelState, followed: Followed | None) -> None:
        # The saved readings may be a moment behind the live ones.
        latest = followed.latest if followed else None
        saved = latest is not None and latest.step_index < len(followed.program.steps)
        mode = charge_mode(followed) if saved and state is ChannelState.CHARGING else ""
        self._state.setText(f"{SYMBOLS[state]}  {self._t('state.' + state.value)}{mode}")
        self._state.setStyleSheet(state_style(state, self._palette))
        color = state_color(state, self._palette)
        self._strip.setStyleSheet(f"background: {color}; border-radius: 1px;")

    def _show_run(self, followed: Followed | None) -> None:
        t = self._t
        another = (followed.run.id if followed else None) != self._run_id
        self._run_id = followed.run.id if followed else None
        if another:
            self._battery.jump()
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if followed else Qt.CursorShape.ArrowCursor
        )
        self.setToolTip(t("live.open") if followed else "")
        name = step = amount = time = problem = ""
        curve = NO_CURVE
        if followed is not None:
            run, program, latest = followed.run, followed.program, followed.latest
            curve = followed.curve
            name = run.name
            problem = fault_text(run.fault, t.language) if run.fault else ""
            if latest is not None:
                amount = f"{latest.capacity_ah:.3f} Ah\n{latest.energy_wh:.3f} Wh"
                time = clock(latest.elapsed_s)
                if latest.step_index < len(program.steps):
                    at = program.steps[latest.step_index]
                    place = progress(program, latest.step_index, t)
                    step = f"{place}: {step_name(at, t)} {step_detail(at, t)}"
                    passes = cycle_text(program, latest.step_index, latest.completed_passes)
                    time += f"  ·  {t('cycle', text=passes)}" if passes else ""
        room = max(60, self.width() - 150)
        metrics = self._name.fontMetrics()
        self._name.setText(metrics.elidedText(name, Qt.TextElideMode.ElideRight, room))
        self._step.setText(step)
        self._amount.setText(amount)
        self._time.setText(time)
        self._problem.setText(problem)
        self._problem.setVisible(bool(problem))
        self._volts.show_trace(curve)
        self._amps.show_trace(replace(curve, voltage_v=curve.current_a))

    def _show_cell(
        self, now: ChannelNow | None, state: ChannelState, followed: Followed | None
    ) -> None:
        t = self._t
        found = cell_level_of(followed) if followed else None
        flowing = state in (ChannelState.CHARGING, ChannelState.DISCHARGING)
        flow = 0.0
        if now is not None and flowing:
            most = max(map(abs, followed.curve.current_a), default=0.0) if followed else 0.0
            flow = now.current_a / max(most, abs(now.current_a))
        color = state_color(state, self._palette)
        self._battery.show_state(found.fraction if found else 0.0, flow, color)
        # A level is only a level once the cell was full or empty; before that it is a guess.
        known = found is not None and found.known
        self._level.setText(f"{found.fraction:.0%}" if known else t("live.level_unknown"))
        self._level.setToolTip(t("level.counted" if known else "level.from_start"))

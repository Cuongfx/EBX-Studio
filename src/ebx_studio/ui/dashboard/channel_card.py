"""One channel on the overview."""

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QContextMenuEvent, QResizeEvent
from PySide6.QtWidgets import QFrame, QSizePolicy, QVBoxLayout

from ebx_studio.core.protection import ChannelLimits
from ebx_studio.core.run_types import RunStatus
from ebx_studio.ui.channel_actions import ChannelActions
from ebx_studio.ui.channel_state import SYMBOLS, ChannelState, state_color, state_style
from ebx_studio.ui.context import Context
from ebx_studio.ui.describe import amps, clock, cycle_text, progress, running_step
from ebx_studio.ui.i18n.fault_text import fault_text
from ebx_studio.ui.live_store import LiveChannel
from ebx_studio.ui.widgets import button, clear, label, row


class ChannelCard(QFrame):
    menu_requested = Signal(str, int, QPoint)

    def __init__(
        self, context: Context, actions: ChannelActions, tester: str, channel: int
    ) -> None:
        super().__init__()
        self._context = context
        self._actions = actions
        self._key = (tester, channel)
        self._shown_actions: tuple[str, ...] | None = None
        self.setObjectName("card")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumSize(200, 208)
        self._state = label()
        self._voltage = label("", "cardNumber")
        self._current = label("", "cardNumber")
        self._program = label("", "muted")
        self._step = label("", "muted")
        t = context.texts
        self._clear = button(
            t("clear"), lambda: actions.perform("clear", tester, channel), tip=t("tip.clear")
        )
        self._clear.setFixedSize(24, 22)
        self._clear.setStyleSheet("padding: 0;")
        self._cycle = label("", "muted")
        self._amount = label("", "muted")
        self._strip = QFrame()
        self._strip.setFixedHeight(3)
        self._note = label("", wrap=True)
        self._doing = label("", "muted")
        # Its text is cut to the card, so it must not widen it.
        self._doing.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._limits = label("", "muted")
        self._total = label("", "section")
        self._buttons = row()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)
        name = label(context.texts("channel", n=channel + 1), "section")
        layout.addLayout(row(name, None, self._state))
        layout.addWidget(self._strip)
        layout.addLayout(row(self._voltage, None, self._current))
        layout.addLayout(row(self._program, None, self._step, self._clear))
        layout.addLayout(row(self._total, None, self._amount))
        layout.addWidget(self._doing)
        layout.addWidget(self._cycle)
        layout.addWidget(self._note)
        layout.addWidget(self._limits)
        layout.addStretch()
        layout.addLayout(self._buttons)
        self.refresh()

    def refresh(self) -> None:
        t, store = self._context.texts, self._context.store
        live = store.channel(*self._key)
        state = store.state(*self._key)
        self._show_state(state)
        known = live.sample is not None and state is not ChannelState.DISCONNECTED
        reading = live.sample.reading if known else None
        self._voltage.setText(f"{reading.voltage_v:.3f} V" if reading else "– V")
        self._current.setText(amps(reading.current_a) if reading else "– A")
        run = live.sample.run if live.sample else None
        name = step = cycle = amount = ""
        if run is not None and live.run is not None:
            step = progress(live.run.program, run.step_index, t)
            name = live.run.name
            passes = cycle_text(live.run.program, run.step_index, run.completed_passes)
            cycle = t("cycle", text=passes) if passes else ""
            amount = clock(run.progress.elapsed_s)
        assigned = self._context.assignments.get(*self._key)
        waiting = bool(assigned) and self._actions.idle(*self._key) and assigned.name != name
        if waiting:
            name, step = t("assigned", name=assigned.name), ""
            cycle = amount = ""
        metrics = self._program.fontMetrics()
        clearable = "clear" in self._actions.available(*self._key)
        self._clear.setVisible(clearable)
        room = self.width() - 44 - metrics.horizontalAdvance(step) - (32 if clearable else 0)
        self._program.setText(metrics.elidedText(name, Qt.TextElideMode.ElideRight, room))
        saved_as = live.run.saved_as if live.run and name == live.run.name else ""
        self._program.setToolTip("\n".join(filter(None, (name, saved_as))))
        self._step.setText(step)
        self._cycle.setText(cycle)
        self._cycle.setVisible(bool(cycle))
        self._amount.setText(amount)
        self._amount.setToolTip(t("this_step"))
        if waiting:
            self._show_limits(assigned.limits)
            self._show_run(None, live)
        else:
            self._show_limits(live.run.limits if live.run else None)
            self._show_run(run, live)
        fault = run.fault if run else None
        self._note.setText(fault_text(fault, t.language) if fault else "")
        self._note.setVisible(fault is not None)
        self._doing.setVisible(fault is None)
        self._show_actions()

    def _show_run(self, run: RunStatus | None, live: LiveChannel) -> None:
        """What the step does and all the Ah moved since the start."""
        t = self._context.texts
        doing = running_step(live.run.program, run.step_index, t) if run and live.run else ""
        metrics = self._doing.fontMetrics()
        room = self.width() - 32
        self._doing.setText(metrics.elidedText(doing, Qt.TextElideMode.ElideRight, room))
        self._doing.setToolTip(doing)
        self._total.setText(t("total_ah", ah=live.total_ah) if run else "")
        self._total.setToolTip(t("tip.total_ah") if run else "")

    def _show_limits(self, limits: ChannelLimits | None) -> None:
        if limits is None:
            self._limits.setText("")
            self._limits.setToolTip("")
            return
        t = self._context.texts
        both = dict.fromkeys((limits.charge_a, limits.discharge_a))
        self._limits.setText(
            f"Imax {'/'.join(f'{it:g}' for it in both)} A  ·  Vmax {limits.max_voltage_v:.2f} V"
        )
        self._limits.setToolTip(
            t(
                "run.limits",
                low=limits.min_voltage_v,
                high=limits.max_voltage_v,
                charge=limits.charge_a,
                discharge=limits.discharge_a,
            )
        )

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.refresh()

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802
        self.menu_requested.emit(*self._key, event.globalPos())

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        self.style().unpolish(self)
        self.style().polish(self)

    def _show_state(self, state: ChannelState) -> None:
        self._state.setText(f"{SYMBOLS[state]}  {self._context.texts('state.' + state.value)}")
        self._state.setStyleSheet(state_style(state, self._context.palette))
        color = state_color(state, self._context.palette)
        self._strip.setStyleSheet(f"background: {color}; border-radius: 1px;")
        name = "fault" if state is ChannelState.FAULT else ""
        if self.property("state") != name:
            self.setProperty("state", name)
            self.style().unpolish(self)
            self.style().polish(self)

    def _show_actions(self) -> None:
        offered = self._actions.available(*self._key)
        available = tuple(name for name in offered if name not in ("skip", "goto", "clear"))
        if available == self._shown_actions:
            return
        self._shown_actions = available
        clear(self._buttons)
        for action in available:
            self._buttons.addWidget(
                button(
                    self._context.texts(action),
                    lambda action=action: self._actions.perform(action, *self._key),
                    "danger" if action == "stop" else "",
                    self._context.texts(f"tip.{action}"),
                )
            )

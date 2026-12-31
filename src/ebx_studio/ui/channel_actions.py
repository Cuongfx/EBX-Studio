"""What the buttons and the menu of a channel do."""

from dataclasses import replace

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QWidget

from ebx_studio.app.events import LinkState
from ebx_studio.core.blocks import PulseStep
from ebx_studio.core.cell_profile import cell_of_run
from ebx_studio.core.expand import expand
from ebx_studio.core.program import Program
from ebx_studio.core.protection import NO_CELL_V
from ebx_studio.core.recovery import CellCheck
from ebx_studio.core.run_types import END_PHASES, Phase
from ebx_studio.storage.assignments import Assignment
from ebx_studio.storage.run_names import run_name
from ebx_studio.ui.channel.goto_dialog import GotoDialog
from ebx_studio.ui.channel.run_editor import RunEditor
from ebx_studio.ui.channel_state import BUSY, ChannelState
from ebx_studio.ui.context import Context
from ebx_studio.ui.dashboard.start_dialog import StartDialog
from ebx_studio.ui.describe import next_index
from ebx_studio.ui.estimates import register_run
from ebx_studio.ui.export import export_with_dialog
from ebx_studio.ui.live_store import RunInfo
from ebx_studio.ui.widgets import ask, tell

_IN_A_STEP = (Phase.TURNING_ON, Phase.RUNNING, Phase.RESTING)


type Key = tuple[str, int]  # tester, channel


class ChannelActions(QObject):
    assign_requested = Signal(list)  # of keys
    detail_requested = Signal(str, int)
    history_requested = Signal(str, int)
    assigned = Signal(str, int)
    started = Signal()

    def __init__(self, context: Context, window: QWidget) -> None:
        super().__init__(window)
        self._context = context
        self._window = window

    # What is possible now

    def idle(self, tester: str, channel: int) -> bool:
        """No run is under way, whatever the state of the link and the cell."""
        sample = self._context.store.channel(tester, channel).sample
        return sample is None or sample.run is None or sample.run.phase in END_PHASES

    def can_start(self, tester: str, channel: int) -> bool:
        store = self._context.store
        sample = store.channel(tester, channel).sample
        return (
            sample is not None
            and store.link(tester) is LinkState.CONNECTED
            and self.idle(tester, channel)
            and sample.reading.voltage_v >= NO_CELL_V
        )

    def available(self, tester: str, channel: int) -> tuple[str, ...]:
        """Names of the actions that control the run, the main one first."""
        if self.idle(tester, channel):
            assigned = self._context.assignments.get(tester, channel) is not None
            if not self.can_start(tester, channel):
                return ("change", "clear") if assigned else ()
            return ("start", "change", "clear") if assigned else ("run",)
        state = self._context.store.state(tester, channel)
        if state is ChannelState.PAUSED:
            return ("resume", "edit_steps", "stop")
        if state not in BUSY:
            return ("stop",)
        phase = self._context.store.channel(tester, channel).sample.run.phase
        return ("pause", "skip", "goto", "stop") if phase in _IN_A_STEP else ("pause", "stop")

    def ready_to_start(self, keys: list[Key]) -> list[Assignment]:
        """For starting many at once. A channel with a fault has to be looked at
        and started by itself."""
        return [
            item
            for key in keys
            if (item := self._context.assignments.get(*key))
            and self.can_start(*key)
            and self._context.store.state(*key) is not ChannelState.FAULT
        ]

    def assigned_on(self, tester: str) -> list[Key]:
        return [(tester, item.channel) for item in self._context.assignments.of_tester(tester)]

    # Doing it

    def perform(self, action: str, tester: str, channel: int) -> None:
        match action:
            case "run" | "change":
                self.assign_requested.emit([(tester, channel)])
            case "clear":
                self.unassign(tester, channel)
            case "start":
                self.ask_start([self._context.assignments.get(tester, channel)])
            case "pause":
                self._request(tester, lambda loop: loop.runner(channel).pause())
            case "skip":
                self._skip(tester, channel)
            case "goto":
                self._goto(tester, channel)
            case "edit_steps":
                self._edit_steps(tester, channel)
            case "resume":
                self._resume(tester, channel)
            case "stop":
                t = self._context.texts
                question = t("stop.ask", channel=self._place(tester, channel))
                if ask(self._window, t, question, t("stop"), careful=True):
                    self._stop(tester, channel)

    def assign(self, assignments: list[Assignment]) -> None:
        self._context.assignments.save(assignments)
        for item in assignments:
            self.assigned.emit(item.tester, item.channel)

    def unassign(self, tester: str, channel: int) -> None:
        self._context.assignments.remove(tester, channel)
        self.assigned.emit(tester, channel)

    def start(self, item: Assignment, name: str = "", replace: bool = False) -> None:
        """Without asking; the caller has shown what will run. ``name`` is what the
        user wants it saved as, ``replace`` whether that deletes older data."""
        context = self._context
        saved_as = run_name(name or item.name, item.tester, item.channel)
        info = RunInfo(item.name, expand(item.program), item.limits, saved_as=saved_as)

        def begin() -> int:
            return context.session.start_run(
                item.tester,
                item.channel,
                item.name,
                info.program,
                item.limits,
                name,
                replace,
            )

        def begun(run_id: int) -> None:
            register_run(context, run_id, info)
            self.started.emit()

        context.background.run(begin, begun)

    def ask_start(self, items: list[Assignment]) -> None:
        """One question for all of them."""
        if not items:
            return
        dialog = StartDialog(self._context, items, self._window)
        if not dialog.exec():
            return
        if changed := [new for new, old in zip(dialog.items, items, strict=True) if new != old]:
            self.assign(changed)
        for item in dialog.items:
            if self.can_start(item.tester, item.channel):  # may have changed meanwhile
                self.start(item, dialog.name, dialog.replace)

    def perform_many(self, action: str, keys: list[Key]) -> None:
        if action == "stop":
            t = self._context.texts
            question = t("stop_many.ask", n=len(keys))
            if not ask(self._window, t, question, t("stop"), careful=True):
                return
        for key in keys:
            if action not in self.available(*key):  # it changed while the menu was open
                continue
            if action == "stop":
                self._stop(*key)
            else:
                self.perform(action, *key)

    def unassign_many(self, keys: list[Key]) -> None:
        for key in keys:
            self.unassign(*key)

    def export(self, tester: str, channel: int) -> None:
        run_id = self._context.store.channel(tester, channel).run_id
        if run_id is not None:
            export_with_dialog(self._context, self._window, [run_id])

    def _stop(self, tester: str, channel: int) -> None:
        self._request(tester, lambda loop: loop.runner(channel).stop())

    def _skip(self, tester: str, channel: int) -> None:
        """A Pulse is left as a whole; its segments mean nothing by themselves."""
        live = self._context.store.channel(tester, channel)
        if live.run is not None and live.sample is not None and live.sample.run is not None:
            program = live.run.program
            at = program.position(live.sample.run.step_index)
            if at.step < len(program.listed) and isinstance(program.listed[at.step], PulseStep):
                after = program.first_index(at.step + 1)
                self._request(tester, lambda loop: loop.runner(channel).jump_to(after))
                return
        self._request(tester, lambda loop: loop.runner(channel).skip_step())

    def _goto(self, tester: str, channel: int) -> None:
        live = self._context.store.channel(tester, channel)
        if live.run is None:
            return
        t, now = self._context.texts, live.sample.run.step_index
        dialog = GotoDialog(live.run.program, now, t, self._window)
        if dialog.exec() and dialog.target is not None:
            target = dialog.target
            self._request(tester, lambda loop: loop.runner(channel).jump_to(target))

    def _edit_steps(self, tester: str, channel: int) -> None:
        context, live = self._context, self._context.store.channel(tester, channel)
        if live.run is None or live.sample is None or live.sample.checkpoint is None:
            return
        info = live.run
        program = info.program
        index = next_index(program, live.sample.checkpoint)
        at = program.position(index).step - program.latest_start
        cell = cell_of_run(context.settings.current.cells, program, info.limits)
        editor = RunEditor(context, program, cell, at, self._window)
        if not editor.exec():
            return
        edit, untouched = editor.edit, editor.untouched

        def change() -> tuple[int, Program]:
            return context.session.change_run(
                tester, channel, edit.steps, edit.came_from, edit.resume_at
            )

        def changed(result: tuple[int, Program]) -> None:
            run_id, program = result
            register_run(context, run_id, replace(info, program=program))
            if editor.resume_now:
                self._resume(tester, channel)

        if not untouched:
            context.background.run(change, changed)
        elif editor.resume_now:
            self._resume(tester, channel)

    def _place(self, tester: str, channel: int) -> str:
        return f"{tester}, {self._context.texts('channel', n=channel + 1)}"

    def _request(self, tester: str, action: object) -> None:
        session = self._context.session
        self._context.background.run(lambda: session.request(tester, action))

    def _resume(self, tester: str, channel: int) -> None:
        """After a crash the cell may have been swapped, so it is checked first."""
        context = self._context
        saved = context.restored.get((tester, channel))
        if saved is None or saved.id != context.store.channel(tester, channel).run_id:
            context.restored.pop((tester, channel), None)  # that run was ended meanwhile
            context.background.run(lambda: context.session.resume(tester, channel))
            return

        def checked(result: CellCheck | None) -> None:
            t = context.texts
            if result is None:
                tell(self._window, t, t("state.disconnected"), warning=True)
            elif result is CellCheck.MISSING:
                tell(self._window, t, t("missing_cell"), warning=True)
            elif result is CellCheck.OK or ask(self._window, t, t("different_cell"), t("resume")):
                context.background.run(
                    lambda: context.session.resume(tester, channel),
                    lambda _: context.restored.pop((tester, channel), None),
                )

        context.background.run(lambda: context.session.check_cell(saved), checked)

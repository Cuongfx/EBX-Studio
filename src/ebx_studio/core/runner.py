"""Runs one program on one channel as a state machine.

It never touches the device: each reading goes in, and at most one action comes
out. Every way out of a running step passes through WAIT_OFF, which keeps asking
for a stop until the output is confirmed off.
"""

from dataclasses import replace
from enum import Enum, auto

from ebx_studio.core import output_check
from ebx_studio.core.conditions import EndCondition, first_met, reached_at
from ebx_studio.core.cursor import ProgramCursor
from ebx_studio.core.faults import Fault, FaultCode
from ebx_studio.core.meter import StepMeter
from ebx_studio.core.models import ChannelReading, Command
from ebx_studio.core.program import NeverFullStep, Program, RestStep
from ebx_studio.core.protection import ChannelLimits, ProtectionMonitor, Violation, check_step
from ebx_studio.core.recovery import unseen_output
from ebx_studio.core.revision import Revision
from ebx_studio.core.run_types import (
    END_PHASES,
    Action,
    Checkpoint,
    EndReason,
    Phase,
    RunStatus,
    StartAction,
    StepResult,
    StopAction,
    Update,
)
from ebx_studio.core.stop_retry import StopRetry

TURN_ON_TIMEOUT_S = 4.0  # measured 0.7 to 1.1 s
LONG_GAP_S = 5.0


class RunnerStateError(Exception):
    """The request makes no sense in the current phase."""


class _Next(Enum):
    """What to do once the output is off, besides entering a phase."""

    NEXT_STEP = auto()
    START_OUTPUT = auto()


class ChannelRunner:
    """The program must have passed ``validation.validate``."""

    def __init__(self, program: Program, limits: ChannelLimits) -> None:
        self._program = program
        self.limits = limits
        self._cursor = ProgramCursor(program)
        self._protection = ProtectionMonitor(limits)
        self._meter = StepMeter()
        self._phase = Phase.WAIT_OFF
        self._target: Phase | _Next = self._target_for_step()
        self._resume_target: Phase | _Next = self._target
        self._end_reason: EndReason | None = None
        self._goto: int | None = None
        self._fault: Fault | None = None
        self._last_at: float | None = None
        self._last_reading: ChannelReading | None = None
        self._last_on: ChannelReading | None = None
        self._start_sent_at = 0.0
        self._on_since: float | None = None  # the time up to here has been counted
        self._stop_sent_at: float | None = None
        self._current_watch = output_check.CurrentWatch()
        self._sag = output_check.LoadSag()
        self._resting_v = 0.0  # just before the output was switched on
        self._stop_retry = StopRetry()
        self._results: list[StepResult] = []
        self._new_faults: list[Fault] = []
        self._unrecovered: Checkpoint | None = None

    @classmethod
    def restored(
        cls, program: Program, limits: ChannelLimits, checkpoint: Checkpoint
    ) -> "ChannelRunner":
        """Continue an interrupted run. It starts paused and needs ``resume``."""
        runner = cls(program, limits)
        runner._cursor = ProgramCursor.at(
            program, checkpoint.step_index, checkpoint.completed_passes
        )
        runner._meter = StepMeter.resumed(
            checkpoint.elapsed_s, checkpoint.capacity_ah, checkpoint.energy_wh
        )
        runner._end_reason = checkpoint.step_ended
        runner._goto = checkpoint.goto
        runner._resume_target = (
            runner._target_for_step() if checkpoint.step_ended is None else _Next.NEXT_STEP
        )
        runner._target = runner._phase = Phase.PAUSED
        runner._unrecovered = checkpoint
        return runner

    # State

    @property
    def program(self) -> Program:
        return self._program

    @property
    def checkpoint(self) -> Checkpoint | None:
        """None before the first reading and once the program has finished."""
        reading = self._last_reading
        if reading is None or self._cursor.finished:
            return None
        if self._unrecovered is not None:
            return self._unrecovered
        progress = self._meter.progress
        return Checkpoint(
            step_index=self._cursor.index,
            completed_passes=self._cursor.completed_passes,
            elapsed_s=progress.elapsed_s,
            capacity_ah=progress.capacity_ah,
            energy_wh=progress.energy_wh,
            step_ended=self._end_reason,
            goto=self._goto,
            running=reading.running,
            current_abs_a=reading.current_abs_a,
            voltage_v=reading.voltage_v,
            counter_ah=reading.capacity_ah,
            counter_wh=reading.energy_wh,
        )

    @property
    def status(self) -> RunStatus:
        return RunStatus(
            phase=self._phase,
            step_index=self._cursor.index,
            completed_passes=self._cursor.completed_passes,
            progress=self._meter.progress,
            fault=self._fault,
        )

    @property
    def ended(self) -> bool:
        return self._phase in END_PHASES

    @property
    def command(self) -> Command | None:
        """The command of the current step, or None for a rest or at the end."""
        if self._cursor.finished or isinstance(self._cursor.step, RestStep | NeverFullStep):
            return None
        return self._program.command_for(self._cursor.step)

    @property
    def sample_every_s(self) -> float | None:
        """How often the current step wants a reading saved; None for all of them."""
        # The cursor never rests on a loop.
        if self._cursor.finished or isinstance(self._cursor.step, NeverFullStep):
            return None
        return self._cursor.step.sample_every_s

    @property
    def due_at(self) -> float | None:
        """When the step ends by its time, if nothing else happens before."""
        due = self._next_due()
        return due[0] if due else None

    # Requests

    def pause(self) -> None:
        if self.ended or self._ending or self._pausing:
            raise RunnerStateError(f"cannot pause in {self._phase}")
        if self._phase is Phase.WAIT_OFF:
            self._resume_target = self._target
        elif self._phase is Phase.RESTING:
            self._resume_target = Phase.RESTING
        else:
            self._resume_target = _Next.START_OUTPUT
        self._go_when_off(Phase.PAUSED)

    def resume(self) -> None:
        if self._phase is not Phase.PAUSED:
            raise RunnerStateError(f"cannot resume in {self._phase}")
        self._check_read()
        self._meter.restart_peak()
        self._go_when_off(self._resume_target)

    def skip_step(self) -> None:
        if self._phase not in (Phase.TURNING_ON, Phase.RUNNING, Phase.RESTING):
            raise RunnerStateError(f"cannot skip in {self._phase}")
        self._finish_step(EndReason.SKIPPED)

    def jump_to(self, index: int) -> None:
        """Leave the current step for any other, or the end. Loops keep the passes they counted.
        In a pause this only takes effect at ``resume``."""
        if self._phase is not Phase.PAUSED and self._phase not in (
            Phase.TURNING_ON,
            Phase.RUNNING,
            Phase.RESTING,
        ):
            raise RunnerStateError(f"cannot jump in {self._phase}")
        if not 0 <= index <= len(self._program.steps):
            raise ValueError(f"there is no step {index}")
        if self._phase is Phase.PAUSED:
            self._check_read()
            self._leave_at_resume(EndReason.SKIPPED, index)
            return
        self._finish_step(EndReason.SKIPPED, index)

    def change_program(self, revision: Revision, resume_at: int) -> None:
        """Only in a pause. The run goes on at ``resume_at``, a step of the new program. If that
        is the one it was in, its time and Ah are kept."""
        if self._phase is not Phase.PAUSED:
            raise RunnerStateError(f"cannot change the program in {self._phase}")
        self._check_read()
        program, index = revision.program, self._cursor.index
        if program.steps[: len(self._program.steps)] != self._program.steps:
            raise ValueError("not a revision of the program that runs")
        ahead = ProgramCursor.at(self._program, index, self._cursor.completed_passes)
        if self._end_reason is not None:
            ahead.advance(self._goto)
        moved = revision.moved
        passes = {moved[at]: n for at, n in ahead.completed_passes.items() if at in moved}
        stays_at = moved.get(index) if self._end_reason is None else None
        self._program = program
        if (
            stays_at is not None
            and program.position(stays_at).step == program.position(resume_at).step
        ):
            self._cursor = ProgramCursor.at(program, stays_at, passes)
            self._last_on = None
            self._resume_target = self._target_for_step()
            return
        passes = self._cursor.completed_passes | passes
        self._cursor = ProgramCursor.at(program, index, passes)
        self._leave_at_resume(EndReason.CHANGED, resume_at)

    def stop(self) -> None:
        if not self.ended and not self._ending:
            self._go_when_off(Phase.STOPPED)

    def fail(self, code: FaultCode) -> Fault | None:
        """Record a fault found outside the runner; None if it already has one."""
        if self.ended or self._fault is not None:
            return None
        self._add_fault(Violation(code, 0, 0))
        return self._new_faults.pop()

    def stop_not_sent(self) -> None:
        """The last stop did not get through; ask again at the next reading."""
        self._stop_retry.not_sent()
        if self._on_since is None:
            self._on_since = self._stop_sent_at

    def sending(self, action: Action, now: float) -> None:
        """The time of a step counts from its start command to its stop command. The
        current follows both about equally late, so this is how long it flows."""
        if isinstance(action, StartAction):
            self._start_sent_at = self._on_since = now
        elif self._on_since is not None:
            self._count_time(now)
            self._on_since, self._stop_sent_at = None, now

    def finish_due(self, now: float) -> Action | None:
        """End a step whose time is up, without waiting for the next reading."""
        due = self._next_due()
        if due is None or now < due[0]:
            return None
        self._finish_step(EndReason.CONDITION, due[1].goto)
        return self._ask_stop(now)

    # Readings

    def update(
        self,
        now: float,
        reading: ChannelReading,
        confirmed_off: bool,
        start_allowed: bool = True,
        gap_code: FaultCode = FaultCode.LINK_LOST,
    ) -> Update:
        """``confirmed_off`` is stricter than one reading of 0 A, see TesterClient."""
        dt_s = 0.0 if self._last_at is None else now - self._last_at
        self._last_at = now
        self._last_reading = reading
        self._measure(now, dt_s, reading)
        action = self._step(now, dt_s, reading, confirmed_off, start_allowed, gap_code)
        update = Update(action, tuple(self._results), tuple(self._new_faults))
        self._results.clear()
        self._new_faults.clear()
        return update

    def _step(
        self,
        now: float,
        dt_s: float,
        reading: ChannelReading,
        confirmed_off: bool,
        start_allowed: bool,
        gap_code: FaultCode,
    ) -> Action | None:
        if self.ended or self._phase is Phase.PAUSED:
            if not reading.output_off:
                return self._ask_stop(now)
            self._recover(reading)
            return None
        if not self._ending and (violation := self._protection.check(reading)):
            self._add_fault(violation)
        long_gap = dt_s > LONG_GAP_S
        match self._phase:
            case Phase.TURNING_ON:
                self._turning_on(now, reading, gap_code if long_gap else None)
            case Phase.RUNNING:
                self._running(now, reading, gap_code if long_gap else None)
            case Phase.RESTING:
                self._resting(reading)
        if self._phase is not Phase.WAIT_OFF:
            return None
        if not confirmed_off:
            return self._ask_stop(now)
        return self._output_is_off(now, reading, start_allowed)

    def _turning_on(self, now: float, reading: ChannelReading, gap: FaultCode | None) -> None:
        if reading.current_abs_a > 0:
            self._phase = Phase.RUNNING
            self._last_on = reading
            self._sag.measured(self._active_command, self._resting_v, reading)
            self._current_watch = output_check.CurrentWatch()
        elif gap is not None:
            self._add_fault(Violation(gap, 0, 0))
        elif now - self._start_sent_at >= TURN_ON_TIMEOUT_S:
            # A nearly full or empty cell may hit its cutoff before a reading shows it.
            command = self._active_command
            if output_check.reached_cutoff(command, reading) or self._sag.hides_cutoff(
                command, reading
            ):
                self._finish_step(EndReason.CUTOFF, self._cursor.step.goto_at_cutoff)
            else:
                self._add_fault(Violation(FaultCode.NO_CURRENT, 0, command.current_a))

    def _running(self, now: float, reading: ChannelReading, gap: FaultCode | None) -> None:
        command = self._active_command
        if reading.output_off:
            last_on = self._last_on or reading
            if gap is not None:
                self._add_fault(Violation(gap, 0, 0))
            elif output_check.reached_cutoff(command, last_on):
                self._finish_step(EndReason.CUTOFF, self._cursor.step.goto_at_cutoff)
            else:
                limit_v = output_check.cutoff_voltage(command)
                self._add_fault(Violation(FaultCode.STOPPED_EARLY, last_on.voltage_v, limit_v))
            return
        # With the flag already clear the output is collapsing: not how the step ended.
        if reading.running and reading.current_abs_a > 0:
            self._last_on = reading
            self._sag.measured(command, self._resting_v, reading)
        progress = self._meter.progress
        step = self._cursor.step
        if violation := check_step(step.limits, progress):
            self._add_fault(violation)
        elif output_check.reached_ceiling(step, reading):
            self._finish_step(EndReason.CUTOFF, step.goto_at_cutoff)
        elif condition := first_met(step.end_when, progress):
            self._finish_step(EndReason.CONDITION, condition.goto)
        elif reading.running and self._current_watch.is_wrong(now, command, reading):
            self._add_fault(
                Violation(FaultCode.CURRENT_MISMATCH, reading.current_abs_a, command.current_a)
            )

    def _resting(self, reading: ChannelReading) -> None:
        if not reading.output_off:
            self._add_fault(Violation(FaultCode.CURRENT_MISMATCH, reading.current_abs_a, 0))
        elif self._meter.progress.elapsed_s >= self._cursor.step.duration_s:
            self._finish_step(EndReason.REST_DONE)

    # Leaving and entering steps

    def _output_is_off(
        self, now: float, reading: ChannelReading, start_allowed: bool
    ) -> Action | None:
        self._stop_retry.reset()
        self._on_since = self._stop_sent_at = None
        if self._target is _Next.NEXT_STEP:
            self._enter_next_step(reading)
        if self._target is _Next.START_OUTPUT:
            command = self._active_command
            if output_check.already_at_cutoff(command, reading):
                self._finish_step(EndReason.ALREADY_AT_CUTOFF, self._cursor.step.goto_at_cutoff)
                return None
            if not start_allowed:
                return None
            self._phase = Phase.TURNING_ON
            self._start_sent_at = now
            self._resting_v = reading.voltage_v
            self._last_on = None
            return StartAction(command)
        if isinstance(self._target, Phase):
            self._phase = self._target
        return None

    def _enter_next_step(self, reading: ChannelReading) -> None:
        if self._end_reason is not None:
            progress = self._meter.progress
            if self._last_on is not None:
                # Under load: the voltage springs back as soon as the output is off.
                progress = replace(
                    progress,
                    voltage_v=self._last_on.voltage_v,
                    current_abs_a=self._last_on.current_abs_a,
                )
            self._results.append(
                StepResult(
                    self._cursor.index,
                    self._cursor.completed_passes,
                    self._end_reason,
                    progress,
                )
            )
        self._end_reason = None
        self._last_on = None
        self._cursor.advance(self._goto)
        self._goto = None
        if not self._cursor.finished:
            self._meter = StepMeter()
            self._meter.add(0.0, reading)
        self._target = self._target_for_step()
        if not self._cursor.finished and isinstance(self._cursor.step, NeverFullStep):
            charged_ah = self._cursor.step.charged_ah
            self._add_fault(Violation(FaultCode.NEVER_FULL, charged_ah, charged_ah))

    def _target_for_step(self) -> Phase | _Next:
        if self._cursor.finished:
            return Phase.FINISHED
        if isinstance(self._cursor.step, RestStep):
            return Phase.RESTING
        return _Next.START_OUTPUT

    def _finish_step(self, reason: EndReason, goto: int | None = None) -> None:
        self._end_reason = reason
        self._goto = goto
        self._go_when_off(_Next.NEXT_STEP)

    def _go_when_off(self, target: Phase | _Next) -> None:
        self._target = target
        self._phase = Phase.WAIT_OFF

    def _ask_stop(self, now: float) -> Action | None:
        if not self._stop_retry.due(now):
            return None
        if self._stop_retry.just_exhausted:
            self._add_fault(Violation(FaultCode.STOP_FAILED, 0, 0))
        return StopAction()

    def _add_fault(self, violation: Violation) -> None:
        """The first fault is the cause; STOP_FAILED replaces it as more urgent."""
        fault = Fault(
            violation.code,
            None if self._cursor.finished else self._cursor.index,
            self._last_reading,
            violation.actual,
            violation.limit,
        )
        self._new_faults.append(fault)
        if self._fault is None or violation.code is FaultCode.STOP_FAILED:
            self._fault = fault
        self._go_when_off(Phase.FAULT)

    def _recover(self, reading: ChannelReading) -> None:
        """Once the output is off, its counters are final and can be read."""
        if self._unrecovered is not None:
            self._meter.add_unseen(*unseen_output(self._unrecovered, reading))
            self._unrecovered = None

    # Helpers

    def _check_read(self) -> None:
        if self._unrecovered is not None:
            raise RunnerStateError("the channel has not been read since the interruption")

    def _leave_at_resume(self, reason: EndReason, goto: int) -> None:
        self._end_reason = self._end_reason or reason
        self._goto = goto
        self._resume_target = _Next.NEXT_STEP

    @property
    def _ending(self) -> bool:
        return self._phase is Phase.WAIT_OFF and self._target in END_PHASES

    @property
    def _pausing(self) -> bool:
        return self._phase is Phase.PAUSED or (
            self._phase is Phase.WAIT_OFF and self._target is Phase.PAUSED
        )

    @property
    def _active_command(self) -> Command:
        command = self.command
        if command is None:
            raise RunnerStateError("the current step has no output")
        return command

    def _measure(self, now: float, dt_s: float, reading: ChannelReading) -> None:
        if self.ended or self._phase is Phase.PAUSED:
            return
        # The tail read while switching off still belongs to the step.
        self._meter.add(dt_s, reading)
        if self._phase is Phase.RESTING:
            self._meter.add_time(dt_s)
        self._count_time(now)
        if self._phase is Phase.RUNNING and reading.output_off:
            self._on_since = None  # the tester stopped by itself

    def _count_time(self, now: float) -> None:
        if self._on_since is not None:
            self._meter.add_time(now - self._on_since)
            self._on_since = now

    def _next_due(self) -> tuple[float, EndCondition] | None:
        if self._phase is not Phase.RUNNING or self._on_since is None:
            return None
        progress = self._meter.progress
        waits = [
            (self._on_since + at_s - progress.elapsed_s, condition)
            for condition in self._cursor.step.end_when
            if (at_s := reached_at(condition, progress)) is not None
        ]
        return min(waits, key=lambda wait: wait[0], default=None)

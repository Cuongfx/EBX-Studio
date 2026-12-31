"""A test program: a list of steps of any length."""

from dataclasses import dataclass

from ebx_studio.core.blocks import Block
from ebx_studio.core.c_rate import CurrentSetting, to_amps
from ebx_studio.core.conditions import EndCondition
from ebx_studio.core.models import ChargeCommand, Command, DischargeCommand


@dataclass(frozen=True)
class StepLimits:
    """Exceeding these is a fault, unlike an end condition."""

    max_duration_s: float | None = None
    max_capacity_ah: float | None = None


@dataclass(frozen=True)
class ChargeStep:
    """CC-CV, or only CC: then it ends at ``ceiling_v`` and has no use for ``cutoff``."""

    current: CurrentSetting
    ceiling_v: float
    cutoff: CurrentSetting
    end_when: tuple[EndCondition, ...] = ()
    limits: StepLimits = StepLimits()
    goto_at_cutoff: int | None = None  # None is the next step
    sample_every_s: float | None = None  # None saves every reading
    constant_voltage: bool = True


@dataclass(frozen=True)
class DischargeStep:
    current: CurrentSetting
    cutoff_v: float
    end_when: tuple[EndCondition, ...] = ()
    limits: StepLimits = StepLimits()
    goto_at_cutoff: int | None = None  # None is the next step
    sample_every_s: float | None = None  # None saves every reading


@dataclass(frozen=True)
class RestStep:
    duration_s: float
    sample_every_s: float | None = None


@dataclass(frozen=True)
class LoopStep:
    """Go back to ``back_to`` until the steps in between have run ``count`` times.

    A loop placed inside another starts over on each outer pass.
    """

    back_to: int
    count: int


@dataclass(frozen=True)
class NeverFullStep:
    """Only in an expanded program: reaching it is a fault. It stands after a loop
    that a healthy cell leaves long before."""

    charged_ah: float


type ActiveStep = ChargeStep | DischargeStep
type Step = ActiveStep | RestStep | LoopStep | NeverFullStep | Block

# The tester only knows CC-CV; in CC the PC stops it before the current falls this far.
CC_CUTOFF_RATIO = 0.05
SMALLEST_CUTOFF_A = 0.01


@dataclass(frozen=True)
class Position:
    """Where a step that runs belongs in the program as written."""

    step: int
    part: int  # from 1
    parts: int


@dataclass(frozen=True)
class Program:
    steps: tuple[Step, ...]
    cell_capacity_ah: float | None = None
    # Only after ``expand``: the steps as written, and which of them each step is from.
    written: tuple[Step, ...] = ()
    origins: tuple[int, ...] = ()
    # Only of a run that was edited while paused, see ``revision``: where in ``listed`` each
    # version begins. The last one runs; the others tell what the earlier data belongs to.
    revisions: tuple[int, ...] = ()

    @property
    def latest_start(self) -> int:
        return self.revisions[-1] if self.revisions else 0

    @property
    def latest(self) -> tuple[Step, ...]:
        """The steps as they are now."""
        return self.listed[self.latest_start :]

    def number(self, listed: int) -> int:
        """The number the user knows a listed step by."""
        return listed - max((at for at in self.revisions if at <= listed), default=0) + 1

    def version_length(self, listed: int) -> int:
        """How many steps the version of a listed step has."""
        ends = min((at for at in self.revisions if at > listed), default=len(self.listed))
        return ends - (listed - self.number(listed) + 1)

    @property
    def listed(self) -> tuple[Step, ...]:
        """The steps to show, each block as one."""
        return self.written or self.steps

    def position(self, index: int) -> Position:
        if not self.origins:
            return Position(index, 1, 1)
        if index >= len(self.origins):
            return Position(len(self.written), 1, 1)
        step = self.origins[index]
        first = self.origins.index(step)
        inside = [
            not isinstance(part, LoopStep | NeverFullStep)
            for part in self.steps[first : first + self.origins.count(step)]
        ]
        return Position(step, max(1, sum(inside[: index - first + 1])), max(1, sum(inside)))

    def first_index(self, listed: int) -> int:
        """The first step to run of a listed one; one past the last is the end."""
        if not self.origins:
            return listed
        return self.origins.index(listed) if listed < len(self.written) else len(self.steps)

    def command_for(self, step: ActiveStep) -> Command:
        current_a = to_amps(step.current, self.cell_capacity_ah)
        if isinstance(step, ChargeStep):
            if step.constant_voltage:
                cutoff_a = to_amps(step.cutoff, self.cell_capacity_ah)
            else:
                cutoff_a = max(SMALLEST_CUTOFF_A, round(current_a * CC_CUTOFF_RATIO, 3))
            return ChargeCommand(current_a, step.ceiling_v, cutoff_a)
        return DischargeCommand(current_a, step.cutoff_v)

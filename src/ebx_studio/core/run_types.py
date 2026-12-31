"""What a channel runner reports and asks for."""

from dataclasses import dataclass
from enum import Enum

from ebx_studio.core.conditions import StepProgress
from ebx_studio.core.faults import Fault
from ebx_studio.core.models import Command


class Phase(Enum):
    WAIT_OFF = "wait_off"  # between two outputs, or on the way to an end phase
    TURNING_ON = "turning_on"
    RUNNING = "running"
    RESTING = "resting"
    PAUSED = "paused"
    FINISHED = "finished"
    STOPPED = "stopped"
    FAULT = "fault"


END_PHASES = frozenset({Phase.FINISHED, Phase.STOPPED, Phase.FAULT})


class EndReason(Enum):
    CUTOFF = "cutoff"
    CONDITION = "condition"
    REST_DONE = "rest_done"
    ALREADY_AT_CUTOFF = "already_at_cutoff"
    SKIPPED = "skipped"
    CHANGED = "changed"  # left when the program was edited during a pause


@dataclass(frozen=True)
class StepResult:
    step_index: int
    completed_passes: dict[int, int]
    reason: EndReason
    progress: StepProgress


@dataclass(frozen=True)
class StartAction:
    command: Command


@dataclass(frozen=True)
class StopAction:
    pass


type Action = StartAction | StopAction


@dataclass(frozen=True)
class Update:
    """Outcome of one reading: at most one action, plus news worth recording."""

    action: Action | None = None
    results: tuple[StepResult, ...] = ()
    faults: tuple[Fault, ...] = ()


@dataclass(frozen=True)
class Checkpoint:
    """Enough to continue a run in a new process."""

    step_index: int
    completed_passes: dict[int, int]
    elapsed_s: float
    capacity_ah: float
    energy_wh: float
    step_ended: EndReason | None  # set when only moving on is left
    goto: int | None
    # Last reading, to recover what the tester did after the app died.
    running: bool
    current_abs_a: float
    voltage_v: float
    counter_ah: float
    counter_wh: float


@dataclass(frozen=True)
class RunStatus:
    phase: Phase
    step_index: int
    completed_passes: dict[int, int]
    progress: StepProgress
    fault: Fault | None

"""What a tester reports to the rest of the app."""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from ebx_studio.core.faults import Fault
from ebx_studio.core.models import ChannelReading
from ebx_studio.core.run_types import Checkpoint, RunStatus, StepResult


class LinkState(Enum):
    CONNECTED = "connected"
    LOST = "lost"
    BAD_DATA = "bad_data"
    WRONG_DEVICE = "wrong_device"


@dataclass(frozen=True)
class LinkChanged:
    at: datetime
    state: LinkState
    detail: str = ""


@dataclass(frozen=True)
class ChannelSampled:
    at: datetime
    channel: int
    reading: ChannelReading
    run_id: int | None = None
    run: RunStatus | None = None
    checkpoint: Checkpoint | None = None
    sample_every_s: float | None = None  # what the step asks to be saved


@dataclass(frozen=True)
class StepFinished:
    at: datetime
    channel: int
    run_id: int | None
    result: StepResult


@dataclass(frozen=True)
class ChannelFaulted:
    at: datetime
    channel: int
    run_id: int | None
    fault: Fault


@dataclass(frozen=True)
class OrphanStopped:
    """A channel was on although this app had not started it."""

    at: datetime
    channel: int


type Event = LinkChanged | ChannelSampled | StepFinished | ChannelFaulted | OrphanStopped

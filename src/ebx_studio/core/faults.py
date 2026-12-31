"""Fault codes. The wording shown to the user lives in ``ui/i18n``."""

from dataclasses import dataclass
from enum import Enum

from ebx_studio.core.models import ChannelReading


class FaultCode(Enum):
    LINK_LOST = "link_lost"
    BAD_DATA = "bad_data"
    CELL_MISSING = "cell_missing"
    OVER_VOLTAGE = "over_voltage"
    UNDER_VOLTAGE = "under_voltage"
    OVER_CURRENT = "over_current"
    OVER_CAPACITY = "over_capacity"
    OVER_TIME = "over_time"
    CURRENT_MISMATCH = "current_mismatch"
    NO_CURRENT = "no_current"
    STOPPED_EARLY = "stopped_early"
    COMMAND_REJECTED = "command_rejected"
    NEVER_FULL = "never_full"
    STOP_FAILED = "stop_failed"
    INTERNAL_ERROR = "internal_error"


@dataclass(frozen=True)
class Fault:
    """``actual`` and ``limit`` are in the unit natural to the code."""

    code: FaultCode
    step_index: int | None = None
    reading: ChannelReading | None = None
    actual: float | None = None
    limit: float | None = None

"""Judge whether a channel's output is what the command asked for."""

from ebx_studio.core.models import ChannelReading, ChargeCommand, Command
from ebx_studio.core.program import ActiveStep, ChargeStep

CURRENT_TOLERANCE_A = 0.03
CURRENT_TOLERANCE_RATIO = 0.05
MISMATCH_TIME_S = 3.0
# Readings are up to about 1 s old, so the last one may be short of the cutoff.
CUTOFF_TOLERANCE_V = 0.10
CV_TOLERANCE_V = 0.05
REACHED_V = 0.01


class CurrentWatch:
    """Reports a current that stays wrong; one odd reading is ignored."""

    def __init__(self) -> None:
        self._wrong_since: float | None = None

    def is_wrong(self, now: float, command: Command, reading: ChannelReading) -> bool:
        if current_matches(command, reading):
            self._wrong_since = None
            return False
        if self._wrong_since is None:
            self._wrong_since = now
        return now - self._wrong_since >= MISMATCH_TIME_S


def current_matches(command: Command, reading: ChannelReading) -> bool:
    tolerance_a = max(CURRENT_TOLERANCE_A, command.current_a * CURRENT_TOLERANCE_RATIO)
    error_a = reading.current_abs_a - command.current_a
    if error_a > tolerance_a:
        return False
    # Near the ceiling the charge current is meant to taper.
    return error_a >= -tolerance_a or _near_ceiling(command, reading)


def reached_cutoff(command: Command, last_on: ChannelReading) -> bool:
    """Whether the tester had reason to stop by itself after ``last_on``."""
    if isinstance(command, ChargeCommand):
        tolerance_a = max(CURRENT_TOLERANCE_A, command.current_a * CURRENT_TOLERANCE_RATIO)
        tapered = last_on.current_abs_a <= command.cutoff_a + tolerance_a
        return tapered and _near_ceiling(command, last_on)
    return last_on.voltage_v <= command.cutoff_v + CUTOFF_TOLERANCE_V


def reached_ceiling(step: ActiveStep, reading: ChannelReading) -> bool:
    """The end of a charge without CV. The tester holds the voltage instead of
    passing it, so waiting for the exact value might never end."""
    return (
        isinstance(step, ChargeStep)
        and not step.constant_voltage
        and reading.voltage_v >= step.ceiling_v - REACHED_V
    )


def already_at_cutoff(command: Command, resting: ChannelReading) -> bool:
    if isinstance(command, ChargeCommand):
        return resting.voltage_v >= command.ceiling_v
    return resting.voltage_v <= command.cutoff_v


def cutoff_voltage(command: Command) -> float:
    return command.ceiling_v if isinstance(command, ChargeCommand) else command.cutoff_v


def _near_ceiling(command: Command, reading: ChannelReading) -> bool:
    return (
        isinstance(command, ChargeCommand)
        and reading.voltage_v >= command.ceiling_v - CV_TOLERANCE_V
    )

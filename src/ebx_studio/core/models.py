"""Domain types shared by every layer."""

from dataclasses import dataclass
from enum import Enum


class Mode(Enum):
    """What a channel is asked to do."""

    DISCHARGE_CC = "discharge_cc"
    CHARGE_CC_CV = "charge_cc_cv"


@dataclass(frozen=True)
class DischargeCommand:
    """Constant-current discharge; the tester stops at ``cutoff_v`` by itself."""

    current_a: float
    cutoff_v: float
    mode: Mode = Mode.DISCHARGE_CC


@dataclass(frozen=True)
class ChargeCommand:
    """CC-CV charge; the tester stops when the current falls to ``cutoff_a``."""

    current_a: float
    ceiling_v: float
    cutoff_a: float
    mode: Mode = Mode.CHARGE_CC_CV


type Command = DischargeCommand | ChargeCommand


@dataclass(frozen=True)
class ChannelReading:
    """One reading of one channel.

    The tester reports current without a sign, so the direction comes from the
    command that was sent. ``mode`` is None when that is not known, for example
    right after reconnecting to a channel that is already running.
    """

    running: bool
    current_abs_a: float
    voltage_v: float
    capacity_ah: float
    energy_wh: float
    mode: Mode | None = None

    @property
    def output_off(self) -> bool:
        """The run flag clears before the current does, so both are needed."""
        return not self.running and self.current_abs_a == 0

    @property
    def current_a(self) -> float | None:
        """Charge positive, discharge negative; None if the direction is unknown."""
        if self.current_abs_a == 0:
            return 0.0
        if self.mode is None:
            return None
        return self.current_abs_a if self.mode is Mode.CHARGE_CC_CV else -self.current_abs_a


@dataclass(frozen=True)
class HardwareLimits:
    """What a tester model can do, without how it is told to."""

    min_current_a: float
    max_current_a: float
    max_voltage_v: float

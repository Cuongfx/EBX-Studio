"""Safety limits that turn a running channel into a fault."""

from dataclasses import dataclass

from ebx_studio.core.conditions import StepProgress
from ebx_studio.core.faults import FaultCode
from ebx_studio.core.models import ChannelReading, Mode
from ebx_studio.core.program import StepLimits

NO_CELL_V = 0.5
# Small excursions are normal as the tester cuts off, so they must repeat.
VOLTAGE_NOISE_V = 0.01
VOLTAGE_TRIP_NOW_V = 0.05
REPEATS_TO_TRIP = 2
CURRENT_NOISE_A = 0.03
CURRENT_NOISE_RATIO = 0.02


@dataclass(frozen=True)
class ChannelLimits:
    """Mandatory for every run."""

    min_voltage_v: float
    max_voltage_v: float
    max_current_a: float  # while discharging, and charging if that has no own limit
    max_charge_a: float | None = None

    @property
    def discharge_a(self) -> float:
        return self.max_current_a

    @property
    def charge_a(self) -> float:
        return self.max_current_a if self.max_charge_a is None else self.max_charge_a

    def current_a(self, mode: Mode | None) -> float:
        """An unknown direction gets the higher one, so that it is no false alarm."""
        match mode:
            case Mode.CHARGE_CC_CV:
                return self.charge_a
            case Mode.DISCHARGE_CC:
                return self.discharge_a
            case _:
                return max(self.charge_a, self.discharge_a)


@dataclass(frozen=True)
class Violation:
    code: FaultCode
    actual: float
    limit: float


class ProtectionMonitor:
    def __init__(self, limits: ChannelLimits) -> None:
        self._limits = limits
        self._voltage_repeats = 0

    def check(self, reading: ChannelReading) -> Violation | None:
        limits = self._limits
        if reading.voltage_v < NO_CELL_V:
            return Violation(FaultCode.CELL_MISSING, reading.voltage_v, NO_CELL_V)
        limit_a = limits.current_a(reading.mode)
        allowed_a = limit_a * (1 + CURRENT_NOISE_RATIO) + CURRENT_NOISE_A
        if reading.current_abs_a > allowed_a:
            return Violation(FaultCode.OVER_CURRENT, reading.current_abs_a, limit_a)
        return self._check_voltage(reading.voltage_v)

    def _check_voltage(self, voltage_v: float) -> Violation | None:
        above = voltage_v - self._limits.max_voltage_v
        below = self._limits.min_voltage_v - voltage_v
        excess = max(above, below)
        self._voltage_repeats = self._voltage_repeats + 1 if excess > VOLTAGE_NOISE_V else 0
        if excess <= VOLTAGE_TRIP_NOW_V and self._voltage_repeats < REPEATS_TO_TRIP:
            return None
        if above > below:
            return Violation(FaultCode.OVER_VOLTAGE, voltage_v, self._limits.max_voltage_v)
        return Violation(FaultCode.UNDER_VOLTAGE, voltage_v, self._limits.min_voltage_v)


def check_step(limits: StepLimits, progress: StepProgress) -> Violation | None:
    if limits.max_duration_s is not None and progress.elapsed_s > limits.max_duration_s:
        return Violation(FaultCode.OVER_TIME, progress.elapsed_s, limits.max_duration_s)
    if limits.max_capacity_ah is not None and progress.capacity_ah > limits.max_capacity_ah:
        return Violation(FaultCode.OVER_CAPACITY, progress.capacity_ah, limits.max_capacity_ah)
    return None

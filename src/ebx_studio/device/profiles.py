"""Limits, scales and timing of each supported tester model."""

from dataclasses import dataclass

from ebx_studio.core.models import HardwareLimits


@dataclass(frozen=True)
class CounterRange:
    """Capacity/energy words at or above ``base`` use a coarser unit."""

    base: int
    unit: float


@dataclass(frozen=True)
class DeviceProfile:
    name: str
    type_code: int
    channel_count: int

    max_current_a: float
    max_voltage_v: float

    # The tester uses different scales for what it is told and what it reports.
    set_steps_per_unit: int
    read_unit: float
    counter_ranges: tuple[CounterRange, ...]  # highest base first

    # Readings lag the command; before this, "off" may only mean "not on yet".
    start_settle_s: float
    # The tester stops by itself after about this long without any request.
    silence_stop_s: float

    @property
    def hardware_limits(self) -> HardwareLimits:
        step_a = 1 / self.set_steps_per_unit
        return HardwareLimits(step_a, self.max_current_a, self.max_voltage_v)


EBC_X0510A = DeviceProfile(
    name="EBC-X0510A",
    type_code=0x18,
    channel_count=8,
    max_current_a=10.0,
    max_voltage_v=4.55,
    set_steps_per_unit=100,
    read_unit=0.001,
    # The two coarser ranges come from the old program, not yet seen on hardware.
    counter_ranges=(
        CounterRange(0xD000, 0.1),
        CounterRange(0x8000, 0.01),
        CounterRange(0, 0.001),
    ),
    start_settle_s=1.5,
    silence_stop_s=30.0,
)

PROFILES_BY_TYPE = {p.type_code: p for p in (EBC_X0510A,)}

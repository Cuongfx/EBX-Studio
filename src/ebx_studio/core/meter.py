"""Adds up time, capacity and energy of one step."""

from ebx_studio.core.conditions import StepProgress
from ebx_studio.core.models import ChannelReading

MAX_INTEGRATION_GAP_S = 2.0


class StepMeter:
    """Integrates on the PC for finer steps than the tester's 1 mAh. After a gap
    in the readings the tester's own counters are used instead."""

    def __init__(self) -> None:
        self._elapsed_s = 0.0
        self._capacity_ah = 0.0
        self._energy_wh = 0.0
        self._peak_v = 0.0
        self._last: ChannelReading | None = None

    @classmethod
    def resumed(cls, elapsed_s: float, capacity_ah: float, energy_wh: float) -> "StepMeter":
        meter = cls()
        meter.add_unseen(elapsed_s, capacity_ah, energy_wh)
        return meter

    def add_unseen(self, elapsed_s: float, capacity_ah: float, energy_wh: float) -> None:
        """Add what happened while nobody was reading."""
        self._elapsed_s += elapsed_s
        self._capacity_ah += capacity_ah
        self._energy_wh += energy_wh

    def add_time(self, seconds: float) -> None:
        self._elapsed_s += seconds

    def add(self, dt_s: float, reading: ChannelReading) -> None:
        """Capacity and energy since the reading before."""
        last = self._last
        if last is not None:
            if dt_s <= MAX_INTEGRATION_GAP_S:
                hours = dt_s / 3600
                self._capacity_ah += (last.current_abs_a + reading.current_abs_a) / 2 * hours
                self._energy_wh += (_power_w(last) + _power_w(reading)) / 2 * hours
            else:
                self._capacity_ah += _counter_growth(last.capacity_ah, reading.capacity_ah)
                self._energy_wh += _counter_growth(last.energy_wh, reading.energy_wh)
        self._peak_v = max(self._peak_v, reading.voltage_v)
        self._last = reading

    def restart_peak(self) -> None:
        """After a pause the voltage starts from a different level."""
        self._peak_v = 0.0

    @property
    def progress(self) -> StepProgress:
        last = self._last
        if last is None:
            return StepProgress(self._elapsed_s, self._capacity_ah, self._energy_wh)
        return StepProgress(
            elapsed_s=self._elapsed_s,
            capacity_ah=self._capacity_ah,
            energy_wh=self._energy_wh,
            voltage_v=last.voltage_v,
            current_abs_a=last.current_abs_a,
            drop_from_peak_v=max(0.0, self._peak_v - last.voltage_v),
        )


def _power_w(reading: ChannelReading) -> float:
    return reading.current_abs_a * reading.voltage_v


def _counter_growth(before: float, after: float) -> float:
    """The tester clears its counters on every start."""
    return after - before if after >= before else after

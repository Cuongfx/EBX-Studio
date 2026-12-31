"""A simple LiFePO4 cell for the simulator: open-circuit voltage plus resistance."""

from bisect import bisect_right
from dataclasses import dataclass

# (state of charge, open-circuit volts); an approximate shape, not a datasheet curve.
_OCV_CURVE = (
    (0.0, 2.00),
    (0.05, 2.90),
    (0.10, 3.15),
    (0.30, 3.24),
    (0.70, 3.30),
    (0.95, 3.36),
    (1.0, 3.60),
    (1.1, 4.60),
)


@dataclass
class SimCell:
    capacity_ah: float = 4.0
    soc: float = 0.30
    resistance_ohm: float = 0.045  # fits the sag seen at 0.5 A and 1 A on the real cell

    @property
    def open_circuit_v(self) -> float:
        points = [p[0] for p in _OCV_CURVE]
        index = min(max(bisect_right(points, self.soc), 1), len(points) - 1)
        (x0, y0), (x1, y1) = _OCV_CURVE[index - 1], _OCV_CURVE[index]
        return max(0.0, y0 + (y1 - y0) * (self.soc - x0) / (x1 - x0))

    def voltage_v(self, current_a: float) -> float:
        """Terminal voltage; charge current is positive."""
        return max(0.0, self.open_circuit_v + current_a * self.resistance_ohm)

    def pass_charge(self, amp_hours: float) -> None:
        self.soc += amp_hours / self.capacity_ah

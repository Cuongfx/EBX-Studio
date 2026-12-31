"""Conditions that end a step before the tester's own cutoff."""

from dataclasses import dataclass, replace
from enum import Enum


class Quantity(Enum):
    VOLTAGE_V = "voltage_v"
    CURRENT_ABS_A = "current_abs_a"
    ELAPSED_S = "elapsed_s"
    CAPACITY_AH = "capacity_ah"
    ENERGY_WH = "energy_wh"
    DROP_FROM_PEAK_V = "drop_from_peak_v"  # the "minus delta V" of nickel cells


class Comparison(Enum):
    AT_LEAST = ">="
    AT_MOST = "<="


@dataclass(frozen=True)
class StepProgress:
    """Totals since the step began; pauses are not counted."""

    elapsed_s: float = 0.0
    capacity_ah: float = 0.0
    energy_wh: float = 0.0
    voltage_v: float = 0.0
    current_abs_a: float = 0.0
    drop_from_peak_v: float = 0.0


@dataclass(frozen=True)
class Criterion:
    quantity: Quantity
    comparison: Comparison
    value: float

    def holds(self, progress: StepProgress) -> bool:
        actual: float = getattr(progress, self.quantity.value)
        if self.comparison is Comparison.AT_LEAST:
            return actual >= self.value
        return actual <= self.value


@dataclass(frozen=True)
class EndCondition:
    """Met when every criterion holds. ``goto`` is a step index; None is the next step."""

    criteria: tuple[Criterion, ...]
    goto: int | None = None

    def met(self, progress: StepProgress) -> bool:
        return all(c.holds(progress) for c in self.criteria)


def first_met(conditions: tuple[EndCondition, ...], progress: StepProgress) -> EndCondition | None:
    return next((c for c in conditions if c.met(progress)), None)


def reached_at(condition: EndCondition, progress: StepProgress) -> float | None:
    """The step time at which it is met if only time goes on; None if that is not enough."""
    times = [
        c.value
        for c in condition.criteria
        if c.quantity is Quantity.ELAPSED_S and c.comparison is Comparison.AT_LEAST
    ]
    if not times:
        return None
    at_s = max(progress.elapsed_s, *times)
    return at_s if condition.met(replace(progress, elapsed_s=at_s)) else None

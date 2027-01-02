"""What happened between two readings of a run."""

from dataclasses import dataclass

import numpy as np

from ebx_studio.analysis.run_curve import RunCurve


@dataclass(frozen=True)
class Spread:
    lowest: float
    highest: float
    mean: float  # over time, so that it does not depend on how often was measured


@dataclass(frozen=True)
class Measure:
    seconds: float
    voltage_step_v: float
    current_step_a: float
    charged_ah: float
    discharged_ah: float
    charged_wh: float
    discharged_wh: float
    voltage: Spread
    current: Spread


def measure(curve: RunCurve, first: int, last: int) -> Measure:
    """``first`` and ``last`` are places of readings, in any order."""
    first, last = sorted((first, last))
    s, part = curve.samples, slice(first, last + 1)
    lasted_s = np.diff(s.seconds[part])
    if s.breaks:  # nothing is known about the time in between
        left = s.seconds[part][:-1]
        for at in s.breaks:
            place = np.searchsorted(left, at, side="right") - 1
            if place >= 0 and s.seconds[first] <= at < s.seconds[last]:
                lasted_s[place] = 0.0

    def moved(total: np.ndarray) -> float:
        return float(total[last] - total[first])

    return Measure(
        float(s.seconds[last] - s.seconds[first]),
        float(s.voltage_v[last] - s.voltage_v[first]),
        float(s.current_a[last] - s.current_a[first]),
        moved(curve.charged_ah),
        moved(curve.discharged_ah),
        moved(curve.charged_wh),
        moved(curve.discharged_wh),
        _spread(s.voltage_v[part], lasted_s),
        _spread(s.current_a[part], lasted_s),
    )


def _spread(values: np.ndarray, lasted_s: np.ndarray) -> Spread:
    total = float(lasted_s.sum())
    between = (values[1:] + values[:-1]) / 2
    mean = float((between * lasted_s).sum()) / total if total > 0 else float(values.mean())
    return Spread(float(values.min()), float(values.max()), mean)

"""A current that varies over time, and its reduction to longer segments."""

from bisect import bisect_right
from dataclasses import dataclass
from itertools import accumulate, pairwise


@dataclass(frozen=True)
class CurrentProfile:
    """Each value holds until the next time; the last one as long as the one
    before it. Times rise strictly. The unit and sign are up to the user."""

    times_s: tuple[float, ...]
    values: tuple[float, ...]

    @property
    def duration_s(self) -> float:
        return self._edges[-1] - self._edges[0]

    @property
    def _edges(self) -> tuple[float, ...]:
        times = self.times_s
        return (*times, times[-1] + times[-1] - times[-2])


@dataclass(frozen=True)
class ProfileSegment:
    duration_s: float
    value: float


def average(profile: CurrentProfile, segment_s: float) -> list[ProfileSegment]:
    """Means over ``segment_s``, so the charge is kept exactly. A remainder
    shorter than half a segment joins the one before it."""
    edges = profile._edges
    amounts = [
        value * (after - before)
        for value, (before, after) in zip(profile.values, pairwise(edges), strict=True)
    ]
    totals = [0.0, *accumulate(amounts)]

    def total_until(time_s: float) -> float:
        index = min(bisect_right(edges, time_s) - 1, len(profile.values) - 1)
        return totals[index] + profile.values[index] * (time_s - edges[index])

    count = max(1, int(profile.duration_s / segment_s + 0.5))
    bounds = [edges[0] + number * segment_s for number in range(count)] + [edges[-1]]
    return [
        ProfileSegment(end - start, (total_until(end) - total_until(start)) / (end - start))
        for start, end in pairwise(bounds)
    ]

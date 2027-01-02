"""Which stretches of the runs are drawn, and along which axis."""

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from enum import Enum

import numpy as np

from ebx_studio.analysis.run_curve import RunCurve, StepPart


class Axis(Enum):
    TIME = "time"
    CAPACITY = "capacity"


class Show(Enum):
    """Which steps are drawn along the capacity."""

    BOTH = "both"
    CHARGE = "charge"
    DISCHARGE = "discharge"


@dataclass(frozen=True)
class Piece:
    """A stretch of one run that is drawn as one line."""

    curve: RunCurve
    first: int
    last: int
    x: np.ndarray  # s or Ah
    key: object  # pieces with the same one share a colour and a name
    part: StepPart | None = None  # only along the capacity

    def nearest(self, x: float) -> int | None:
        """The place in the run of the reading nearest to ``x``; None beyond the ends."""
        if not len(self.x) or not self.x.min() <= x <= self.x.max():
            return None
        return self.first + int(np.argmin(np.abs(self.x - x)))

    def clamped(self, x: float) -> int:
        return self.first + int(np.argmin(np.abs(self.x - x)))


def cycles_of(curve: RunCurve) -> list[tuple[int, ...]]:
    """In the order in which they ran."""
    return list(dict.fromkeys(part.cycle for part in curve.parts if part.cycle))


def pieces(
    curve: RunCurve,
    key: object,
    axis: Axis = Axis.TIME,
    show: Show = Show.BOTH,
    only: Collection[tuple[int, ...]] | None = None,
) -> list[Piece]:
    """``only`` keeps some cycles; each then starts at 0 by itself."""
    if not len(curve.samples):
        return []
    parts = [part for part in curve.parts if only is None or part.cycle in only]
    if axis is Axis.CAPACITY:
        wanted = {Show.BOTH: (1, -1), Show.CHARGE: (1,), Show.DISCHARGE: (-1,)}[show]
        return [
            Piece(curve, part.first, part.last, curve.moved_ah(part), key, part)
            for part in parts
            if part.direction in wanted
        ]
    seconds = curve.samples.seconds
    if only is None:
        return [Piece(curve, 0, len(seconds) - 1, seconds, key)]
    return [
        Piece(curve, first, last, seconds[first : last + 1] - seconds[first], key)
        for first, last in _stretches(parts)
    ]


def _stretches(parts: Iterable[StepPart]) -> list[tuple[int, int]]:
    found: list[tuple[int, int, tuple[int, ...]]] = []
    for part in parts:
        if found and found[-1][1] + 1 == part.first and found[-1][2] == part.cycle:
            found[-1] = (found[-1][0], part.last, part.cycle)
        else:
            found.append((part.first, part.last, part.cycle))
    return [(first, last) for first, last, _ in found]

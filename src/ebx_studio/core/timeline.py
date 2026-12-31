"""Estimate how long a run still takes."""

from dataclasses import dataclass

from ebx_studio.core.preview import simulate
from ebx_studio.core.program import Program

MAX_SEGMENTS = 300_000  # a program that needs more gets no estimate

type _Place = tuple[int, tuple[tuple[int, int], ...]]  # step, completed passes


@dataclass(frozen=True)
class Timeline:
    total_s: float
    steps: dict[_Place, tuple[float, float]]  # when each begins and ends

    def left_s(self, index: int, passes: dict[int, int], elapsed_s: float) -> float | None:
        """None where the estimate never came, for example after a jump."""
        place = self.steps.get(_place(index, passes))
        if place is None:
            return None
        begins, ends = place
        return self.total_s - min(begins + elapsed_s, ends)


def timeline(program: Program) -> Timeline | None:
    """None if it cannot be told. ``program`` must be expanded and valid."""
    if program.cell_capacity_ah is None:
        return None
    steps: dict[_Place, tuple[float, float]] = {}
    now = 0.0
    for count, segment in enumerate(simulate(program, program.cell_capacity_ah)):
        if count == MAX_SEGMENTS:
            return None
        ends = now + segment.duration_s
        steps[_place(segment.step_index, segment.completed_passes)] = (now, ends)
        now = ends
    return Timeline(now, steps)


def _place(index: int, passes: dict[int, int]) -> _Place:
    return index, tuple(sorted(passes.items()))

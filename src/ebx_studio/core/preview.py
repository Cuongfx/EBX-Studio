"""Estimate what a program will do, for a picture before it runs."""

from collections.abc import Iterator
from dataclasses import dataclass, field
from itertools import islice

from ebx_studio.core.conditions import Comparison, Quantity
from ebx_studio.core.cursor import ProgramCursor
from ebx_studio.core.expand import expand
from ebx_studio.core.models import ChargeCommand
from ebx_studio.core.program import ActiveStep, Program, RestStep

START_SOC = 0.5


@dataclass(frozen=True)
class Segment:
    step_index: int
    duration_s: float
    current_a: float
    completed_passes: dict[int, int] = field(default_factory=dict)


@dataclass(frozen=True)
class Preview:
    segments: tuple[Segment, ...]
    complete: bool  # False if the program is longer than what is shown

    @property
    def duration_s(self) -> float:
        return sum(segment.duration_s for segment in self.segments)


def preview(program: Program, capacity_ah: float, max_segments: int = 400) -> Preview:
    """The beginning of it, for a picture. The program must be valid."""
    segments = tuple(islice(simulate(expand(program), capacity_ah), max_segments + 1))
    return Preview(segments[:max_segments], len(segments) <= max_segments)


def simulate(program: Program, capacity_ah: float) -> Iterator[Segment]:
    """Step by step until the end. Ignores the CV taper and the jumps of end
    conditions. The program must be valid and expanded."""
    cursor = ProgramCursor(program)
    soc = START_SOC
    while not cursor.finished:
        step, goto, passes = cursor.step, None, cursor.completed_passes
        if isinstance(step, RestStep):
            yield Segment(cursor.index, step.duration_s, 0.0, passes)
        else:
            command = program.command_for(step)
            charging = isinstance(command, ChargeCommand)
            room_ah = (1 - soc if charging else soc) * capacity_ah
            planned_ah = _planned_ah(step, command.current_a)
            moved_ah = min(room_ah, planned_ah)
            if room_ah < planned_ah:  # it reaches the cutoff voltage first
                goto = step.goto_at_cutoff
            soc += moved_ah / capacity_ah * (1 if charging else -1)
            signed_a = command.current_a if charging else -command.current_a
            yield Segment(cursor.index, moved_ah / command.current_a * 3600, signed_a, passes)
        cursor.advance(goto)


def _planned_ah(step: ActiveStep, current_a: float) -> float:
    """The charge after which a time or capacity condition ends the step."""
    planned = [float("inf")]
    for condition in step.end_when:
        amounts = []
        for criterion in condition.criteria:
            if criterion.comparison is Comparison.AT_LEAST:
                if criterion.quantity is Quantity.ELAPSED_S:
                    amounts.append(criterion.value * current_a / 3600)
                elif criterion.quantity is Quantity.CAPACITY_AH:
                    amounts.append(criterion.value)
        if len(amounts) == len(condition.criteria):
            planned.append(max(amounts))
    return min(planned)

"""Which pass of the loops around a step is under way."""

from dataclasses import dataclass

from ebx_studio.core.program import LoopStep, Program


@dataclass(frozen=True)
class Cycle:
    number: int  # from 1
    count: int


def cycles(program: Program, index: int, completed_passes: dict[int, int]) -> tuple[Cycle, ...]:
    """The outermost loop first. Loops inside a block are its own business."""
    found = [
        Cycle(completed_passes.get(at, 0) + 1, loop.count)
        for at, loop in enumerate(program.steps)
        if isinstance(loop, LoopStep)
        and loop.back_to <= index < at
        and isinstance(program.listed[program.position(at).step], LoopStep)
    ]
    return tuple(reversed(found))

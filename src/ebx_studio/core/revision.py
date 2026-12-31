"""Put an edited list of steps into a run that is under way.

The new steps come after the old ones, so that everything measured so far still belongs to
the step it was measured in. The run then goes on in the new part and never comes back.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from ebx_studio.core.blocks import Block
from ebx_studio.core.expand import expand
from ebx_studio.core.program import Program, Step
from ebx_studio.core.program_edit import remap


@dataclass(frozen=True)
class Revision:
    program: Program  # expanded, with the old steps in front
    moved: dict[int, int]  # old step -> the new one that goes on where it was


def revise(running: Program, steps: tuple[Step, ...], came_from: Sequence[int | None]) -> Revision:
    """``came_from`` says for each new step which of ``running.latest`` it was, or None. A step
    goes on if it is of the same kind; an edited block has other parts, so it starts over."""
    new = expand(Program(steps, running.cell_capacity_ah))
    offset, listed = len(running.steps), len(running.listed)
    old_origins = running.origins or tuple(range(offset))
    new_origins = new.origins or tuple(range(len(new.steps)))
    program = Program(
        (*running.steps, *remap(new.steps, lambda target: target + offset)),
        running.cell_capacity_ah,
        (*running.listed, *steps),
        (*old_origins, *(origin + listed for origin in new_origins)),
        (*(running.revisions or (0,)), listed),
    )
    moved: dict[int, int] = {}
    for number, old in enumerate(came_from):
        if old is None or not _goes_on(running.latest[old], steps[number]):
            continue
        before = running.latest_start + old
        first, last = (running.first_index(at) for at in (before, before + 1))
        start = program.first_index(listed + number)
        moved.update({at: start + at - first for at in range(first, last)})
    return Revision(program, moved)


def _goes_on(old: Step, new: Step) -> bool:
    if isinstance(old, Block.__value__) and type(old) is type(new):
        return replace(old, sample_every_s=None) == replace(new, sample_every_s=None)
    return type(old) is type(new)

"""Turn a program as written into the simple steps that are run."""

from ebx_studio.core.block_steps import block_steps
from ebx_studio.core.blocks import Block
from ebx_studio.core.program import Program, Step
from ebx_studio.core.program_edit import remap


def expand(program: Program) -> Program:
    """The result remembers what was written. The program must be valid."""
    if program.written or not any(isinstance(s, Block.__value__) for s in program.steps):
        return program
    parts = [
        block_steps(step, program.cell_capacity_ah) if isinstance(step, Block.__value__) else None
        for step in program.steps
    ]
    starts = [0]
    for part in parts:
        starts.append(starts[-1] + (1 if part is None else len(part)))
    steps: list[Step] = []
    origins: list[int] = []
    for index, (step, part) in enumerate(zip(program.steps, parts, strict=True)):
        if part is None:
            steps += remap((step,), starts.__getitem__)
        else:
            steps += remap(part, lambda target, first=starts[index]: first + target)
        origins += [index] * (len(steps) - len(origins))
    return Program(tuple(steps), program.cell_capacity_ah, program.steps, tuple(origins))

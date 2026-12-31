"""How much charge went in and out in each pass of a loop."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

from ebx_studio.core.program import ChargeStep, DischargeStep, LoopStep, Program


class Result(Protocol):
    @property
    def step_index(self) -> int: ...
    @property
    def capacity_ah(self) -> float: ...
    @property
    def completed_passes(self) -> dict[int, int]: ...


@dataclass(frozen=True)
class CycleTotal:
    number: int  # from 1, counted on through the passes of the loops around it
    charged_ah: float
    discharged_ah: float


def loops(program: Program) -> tuple[int, ...]:
    """Where the loops written by the user are, inner ones first. Those inside a
    block are its own business."""
    return tuple(
        at
        for at, step in enumerate(program.steps)
        if isinstance(step, LoopStep)
        and isinstance(program.listed[program.position(at).step], LoopStep)
    )


def cycle_totals(
    program: Program, results: Iterable[Result], loop_at: int, finished: bool
) -> list[CycleTotal]:
    """Whole passes only: the last one counts once something came after it, or
    when the run was ``finished``."""
    first = program.steps[loop_at].back_to
    counting = [at for at in loops(program) if at >= loop_at and program.steps[at].back_to <= first]
    sums: dict[tuple[int, ...], list[float]] = {}
    under_way: tuple[int, ...] | None = None
    for result in results:
        if not first <= result.step_index < loop_at:
            under_way = None
            continue
        under_way = tuple(result.completed_passes.get(at, 0) for at in counting)
        amounts = sums.setdefault(under_way, [0.0, 0.0])
        step = program.steps[result.step_index]
        if isinstance(step, ChargeStep):
            amounts[0] += result.capacity_ah
        elif isinstance(step, DischargeStep):
            amounts[1] += result.capacity_ah
    if under_way is not None and not finished:
        del sums[under_way]
    return [CycleTotal(number, *amounts) for number, amounts in enumerate(sums.values(), 1)]

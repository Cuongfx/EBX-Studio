"""How full a cell is, as far as a run can tell."""

from collections.abc import Iterable
from dataclasses import dataclass

from ebx_studio.core.program import ChargeStep, DischargeStep, Program, Step
from ebx_studio.core.run_types import EndReason


@dataclass(frozen=True)
class StepCharge:
    """The Ah of one step; ``reason`` is None while it still runs."""

    step_index: int
    completed_passes: dict[int, int]
    capacity_ah: float
    reason: EndReason | None = None


@dataclass(frozen=True)
class CellLevel:
    fraction: float  # 0 to 1
    known: bool  # False: the cell's charge at the start is not known


def cell_level(
    program: Program, ended: Iterable[StepCharge], now: StepCharge | None
) -> CellLevel | None:
    """Counts Ah. A CC-CV charge that reached its cutoff leaves the cell full, a discharge that
    reached its own leaves it empty. None without the cell's capacity."""
    capacity_ah = program.cell_capacity_ah
    if not capacity_ah:
        return None
    moved = list(ended)
    # Right after a step has ended, the readings are still of that step.
    ended_already = bool(moved) and now is not None and _place(moved[-1]) == _place(now)
    if now is not None and now.step_index < len(program.steps) and not ended_already:
        moved.append(now)
    signs = [_sign(program.steps[it.step_index]) for it in moved]
    first = next(filter(None, signs), 0)
    held_ah, known = (capacity_ah if first < 0 else 0.0), False
    for it, sign in zip(moved, signs, strict=True):
        held_ah = min(capacity_ah, max(0.0, held_ah + sign * it.capacity_ah))
        if it.reason in (EndReason.CUTOFF, EndReason.ALREADY_AT_CUTOFF):
            step = program.steps[it.step_index]
            if isinstance(step, ChargeStep) and step.constant_voltage:
                held_ah, known = capacity_ah, True
            elif isinstance(step, DischargeStep):
                held_ah, known = 0.0, True
    return CellLevel(held_ah / capacity_ah, known)


def _place(it: StepCharge) -> tuple[int, dict[int, int]]:
    return it.step_index, it.completed_passes


def _sign(step: Step) -> int:
    if isinstance(step, ChargeStep):
        return 1
    return -1 if isinstance(step, DischargeStep) else 0

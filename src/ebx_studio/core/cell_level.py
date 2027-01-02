"""How full a cell is, as far as a run can tell."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from ebx_studio.core.program import ChargeStep, DischargeStep, Program, Step
from ebx_studio.core.run_types import EndReason, StepResult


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
        full = _full_or_empty(program.steps[it.step_index], it.reason)
        if full is not None:
            held_ah, known = (capacity_ah if full else 0.0), True
    return CellLevel(held_ah / capacity_ah, known)


def since_known(program: Program, results: Sequence[StepResult]) -> Sequence[StepResult]:
    """Enough of ``results`` for ``cell_level``: from the last one that left the cell full or
    empty. A day of pulses has tens of thousands, and the level is shown at every reading."""
    for number in range(len(results) - 1, -1, -1):
        result = results[number]
        if _full_or_empty(program.steps[result.step_index], result.reason) is not None:
            return results[number:]
    return results


def _full_or_empty(step: Step, reason: EndReason | None) -> bool | None:
    """True is full, False is empty, None if the end of the step does not tell."""
    if reason not in (EndReason.CUTOFF, EndReason.ALREADY_AT_CUTOFF):
        return None
    if isinstance(step, ChargeStep) and step.constant_voltage:
        return True
    return False if isinstance(step, DischargeStep) else None


def _place(it: StepCharge) -> tuple[int, dict[int, int]]:
    return it.step_index, it.completed_passes


def _sign(step: Step) -> int:
    if isinstance(step, ChargeStep):
        return 1
    return -1 if isinstance(step, DischargeStep) else 0

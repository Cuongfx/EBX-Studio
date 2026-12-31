"""What a run did so far, read back from the database when it is restored."""

from pathlib import Path

from ebx_studio.core.conditions import StepProgress
from ebx_studio.core.run_types import StepResult
from ebx_studio.storage.history import History, StepRow
from ebx_studio.ui.live_store import MAX_POINTS, Past, Trace


def read_past(database: Path, run_id: int) -> Past:
    history = History(database)
    try:
        # Half, so that there is room for what comes.
        curve, steps = history.curve(run_id, MAX_POINTS // 2), history.steps(run_id)
    finally:
        history.close()
    return Past(Trace.of(curve), [_result(step) for step in steps])


def _result(step: StepRow) -> StepResult:
    progress = StepProgress(step.elapsed_s, step.capacity_ah, step.energy_wh, step.end_voltage_v)
    return StepResult(step.step_index, step.completed_passes, step.reason, progress)

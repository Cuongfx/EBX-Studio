"""A saved test with cycles, as the app would have written it."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from ebx_studio.core.c_rate import Amps
from ebx_studio.core.conditions import StepProgress
from ebx_studio.core.program import ChargeStep, DischargeStep, LoopStep, Program, RestStep
from ebx_studio.core.protection import ChannelLimits
from ebx_studio.core.run_types import EndReason, Phase, RunStatus, StepResult
from ebx_studio.storage import run_repository as repository
from ebx_studio.storage.database import open_for_writing
from ebx_studio.storage.run_repository import RunState

START = datetime(2027, 1, 1, tzinfo=UTC)
PROGRAM = Program(
    (ChargeStep(Amps(3.6), 3.65, Amps(0.1)), RestStep(10), DischargeStep(Amps(3.6), 2.0),
     LoopStep(0, 3))
)  # fmt: skip
LIMITS = ChannelLimits(1.9, 3.7, 10.0)
STEP_S = 10  # one reading a second; 3.6 A move 0.001 Ah in that time
# After its last reading a step still moves this much, which only its result has.
TAIL_AH = 0.0005


def add_steps(db, run_id: int, begin: int, steps: list[tuple[int, int]]) -> None:
    """``steps`` are the index and the finished passes of each."""
    for number, (index, done) in enumerate(steps, begin):
        current_a = (3.6, 0.0, -3.6)[index]
        for second in range(STEP_S):
            at = START + timedelta(seconds=number * STEP_S + second)
            ah = second * abs(current_a) / 3600
            volts = 3.3 + 0.1 * (1 - index) + second / 1000
            reading = SimpleNamespace(current_a=current_a, voltage_v=volts)
            passes = {3: done} if done else {}
            progress = StepProgress(float(second), ah, 3.0 * ah, volts)
            status = RunStatus(Phase.RUNNING, index, passes, progress, None)
            repository.add_sample(db, run_id, at, reading, status)
        ah += TAIL_AH if current_a else 0.0
        result = StepResult(
            index, passes, EndReason.CONDITION, StepProgress(10.0, ah, 3.0 * ah, volts)
        )
        repository.add_step_result(db, run_id, at, result)


def saved(path: Path, channels: int = 1, cycles: int = 3, running: bool = False) -> list[int]:
    db = open_for_writing(path)
    db.execute("BEGIN")  # one commit instead of hundreds
    run_ids = []
    for channel in range(channels):
        run_id = repository.create_run(db, "T", channel, "Cycling", PROGRAM, LIMITS, START)
        add_steps(db, run_id, 0, [(index, done) for done in range(cycles) for index in range(3)])
        if not running:
            repository.set_state(db, run_id, RunState.FINISHED, START + timedelta(hours=1))
        run_ids.append(run_id)
    db.commit()
    db.close()
    return run_ids

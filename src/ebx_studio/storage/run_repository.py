"""Read and write runs. Every function takes the connection to use."""

import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum

from ebx_studio.core.faults import Fault, FaultCode
from ebx_studio.core.models import ChannelReading
from ebx_studio.core.program import Program
from ebx_studio.core.protection import ChannelLimits
from ebx_studio.core.run_types import Checkpoint, RunStatus, StepResult
from ebx_studio.storage import json_codec
from ebx_studio.storage.run_names import run_name, unique


class RunState(Enum):
    RUNNING = "running"
    FINISHED = "finished"
    STOPPED_BY_USER = "stopped_by_user"
    ERROR = "error"
    INTERRUPTED = "interrupted"  # may be resumed


# The run was fine; the connection or the app was not.
RESUMABLE_FAULTS = frozenset({FaultCode.LINK_LOST, FaultCode.BAD_DATA, FaultCode.INTERNAL_ERROR})


@dataclass(frozen=True)
class SavedRun:
    id: int
    tester: str
    channel: int
    name: str
    program: Program
    limits: ChannelLimits
    state: RunState
    started_at: datetime
    checkpoint: Checkpoint | None
    checkpoint_at: datetime | None
    file_name: str


def create_run(
    db: sqlite3.Connection,
    tester: str,
    channel: int,
    name: str,
    program: Program,
    limits: ChannelLimits,
    at: datetime,
    typed_name: str = "",
    same_name_allowed: bool = False,
    above: int = 0,
) -> int:
    """A new run on a channel gives up any interrupted one there. It is saved as
    what the user typed, or the program's name, with the tester and the channel.
    Its id is higher than ``above``: SQLite would give that of a deleted run again."""
    file_name = run_name(typed_name.strip() or name, tester, channel)
    if not same_name_allowed:
        rows = db.execute("SELECT file_name FROM runs")
        taken = {row["file_name"].casefold() for row in rows}
        file_name = unique(file_name, lambda it: it.casefold() in taken)
    db.execute(
        "UPDATE runs SET state = ? WHERE tester = ? AND channel = ? AND state = ?",
        (RunState.STOPPED_BY_USER.value, tester, channel, RunState.INTERRUPTED.value),
    )
    cursor = db.execute(
        "INSERT INTO runs (id, tester, channel, name, program, limits, state, started_at,"
        " file_name) VALUES ((SELECT max(coalesce(max(id), 0), ?) + 1 FROM runs),"
        " ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            above,
            tester,
            channel,
            name,
            json_codec.dumps(program),
            json_codec.dumps(limits),
            RunState.RUNNING.value,
            at.timestamp(),
            file_name,
        ),
    )
    return cursor.lastrowid


def set_program(db: sqlite3.Connection, run_id: int, program: Program) -> None:
    db.execute("UPDATE runs SET program = ? WHERE id = ?", (json_codec.dumps(program), run_id))


def delete_replaced(db: sqlite3.Connection, run_id: int) -> None:
    """The older runs saved under the same name, once the new one has started."""
    rows = db.execute("SELECT id, file_name FROM runs WHERE state != ?", (RunState.RUNNING.value,))
    names = {row["id"]: row["file_name"].casefold() for row in rows}
    new = db.execute("SELECT file_name FROM runs WHERE id = ?", (run_id,)).fetchone()
    for other, name in names.items():
        if other != run_id and name == new["file_name"].casefold():
            delete_run(db, other)


def delete_run(db: sqlite3.Connection, run_id: int) -> None:
    db.execute("DELETE FROM runs WHERE id = ?", (run_id,))


def delete_part(db: sqlite3.Connection, run_id: int, samples: int) -> bool:
    """Delete some samples of an ended run, and the run with the last ones. True
    while there is more; a running one is left alone."""
    row = db.execute("SELECT state FROM runs WHERE id = ?", (run_id,)).fetchone()
    if row is None or row["state"] == RunState.RUNNING.value:
        return False
    if row["state"] == RunState.INTERRUPTED.value:  # it cannot go on from here
        state = RunState.STOPPED_BY_USER.value
        db.execute("UPDATE runs SET state = ? WHERE id = ?", (state, run_id))
    deleted = db.execute(
        "DELETE FROM samples WHERE id IN (SELECT id FROM samples WHERE run_id = ? LIMIT ?)",
        (run_id, samples),
    ).rowcount
    if deleted == samples:
        return True
    delete_run(db, run_id)
    return False


def set_state(
    db: sqlite3.Connection, run_id: int, state: RunState, ended_at: datetime | None
) -> None:
    db.execute(
        "UPDATE runs SET state = ?, ended_at = ? WHERE id = ?",
        (state.value, ended_at.timestamp() if ended_at else None, run_id),
    )


def set_ended(db: sqlite3.Connection, run_id: int, at: datetime) -> None:
    db.execute("UPDATE runs SET ended_at = ? WHERE id = ?", (at.timestamp(), run_id))


def add_sample(
    db: sqlite3.Connection, run_id: int, at: datetime, reading: ChannelReading, status: RunStatus
) -> None:
    progress = status.progress
    db.execute(
        "INSERT INTO samples (run_id, at, step_index, passes, phase, current_a, voltage_v,"
        " step_elapsed_s, step_capacity_ah, step_energy_wh) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            run_id,
            at.timestamp(),
            status.step_index,
            json.dumps(status.completed_passes),
            status.phase.value,
            reading.current_a,
            reading.voltage_v,
            progress.elapsed_s,
            progress.capacity_ah,
            progress.energy_wh,
        ),
    )


def save_checkpoint(
    db: sqlite3.Connection, run_id: int, at: datetime, checkpoint: Checkpoint
) -> None:
    db.execute(
        "UPDATE runs SET checkpoint = ?, checkpoint_at = ? WHERE id = ?",
        (json_codec.dumps(checkpoint), at.timestamp(), run_id),
    )


def add_step_result(db: sqlite3.Connection, run_id: int, at: datetime, result: StepResult) -> None:
    progress = result.progress
    db.execute(
        "INSERT INTO step_results (run_id, at, step_index, passes, reason, elapsed_s,"
        " capacity_ah, energy_wh, end_voltage_v) VALUES (?,?,?,?,?,?,?,?,?)",
        (
            run_id,
            at.timestamp(),
            result.step_index,
            json.dumps(result.completed_passes),
            result.reason.value,
            progress.elapsed_s,
            progress.capacity_ah,
            progress.energy_wh,
            progress.voltage_v,
        ),
    )


def add_fault(db: sqlite3.Connection, run_id: int, at: datetime, fault: Fault) -> None:
    """Record a fault. The first one decides the state; STOP_FAILED overrides it."""
    reading = fault.reading
    db.execute(
        "INSERT INTO faults (run_id, at, code, step_index, actual, limit_value,"
        " current_abs_a, voltage_v) VALUES (?,?,?,?,?,?,?,?)",
        (
            run_id,
            at.timestamp(),
            fault.code.value,
            fault.step_index,
            fault.actual,
            fault.limit,
            reading.current_abs_a if reading else None,
            reading.voltage_v if reading else None,
        ),
    )
    state = RunState.INTERRUPTED if fault.code in RESUMABLE_FAULTS else RunState.ERROR
    db.execute(
        "UPDATE runs SET state = ? WHERE id = ? AND (state = ? OR ?)",
        (state.value, run_id, RunState.RUNNING.value, fault.code is FaultCode.STOP_FAILED),
    )


def add_tester_event(
    db: sqlite3.Connection, tester: str, at: datetime, kind: str, detail: str
) -> None:
    db.execute(
        "INSERT INTO tester_events (tester, at, kind, detail) VALUES (?, ?, ?, ?)",
        (tester, at.timestamp(), kind, detail),
    )


def close_open_runs(db: sqlite3.Connection, state: RunState, at: datetime) -> int:
    """At start-up: runs left open by a crash become interrupted. At a normal
    exit: they become stopped, so that no resume is offered."""
    cursor = db.execute(
        "UPDATE runs SET state = ?, ended_at = COALESCE(ended_at, checkpoint_at, ?)"
        " WHERE state = ?",
        (state.value, at.timestamp(), RunState.RUNNING.value),
    )
    return cursor.rowcount


def running_ids(db: sqlite3.Connection) -> list[int]:
    rows = db.execute("SELECT id FROM runs WHERE state = ?", (RunState.RUNNING.value,))
    return [row["id"] for row in rows]


def keep_resumable(db: sqlite3.Connection, run_ids: list[int]) -> None:
    """Undo the stop that closing caused. Finished and faulted runs stay so."""
    db.executemany(
        "UPDATE runs SET state = ? WHERE id = ? AND state IN (?, ?)",
        [
            (
                RunState.INTERRUPTED.value,
                run_id,
                RunState.RUNNING.value,
                RunState.STOPPED_BY_USER.value,
            )
            for run_id in run_ids
        ],
    )


def get_run(db: sqlite3.Connection, run_id: int) -> SavedRun:
    row = db.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        raise KeyError(f"no run {run_id}")
    return _to_run(row)


def interrupted_runs(db: sqlite3.Connection) -> list[SavedRun]:
    rows = db.execute(
        "SELECT * FROM runs WHERE state = ? AND checkpoint IS NOT NULL ORDER BY id",
        (RunState.INTERRUPTED.value,),
    )
    return [_to_run(row) for row in rows]


def _to_run(row: sqlite3.Row) -> SavedRun:
    return SavedRun(
        id=row["id"],
        tester=row["tester"],
        channel=row["channel"],
        name=row["name"],
        program=json_codec.loads(row["program"]),
        limits=json_codec.loads(row["limits"]),
        state=RunState(row["state"]),
        started_at=datetime.fromtimestamp(row["started_at"], UTC),
        checkpoint=json_codec.loads(row["checkpoint"]) if row["checkpoint"] else None,
        checkpoint_at=(
            datetime.fromtimestamp(row["checkpoint_at"], UTC) if row["checkpoint_at"] else None
        ),
        file_name=row["file_name"],
    )

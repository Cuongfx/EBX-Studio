"""Read saved runs for display. Uses its own read-only connection."""

import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from ebx_studio.core.faults import Fault, FaultCode
from ebx_studio.core.program import Program
from ebx_studio.core.run_types import EndReason, Phase
from ebx_studio.storage import json_codec
from ebx_studio.storage.database import open_for_reading
from ebx_studio.storage.run_repository import RunState

OUTAGE_S = 5.0


@dataclass(frozen=True)
class RunSummary:
    id: int
    tester: str
    channel: int
    name: str
    state: RunState
    started_at: datetime
    ended_at: datetime | None
    fault: Fault | None  # the first one, which is the cause
    file_name: str


@dataclass(frozen=True)
class StepRow:
    step_index: int
    reason: EndReason
    elapsed_s: float
    capacity_ah: float
    energy_wh: float
    end_voltage_v: float
    completed_passes: dict[int, int]


@dataclass(frozen=True)
class Reading:
    """One saved sample, with how far the step had come."""

    id: int
    at: float
    step_index: int
    completed_passes: dict[int, int]
    phase: Phase
    voltage_v: float
    current_a: float
    elapsed_s: float
    capacity_ah: float
    energy_wh: float


@dataclass(frozen=True)
class Curve:
    seconds: list[float]
    voltage_v: list[float]
    current_a: list[float]
    start_s: float = 0.0  # the time of day of the first one
    breaks: tuple[float, ...] = ()  # the last second before nothing was measured


class History:
    def __init__(self, path: Path) -> None:
        self._db: sqlite3.Connection = open_for_reading(path)

    def close(self) -> None:
        self._db.close()

    def runs(self, limit: int = 2000, only: tuple[str, int] | None = None) -> list[RunSummary]:
        """The latest first; ``only`` is a tester and a channel."""
        where = "WHERE runs.tester = ? AND runs.channel = ?" if only else ""
        return self._summaries(where, (*(only or ()), limit))

    def run(self, run_id: int) -> RunSummary | None:
        """None if it was deleted."""
        return next(iter(self._summaries("WHERE runs.id = ?", (run_id, 1))), None)

    def started_with(self, run: RunSummary, within_s: float) -> list[RunSummary]:
        """The same test on the channels of the same tester, this one included; of several on
        one channel the nearest in time."""
        at = run.started_at.timestamp()
        where = "WHERE runs.tester = ? AND runs.name = ? AND abs(runs.started_at - ?) <= ?"
        found = self._summaries(where, (run.tester, run.name, at, within_s, -1))
        nearest: dict[int, RunSummary] = {}
        for other in sorted(found, key=lambda it: abs(it.started_at - run.started_at)):
            nearest.setdefault(other.channel, other)
        return [nearest[channel] for channel in sorted(nearest)]

    def _summaries(self, where: str, values: tuple[object, ...]) -> list[RunSummary]:
        rows = self._db.execute(
            "SELECT runs.*, faults.code, faults.actual, faults.limit_value FROM runs"
            " LEFT JOIN faults ON faults.id ="
            " (SELECT min(id) FROM faults WHERE run_id = runs.id)"
            f" {where} ORDER BY runs.id DESC LIMIT ?",
            values,
        )
        return [
            RunSummary(
                row["id"],
                row["tester"],
                row["channel"],
                row["name"],
                RunState(row["state"]),
                datetime.fromtimestamp(row["started_at"], UTC),
                datetime.fromtimestamp(row["ended_at"], UTC) if row["ended_at"] else None,
                Fault(FaultCode(row["code"]), actual=row["actual"], limit=row["limit_value"])
                if row["code"]
                else None,
                row["file_name"],
            )
            for row in rows
        ]

    def steps(self, run_id: int) -> list[StepRow]:
        rows = self._db.execute(
            "SELECT * FROM step_results WHERE run_id = ? ORDER BY id", (run_id,)
        )
        return [
            StepRow(
                row["step_index"],
                EndReason(row["reason"]),
                row["elapsed_s"],
                row["capacity_ah"],
                row["energy_wh"],
                row["end_voltage_v"],
                read_passes(row["passes"]),
            )
            for row in rows
        ]

    def names(self) -> list[str]:
        return [row["file_name"] for row in self._db.execute("SELECT file_name FROM runs")]

    def file_name(self, run_id: int) -> str:
        """Empty if the run was deleted."""
        row = self._db.execute("SELECT file_name FROM runs WHERE id = ?", (run_id,)).fetchone()
        return row["file_name"] if row else ""

    def program(self, run_id: int) -> Program | None:
        """None if the run was deleted."""
        row = self._db.execute("SELECT program FROM runs WHERE id = ?", (run_id,)).fetchone()
        return json_codec.loads(row["program"]) if row else None

    def curve(self, run_id: int, max_points: int = 20_000) -> Curve:
        """Long runs are thinned evenly; the saved data stays complete."""
        count = self._db.execute(
            "SELECT count(*) FROM samples WHERE run_id = ?", (run_id,)
        ).fetchone()[0]
        stride = max(1, -(-count // max_points))
        rows = self._db.execute(
            "SELECT at, voltage_v, current_a FROM (SELECT at, voltage_v, current_a,"
            " row_number() OVER (ORDER BY id) AS n FROM samples WHERE run_id = ?)"
            " WHERE (n - 1) % ? = 0",
            (run_id, stride),
        ).fetchall()
        if not rows:
            return Curve([], [], [])
        start = rows[0]["at"]
        return Curve(
            [row["at"] - start for row in rows],
            [row["voltage_v"] for row in rows],
            [row["current_a"] or 0.0 for row in rows],
            start,
            tuple(at - start for at in self._breaks(run_id)),
        )

    def last_reading(self, run_id: int) -> Reading | None:
        row = self._db.execute(
            "SELECT * FROM samples WHERE run_id = ? ORDER BY id DESC LIMIT 1", (run_id,)
        ).fetchone()
        return _reading(row) if row else None

    def readings_after(self, run_id: int, sample_id: int) -> list[Reading]:
        rows = self._db.execute(
            "SELECT * FROM samples WHERE run_id = ? AND id > ? ORDER BY id", (run_id, sample_id)
        )
        return [_reading(row) for row in rows]

    def _breaks(self, run_id: int) -> list[float]:
        """When the app was cut short. A restored run begins paused, while a pause
        asked for by the user follows right after the reading before it."""
        rows = self._db.execute(
            "SELECT before FROM (SELECT at, phase, lag(at) OVER (ORDER BY id) AS before,"
            " lag(phase) OVER (ORDER BY id) AS phase_before FROM samples WHERE run_id = ?)"
            " WHERE phase = ? AND phase_before != phase AND at - before > ?",
            (run_id, Phase.PAUSED.value, OUTAGE_S),
        )
        return [row["before"] for row in rows]


def _reading(row: sqlite3.Row) -> Reading:
    return Reading(
        row["id"],
        row["at"],
        row["step_index"],
        read_passes(row["passes"]),
        Phase(row["phase"]),
        row["voltage_v"],
        row["current_a"] or 0.0,
        row["step_elapsed_s"],
        row["step_capacity_ah"],
        row["step_energy_wh"],
    )


def read_passes(text: str) -> dict[int, int]:
    """JSON turns the step numbers into text."""
    return {int(index): passes for index, passes in json.loads(text).items()}


def latest_run(path: Path, channel: tuple[str, int]) -> int | None:
    """The id of the run last started on a channel of a tester."""
    history = History(path)
    try:
        return next((run.id for run in history.runs(1, channel)), None)
    finally:
        history.close()

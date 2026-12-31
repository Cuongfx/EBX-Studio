"""How much charge went into and out of the cell during whole runs."""

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from ebx_studio.storage.database import open_for_reading


@dataclass(frozen=True)
class Totals:
    charged_ah: float = 0.0
    discharged_ah: float = 0.0


def totals(database: Path, run_ids: list[int]) -> dict[int, Totals]:
    db = open_for_reading(database)
    try:
        return {run_id: _totals(db, run_id) for run_id in run_ids}
    finally:
        db.close()


def _totals(db: sqlite3.Connection, run_id: int) -> Totals:
    program = db.execute("SELECT program FROM runs WHERE id = ?", (run_id,)).fetchone()
    if program is None:
        return Totals()
    kinds = [step["type"] for step in json.loads(program["program"])["steps"]]
    moved = [
        (row["step_index"], row["ah"])
        for row in db.execute(
            "SELECT step_index, sum(capacity_ah) AS ah FROM step_results"
            " WHERE run_id = ? GROUP BY step_index",
            (run_id,),
        )
    ]
    moved += _unfinished(db, run_id)
    sums = {"ChargeStep": 0.0, "DischargeStep": 0.0}
    for index, amount_ah in moved:
        if index < len(kinds) and kinds[index] in sums:  # past the end when finished
            sums[kinds[index]] += amount_ah
    return Totals(sums["ChargeStep"], sums["DischargeStep"])


def _unfinished(db: sqlite3.Connection, run_id: int) -> list[tuple[int, float]]:
    """The step under way, or the one in which the run was stopped, has no result."""
    query = "SELECT * FROM {} WHERE run_id = ? ORDER BY id DESC LIMIT 1"
    sample = db.execute(query.format("samples"), (run_id,)).fetchone()
    result = db.execute(query.format("step_results"), (run_id,)).fetchone()
    if sample is None or (
        result is not None
        and (sample["step_index"], sample["passes"]) == (result["step_index"], result["passes"])
    ):
        return []
    return [(sample["step_index"], sample["step_capacity_ah"])]

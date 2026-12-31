"""Write one run's samples to a CSV file."""

import csv
import sqlite3
from datetime import datetime
from pathlib import Path

from ebx_studio.core.cycles import cycles
from ebx_studio.core.program import Program
from ebx_studio.storage import json_codec
from ebx_studio.storage.database import open_for_reading
from ebx_studio.storage.history import read_passes

HEADER = (
    "time",
    "elapsed_s",
    "step",
    "part",  # of a Pulse, OCV or HPPC step
    "cycle",  # of the loop around the step
    "outer_cycle",  # of the loops around that loop
    "phase",
    "current_a",
    "voltage_v",
    "step_time_s",
    "step_capacity_ah",
    "step_energy_wh",
)


def export_run(database: Path, run_id: int, target: Path) -> int:
    """Returns the number of rows. The BOM lets Excel recognise UTF-8."""
    db = open_for_reading(database)
    try:
        with target.open("w", newline="", encoding="utf-8-sig") as file:
            writer = csv.writer(file)
            writer.writerow(HEADER)
            start = None
            count = 0
            saved = db.execute("SELECT program FROM runs WHERE id = ?", (run_id,)).fetchone()
            program = json_codec.loads(saved["program"])
            places = [program.position(index) for index in range(len(program.steps) + 1)]
            for row in db.execute("SELECT * FROM samples WHERE run_id = ? ORDER BY id", (run_id,)):
                start = row["at"] if start is None else start
                at = places[row["step_index"]]
                writer.writerow(
                    (
                        datetime.fromtimestamp(row["at"]).isoformat(timespec="milliseconds"),
                        round(row["at"] - start, 3),
                        program.number(at.step),
                        at.part,
                        *_cycles(program, row),
                        row["phase"],
                        _tidy(row["current_a"]),
                        _tidy(row["voltage_v"]),
                        round(row["step_elapsed_s"], 3),
                        round(row["step_capacity_ah"], 6),
                        round(row["step_energy_wh"], 6),
                    )
                )
                count += 1
            return count
    finally:
        db.close()


def _tidy(value: float | None) -> float | None:
    """The tester sends whole mV and mA; in binary 3.26 may read 3.2600000000000002."""
    return None if value is None else round(value, 4)


def _cycles(program: Program, row: sqlite3.Row) -> tuple[object, str]:
    *outer, inner = [
        cycle.number for cycle in cycles(program, row["step_index"], read_passes(row["passes"]))
    ] or [""]
    return inner, " > ".join(map(str, outer))

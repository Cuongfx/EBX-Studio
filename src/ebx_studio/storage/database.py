"""Open the SQLite file and create its tables."""

import sqlite3
from pathlib import Path

from ebx_studio.storage.run_names import run_name, unique

SCHEMA_VERSION = 2

_SCHEMA = """
CREATE TABLE runs (
    id INTEGER PRIMARY KEY,
    tester TEXT NOT NULL,
    channel INTEGER NOT NULL,
    name TEXT NOT NULL,
    program TEXT NOT NULL,
    limits TEXT NOT NULL,
    state TEXT NOT NULL,
    started_at REAL NOT NULL,
    ended_at REAL,
    checkpoint TEXT,
    checkpoint_at REAL,
    file_name TEXT NOT NULL DEFAULT ''
);
CREATE INDEX runs_by_state ON runs (state);
CREATE TABLE samples (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    at REAL NOT NULL,
    step_index INTEGER NOT NULL,
    passes TEXT NOT NULL,
    phase TEXT NOT NULL,
    current_a REAL,
    voltage_v REAL NOT NULL,
    step_elapsed_s REAL NOT NULL,
    step_capacity_ah REAL NOT NULL,
    step_energy_wh REAL NOT NULL
);
CREATE INDEX samples_by_run ON samples (run_id, id);
CREATE TABLE step_results (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    at REAL NOT NULL,
    step_index INTEGER NOT NULL,
    passes TEXT NOT NULL,
    reason TEXT NOT NULL,
    elapsed_s REAL NOT NULL,
    capacity_ah REAL NOT NULL,
    energy_wh REAL NOT NULL,
    end_voltage_v REAL NOT NULL
);
CREATE INDEX step_results_by_run ON step_results (run_id, id);
CREATE TABLE faults (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    at REAL NOT NULL,
    code TEXT NOT NULL,
    step_index INTEGER,
    actual REAL,
    limit_value REAL,
    current_abs_a REAL,
    voltage_v REAL
);
CREATE INDEX faults_by_run ON faults (run_id, id);
CREATE TABLE tester_events (
    id INTEGER PRIMARY KEY,
    tester TEXT NOT NULL,
    at REAL NOT NULL,
    kind TEXT NOT NULL,
    detail TEXT NOT NULL
);
"""


class NewerDatabaseError(Exception):
    """The file was written by a newer version of this app."""


def open_for_writing(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path, isolation_level=None)
    connection.row_factory = sqlite3.Row
    # FULL makes each commit survive a power cut.
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA synchronous = FULL")
    connection.execute("PRAGMA foreign_keys = ON")
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    if version > SCHEMA_VERSION:
        connection.close()
        raise NewerDatabaseError(f"{path} has schema {version}, this app knows {SCHEMA_VERSION}")
    if version == 0:
        connection.executescript(
            f"BEGIN; {_SCHEMA} PRAGMA user_version = {SCHEMA_VERSION}; COMMIT;"
        )
    elif version == 1:
        _add_file_names(connection)
    return connection


def _add_file_names(connection: sqlite3.Connection) -> None:
    """From version 1 to 2. All of it or nothing."""
    connection.execute("BEGIN")
    try:
        connection.execute("ALTER TABLE runs ADD COLUMN file_name TEXT NOT NULL DEFAULT ''")
        taken: set[str] = set()
        for row in connection.execute("SELECT * FROM runs ORDER BY id").fetchall():
            wanted = run_name(row["name"], row["tester"], row["channel"])
            name = unique(wanted, lambda it: it.casefold() in taken)
            taken.add(name.casefold())
            connection.execute("UPDATE runs SET file_name = ? WHERE id = ?", (name, row["id"]))
        connection.execute("PRAGMA user_version = 2")
        connection.execute("COMMIT")
    except BaseException:
        connection.execute("ROLLBACK")
        connection.close()
        raise


def open_for_reading(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection

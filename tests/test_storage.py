import sqlite3
import time
from datetime import UTC, datetime

import pytest
from loop_bench import LIMITS

from ebx_studio.core.c_rate import Amps, CRate
from ebx_studio.core.conditions import Comparison, Criterion, EndCondition, Quantity
from ebx_studio.core.faults import Fault, FaultCode
from ebx_studio.core.program import (
    ChargeStep,
    DischargeStep,
    LoopStep,
    Program,
    RestStep,
    StepLimits,
)
from ebx_studio.core.run_types import Checkpoint, EndReason
from ebx_studio.storage import database, json_codec, writer
from ebx_studio.storage import run_repository as repository
from ebx_studio.storage.history import History
from ebx_studio.storage.run_repository import RunState

NOW = datetime(2026, 1, 2, tzinfo=UTC)
PROGRAM = Program(
    (
        ChargeStep(CRate(0.5), 3.65, Amps(0.1), limits=StepLimits(max_capacity_ah=5)),
        RestStep(60),
        DischargeStep(
            Amps(1),
            2.5,
            (EndCondition((Criterion(Quantity.ELAPSED_S, Comparison.AT_LEAST, 5),), 4),),
        ),
        LoopStep(0, 100),
    ),
    4.0,
)
CHECKPOINT = Checkpoint(2, {3: 7}, 12.5, 0.1, 0.3, EndReason.CONDITION, 4, True, 1, 3.2, 0.1, 0.3)


@pytest.fixture
def db(tmp_path):
    connection = database.open_for_writing(tmp_path / "a.sqlite")
    yield connection
    connection.close()


def new_run(db, channel=0):
    run_id = repository.create_run(db, "T1", channel, "n", PROGRAM, LIMITS, NOW)
    repository.save_checkpoint(db, run_id, NOW, CHECKPOINT)
    return run_id


@pytest.mark.parametrize("value", [PROGRAM, LIMITS, CHECKPOINT])
def test_json_round_trip(value):
    assert json_codec.loads(json_codec.dumps(value)) == value


def test_run_round_trip(db):
    run = repository.get_run(db, new_run(db))
    assert (run.program, run.limits, run.checkpoint) == (PROGRAM, LIMITS, CHECKPOINT)
    assert run.state is RunState.RUNNING and run.started_at == NOW


def test_only_abnormal_ends_can_be_resumed(db):
    runs = {state: new_run(db, i) for i, state in enumerate(RunState)}
    for state, run_id in runs.items():
        repository.set_state(db, run_id, state, NOW)
    repository.close_open_runs(db, RunState.INTERRUPTED, NOW)
    found = {run.id for run in repository.interrupted_runs(db)}
    assert found == {runs[RunState.RUNNING], runs[RunState.INTERRUPTED]}


@pytest.mark.parametrize(
    ("codes", "state"),
    [
        ([FaultCode.LINK_LOST], RunState.INTERRUPTED),
        ([FaultCode.OVER_VOLTAGE], RunState.ERROR),
        ([FaultCode.OVER_VOLTAGE, FaultCode.LINK_LOST], RunState.ERROR),
        ([FaultCode.LINK_LOST, FaultCode.STOP_FAILED], RunState.ERROR),
    ],
)
def test_fault_decides_the_state(db, codes, state):
    run_id = new_run(db)
    for code in codes:
        repository.add_fault(db, run_id, NOW, Fault(code))
    assert repository.get_run(db, run_id).state is state


def test_new_run_gives_up_the_interrupted_one(db):
    old, other = new_run(db), new_run(db, channel=1)
    repository.close_open_runs(db, RunState.INTERRUPTED, NOW)
    new_run(db)
    assert [run.id for run in repository.interrupted_runs(db)] == [other]
    assert repository.get_run(db, old).state is RunState.STOPPED_BY_USER


def test_newer_database_is_refused(tmp_path):
    path = tmp_path / "a.sqlite"
    connection = database.open_for_writing(path)
    connection.execute("PRAGMA user_version = 99")
    connection.close()
    with pytest.raises(database.NewerDatabaseError):
        writer.DatabaseWriter(path, print).start()


def test_one_bad_job_does_not_lose_the_others(tmp_path):
    path = tmp_path / "a.sqlite"
    saver = writer.DatabaseWriter(path, print)
    saver.start()
    saver.post(lambda db: repository.add_tester_event(db, "T", NOW, "a", ""))
    bad = saver.submit(lambda db: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        bad.result(5)
    assert saver.close()
    reader = database.open_for_reading(path)
    assert reader.execute("SELECT count(*) FROM tester_events").fetchone()[0] == 1
    reader.close()


def test_nothing_is_lost_while_the_disk_refuses(tmp_path, monkeypatch):
    monkeypatch.setattr(writer, "RETRY_PERIOD_S", 0.02)
    errors = []
    saver = writer.DatabaseWriter(tmp_path / "a.sqlite", errors.append)
    saver.start()
    attempts = []

    def job(db):
        attempts.append(1)
        repository.add_tester_event(db, "T", NOW, "a", "")
        if len(attempts) < 4:
            raise sqlite3.OperationalError("database or disk is full")
        return db.execute("SELECT count(*) FROM tester_events").fetchone()[0]

    assert saver.submit(job).result(5) == 1
    assert len(errors) == 3
    assert saver.close()


def test_close_reports_what_could_not_be_saved(tmp_path, monkeypatch):
    monkeypatch.setattr(writer, "RETRY_PERIOD_S", 0.02)
    monkeypatch.setattr(writer, "CLOSE_TIMEOUT_S", 0.1)
    saver = writer.DatabaseWriter(tmp_path / "a.sqlite", lambda error: None)
    saver.start()

    def job(db):
        raise sqlite3.OperationalError("disk is full")

    saver.post(job)
    time.sleep(0.05)
    assert saver.close() is False


def test_older_data_gets_names(tmp_path):
    path = tmp_path / "old.sqlite"
    db = database.open_for_writing(path)
    for channel in (0, 0, 1):
        repository.create_run(db, "EBC-X 1", channel, "My test", PROGRAM, LIMITS, NOW)
    db.execute("ALTER TABLE runs DROP COLUMN file_name")
    db.execute("PRAGMA user_version = 1")
    db.close()
    database.open_for_writing(path).close()
    history = History(path)
    assert history.names() == ["My_test_EBC-X_1_1", "My_test_EBC-X_1_1(2)", "My_test_EBC-X_1_2"]
    assert len(history.runs()) == 3
    history.close()


def test_replacing_deletes_only_the_same_name(tmp_path):
    db = database.open_for_writing(tmp_path / "a.sqlite")

    def add(name, **options):
        return repository.create_run(db, "T", 0, "P", PROGRAM, LIMITS, NOW, name, **options)

    ids = [add("a"), add("b"), add("A", same_name_allowed=True)]
    for run_id in ids[:2]:
        repository.set_state(db, run_id, RunState.FINISHED, NOW)
    repository.delete_replaced(db, ids[2])
    assert [row["id"] for row in db.execute("SELECT id FROM runs")] == ids[1:]
    db.close()

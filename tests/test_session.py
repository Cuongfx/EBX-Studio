"""Whole app without a UI, in real time and with real processes."""

import subprocess
import sys
import time
from pathlib import Path

import pytest
from loop_bench import LIMITS
from sim_server import SimServer
from test_runner import discharge

from ebx_studio.app.instance_lock import AlreadyRunningError
from ebx_studio.app.session import Session, TesterConfig
from ebx_studio.core.program import Program
from ebx_studio.core.recovery import CellCheck
from ebx_studio.core.run_types import Phase
from ebx_studio.device.profiles import EBC_X0510A
from ebx_studio.storage.database import open_for_reading
from ebx_studio.storage.run_repository import RunState, get_run

HERE = Path(__file__).parent


@pytest.fixture
def server():
    server = SimServer()
    yield server
    server.close()


def wait_until(condition, seconds):
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.05)


def open_session(folder, server):
    return Session(folder, [TesterConfig("T1", server.url, EBC_X0510A)], lambda n, e: None, print)


def saved_run(folder, run_id=1):
    reader = open_for_reading(folder / "runs.sqlite")
    try:
        samples = reader.execute("SELECT count(*) FROM samples WHERE run_id=?", (run_id,))
        return get_run(reader, run_id), samples.fetchone()[0]
    finally:
        reader.close()


def start_child(folder, server, behaviour):
    child = subprocess.Popen(
        [sys.executable, str(HERE / "child_app.py"), str(folder), server.url, behaviour],
        stdout=subprocess.PIPE,
        text=True,
        env={**__import__("os").environ, "PYTHONPATH": str(HERE.parent / "src")},
    )
    assert child.stdout.readline().strip() == "started"
    wait_until(server.output_on, 5)
    return child


def status(session):
    return session.request("T1", lambda loop: loop.runner(0).status)


def test_normal_close_stops_saves_and_offers_no_resume(tmp_path, server):
    session = open_session(tmp_path, server)
    session.start_run("T1", 0, "test", Program((discharge(),)), LIMITS)
    wait_until(server.output_on, 5)
    with pytest.raises(AlreadyRunningError):
        open_session(tmp_path, server)
    time.sleep(2)
    report = session.close()
    assert report.all_saved and not report.testers_not_confirmed_off
    assert not server.output_on()
    run, samples = saved_run(tmp_path)
    assert run.state is RunState.STOPPED_BY_USER and samples >= 4
    again = open_session(tmp_path, server)
    assert again.interrupted_runs() == []
    again.close()


def test_killed_app_is_stopped_by_the_watchdog_and_can_resume(tmp_path, server):
    child = start_child(tmp_path, server, "run")
    time.sleep(3)
    child.kill()
    killed_at = time.monotonic()
    wait_until(lambda: not server.output_on(), 10)
    assert time.monotonic() - killed_at < 8  # far sooner than the tester's own 30 s
    run, samples = saved_run(tmp_path)
    assert run.state is RunState.RUNNING and samples >= 3

    session = open_session(tmp_path, server)
    (run,) = session.interrupted_runs()
    session.load_interrupted(run.id)
    wait_until(lambda: session.check_cell(run) is not None, 5)
    assert session.check_cell(run) is CellCheck.OK
    wait_until(lambda: status(session).phase is Phase.PAUSED, 5)
    time.sleep(1)
    assert not server.output_on()
    before = status(session).progress.capacity_ah
    session.resume("T1", 0)
    wait_until(server.output_on, 5)
    time.sleep(2)
    assert status(session).progress.capacity_ah > before > 0
    session.close()
    assert not server.output_on()


def test_hung_app_is_ended_and_the_tester_stopped(tmp_path, server):
    child = start_child(tmp_path, server, "hang")
    child.wait(25)
    wait_until(lambda: not server.output_on(), 10)
    log = (tmp_path / "watchdog.log").read_text(encoding="utf-8")
    assert "hung" in log
    wait_until(lambda: "all outputs off" in (tmp_path / "watchdog.log").read_text("utf-8"), 10)


def test_failed_start_leaves_no_run_behind(tmp_path, server):
    session = open_session(tmp_path, server)
    with pytest.raises(Exception, match="current_out_of_range"):
        session.start_run("T1", 0, "test", Program((discharge(9),)), LIMITS)
    session.close()
    with pytest.raises(KeyError):
        saved_run(tmp_path)


def test_dead_watchdog_is_started_again(tmp_path, server):
    session = open_session(tmp_path, server)
    first = session._watchdog._process
    first.kill()
    wait_until(lambda: session._watchdog.alive and session._watchdog._process is not first, 10)
    session.close()
    session._watchdog._process.wait(5)

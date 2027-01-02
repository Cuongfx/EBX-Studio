"""The live view follows a run that another part of the program writes."""

import os
import time
from datetime import UTC, datetime, timedelta

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest
from PySide6.QtCore import QLocale
from PySide6.QtWidgets import QApplication

from ebx_studio.core.c_rate import Amps
from ebx_studio.core.cell_level import cell_level
from ebx_studio.core.conditions import StepProgress
from ebx_studio.core.faults import Fault, FaultCode
from ebx_studio.core.models import ChannelReading
from ebx_studio.core.program import ChargeStep, DischargeStep, Program, RestStep
from ebx_studio.core.protection import ChannelLimits
from ebx_studio.core.run_types import EndReason, Phase, RunStatus, StepResult
from ebx_studio.liveview.reader import look
from ebx_studio.liveview.window import LiveWindow, cell_level_of
from ebx_studio.storage import database
from ebx_studio.storage import run_repository as repository
from ebx_studio.storage.run_repository import RunState
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.theme import LIGHT

STEPS = (
    ChargeStep(Amps(8), 3.65, Amps(0.08)),
    RestStep(600),
    DischargeStep(Amps(10), 2.0),
)
PROGRAM = Program(STEPS, 4.0)
LIMITS = ChannelLimits(1.9, 3.7, 10, 10)


class Writer:
    """Writes a run the way the app does."""

    def __init__(self, folder, name="A", began_s_ago=60.0, program=PROGRAM):
        self.path = folder / "runs.sqlite"
        self.db = database.open_for_writing(self.path)
        self.at = datetime.now(UTC) - timedelta(seconds=began_s_ago)
        self.run = repository.create_run(self.db, "T", 0, name, program, LIMITS, self.at)

    def reading(self, step, current_a, volts=3.4, ah=0.0, phase=Phase.RUNNING, after_s=0.5):
        self.at += timedelta(seconds=after_s)
        mode = PROGRAM.command_for(STEPS[step]).mode if current_a else None
        reading = ChannelReading(bool(current_a), abs(current_a), volts, ah, 0.0, mode)
        progress = StepProgress(1.0, ah, ah * 3, volts, abs(current_a))
        status = RunStatus(phase, step, {}, progress, None)
        repository.add_sample(self.db, self.run, self.at, reading, status)

    def end_step(self, step, ah, reason=EndReason.CUTOFF):
        result = StepResult(step, {}, reason, StepProgress(1.0, ah, ah * 3, 3.4))
        repository.add_step_result(self.db, self.run, self.at, result)


@pytest.fixture
def writer(tmp_path):
    made = Writer(tmp_path)
    yield made
    made.db.close()


@pytest.fixture
def window(tmp_path):
    QLocale.setDefault(QLocale.c())
    app = QApplication.instance() or QApplication([])
    opened = LiveWindow(tmp_path, Texts("en"), LIGHT)
    opened.show()

    def until(condition):
        opened._look()
        end = time.monotonic() + 5
        while not condition():
            assert time.monotonic() < end, "timed out"
            app.processEvents()
            time.sleep(0.005)

    opened.until = until
    yield opened
    opened._timer.stop()
    while opened._looking:
        app.processEvents()
    opened.close()


def test_new_readings_are_added_once(writer):
    writer.reading(0, 8, ah=1)
    first = look(writer.path, None, None).followed
    assert first.curve.voltage_v == [3.4]
    writer.reading(0, 8, 3.5, ah=2)
    second = look(writer.path, None, first).followed
    third = look(writer.path, None, second).followed
    assert second.curve.voltage_v == third.curve.voltage_v == [3.4, 3.5]
    assert third.latest.capacity_ah == 2
    assert third.curve == look(writer.path, None, None).followed.curve


def test_a_running_test_comes_before_a_newer_one_that_ended(writer, tmp_path):
    newer = Writer(tmp_path, "B")
    repository.set_state(newer.db, newer.run, RunState.FINISHED, newer.at)
    newer.db.close()
    assert look(writer.path, None, None).followed.run.id == writer.run
    assert look(writer.path, newer.run, None).followed.run.id == newer.run


def test_the_level_is_known_after_a_full_charge(writer):
    def now():
        found = look(writer.path, None, None).followed
        return cell_level_of(found)

    writer.reading(0, 8, ah=1)
    assert (now().fraction, now().known) == (0.25, False)
    writer.end_step(0, 2.0)
    writer.reading(0, 0, ah=2.0, phase=Phase.WAIT_OFF)  # the ended step is not counted twice
    assert (now().fraction, now().known) == (1.0, True)
    writer.reading(2, -10, 3.0, ah=1)
    assert (now().fraction, now().known) == (0.75, True)
    writer.end_step(2, 3.7)
    assert now().fraction == 0


def test_without_a_capacity_there_is_no_level():
    assert cell_level(Program(STEPS), (), None) is None


def test_the_window_follows_a_run(window, writer):
    writer.reading(0, 8, ah=1, after_s=59)
    window.until(lambda: window._tiles["current"].text() == "+8.00 A")
    assert "Charging  ·  CC" in window._state.text()
    assert window._battery._flow == 1
    assert not window._warning.isVisible()
    writer.reading(0, 3, 3.65, ah=2)
    window.until(lambda: "CV" in window._state.text())
    writer.end_step(0, 2.0)
    writer.reading(1, 0, phase=Phase.RESTING)
    window.until(lambda: "Resting" in window._state.text())
    assert window._battery._flow == 0
    assert window._results.rowCount() == 1
    writer.reading(2, -10, 3.0, ah=1)
    window.until(lambda: "Discharging" in window._state.text())
    assert window._battery._flow == -1
    assert window._steps.currentRow() == 2
    fault = Fault(FaultCode.OVER_TIME, actual=10, limit=5)
    repository.add_fault(writer.db, writer.run, writer.at, fault)
    window.until(lambda: "Fault" in window._state.text())
    assert "Took too long" in window._warning.text()
    assert window._battery._flow == 0


def test_it_says_when_nothing_new_comes(window, writer):
    writer.reading(0, 8, ah=1)  # about a minute ago
    window.until(lambda: "No new reading" in window._warning.text())
    assert window._battery._flow == 0
    writer.reading(0, 0, phase=Phase.PAUSED)  # nothing is saved while it is paused
    window.until(lambda: not window._warning.isVisible())


def test_an_empty_folder_and_a_finished_run(window, tmp_path):
    window.until(lambda: window._empty.isVisible())
    writer = Writer(tmp_path)
    writer.reading(len(STEPS) - 1, 0)
    repository.set_state(writer.db, writer.run, RunState.FINISHED, writer.at)
    window.until(lambda: "Finished" in window._state.text())
    assert not window._empty.isVisible()
    writer.db.close()

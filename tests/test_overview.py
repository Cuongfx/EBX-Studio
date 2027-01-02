"""All channels in one window, fed by an app with a simulated tester."""

import os
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest
from PySide6.QtCore import QLocale
from PySide6.QtWidgets import QApplication

from ebx_studio.app.demo import DemoPorts
from ebx_studio.app.session import Session, TesterConfig
from ebx_studio.core.c_rate import Amps
from ebx_studio.core.program import ChargeStep, DischargeStep, Program
from ebx_studio.core.protection import ChannelLimits
from ebx_studio.device.profiles import EBC_X0510A
from ebx_studio.liveview import overview
from ebx_studio.liveview.overview import OverviewWindow
from ebx_studio.liveview.test_status import TestState, set_line
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.theme import LIGHT

WIDE = ChannelLimits(1.0, 4.5, 10)


@pytest.fixture
def opened(tmp_path):
    QLocale.setDefault(QLocale.c())
    app = QApplication.instance() or QApplication([])
    window = OverviewWindow(tmp_path, Texts("en"), LIGHT)
    window.show()

    def until(condition, seconds=15):
        end = time.monotonic() + seconds
        while not condition():
            assert time.monotonic() < end, "timed out"
            app.processEvents()
            time.sleep(0.005)

    window.until = until
    yield window
    window.close()
    for detail in window._details:
        detail._timer.stop()
        detail.close()
    while window._looking or any(detail._looking for detail in window._details):
        app.processEvents()


def test_it_follows_every_channel(opened, tmp_path, monkeypatch):
    opened.until(lambda: "No readings yet" in opened._warning.text())
    config = TesterConfig("T", "DEMO1", EBC_X0510A)
    session = Session(tmp_path, [config], lambda *_: None, print, DemoPorts().open)
    try:
        opened.until(lambda: len(opened._tiles) == 8)
        one, two, seven, empty = (opened._tiles["T", n] for n in (0, 1, 6, 7))
        opened.until(lambda: "Ready" in seven._state.text())  # no test, but it is read
        assert seven._voltage.text() != "– V" and "No cell" in empty._state.text()
        charge = Program((ChargeStep(Amps(2), 3.65, Amps(0.1)),), 4.0)
        discharge = Program((DischargeStep(Amps(1), 2.0),), 4.0)
        session.start_run("T", 0, "up", charge, WIDE)
        session.start_run("T", 1, "down", discharge, WIDE)
        opened.until(lambda: one._current.text() == "+2.00 A" and two._current.text() == "-1.00 A")
        opened.until(lambda: one._battery._flow > 0 > two._battery._flow)
        opened.until(lambda: one._name.text() == "up" and "1/1" in two._step.text())
        assert "Charging" in one._state.text() and "Discharging" in two._state.text()
        assert one._level.text() == "Level ?"  # nobody knows how full the cell was
        assert not opened._warning.isVisible()
        one.opened.emit(one._run_id)
        detail = opened._details[0]
        opened.until(lambda: "up" in detail._name.text())
        # The tester is no longer read, as when the app dies.
        monkeypatch.setattr(overview, "SILENT_S", -1.0)
        opened.until(lambda: "no new reading" in opened._warning.text())
        assert one._battery._flow == 0 and "Disconnected" in one._state.text()
        assert one._voltage.text() != "– V"
    finally:
        session.close()
    opened.until(lambda: "was closed" in opened._warning.text())


def test_it_lists_the_tests(opened, tmp_path):
    assert not opened._side.isVisible()
    set_line(tmp_path, "A3", TestState.RUNNING, "Charge 0.5 A")
    opened.until(lambda: opened._side.isVisible())
    texts = [opened._lines.itemAt(at).widget().text() for at in range(2)]
    assert texts == ["▶  A3", "Charge 0.5 A"]

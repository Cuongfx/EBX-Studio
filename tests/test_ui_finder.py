"""The app finds its tester by itself."""
# ruff: noqa: F811

import pytest
from test_ui import click, open_app, qt, slot_errors, wait  # noqa: F401 - fixtures

from ebx_studio.app.events import LinkState
from ebx_studio.device.finder import Scan
from ebx_studio.storage.settings import SavedTester, SettingsStore
from ebx_studio.ui import tester_finder


@pytest.fixture
def desk(monkeypatch, tmp_path):
    """The ports with a tester; the simulated one stands for a real one."""
    ports = {"DEMO1"}

    class Scanner:
        def scan(self, in_use):
            return Scan(frozenset(ports), tuple(sorted(ports - set(in_use))))

    monkeypatch.setattr(tester_finder, "PortScanner", Scanner)
    monkeypatch.setattr(tester_finder, "SEARCH_EVERY_MS", 50)
    return ports


def save(folder, *testers):
    folder.mkdir()
    store = SettingsStore(folder / "settings.json")
    store.save(type(store.current)(testers=testers))


def saved(app):
    return [(it.name, it.port) for it in app.context.settings.current.testers]


def connected(app, name):
    return app.context.store.link(name) is LinkState.CONNECTED


def test_a_tester_on_another_port_is_followed(open_app, desk, tmp_path):
    folder = tmp_path / "data"
    save(folder, SavedTester("Mine", "COM_GONE"))
    app = open_app(folder)
    wait(lambda: saved(app) == [("Mine", "DEMO1")] and connected(app, "Mine"), 30)
    assert app.window._dashboard._found.isHidden()


def test_a_new_tester_waits_for_a_click(open_app, desk):
    app = open_app()
    banner = app.window._dashboard._found
    wait(lambda: not banner.isHidden())
    assert saved(app) == []  # connecting stops channels, so the user decides
    click(banner, "Dùng máy này")
    wait(lambda: connected(app, "EBC-X 1"))
    assert saved(app) == [("EBC-X 1", "DEMO1")]
    wait(lambda: banner.isHidden())


def test_with_two_lost_testers_it_does_not_guess(open_app, desk, tmp_path):
    folder = tmp_path / "data"
    testers = SavedTester("A", "COM_GONE"), SavedTester("B", "COM_GONE2")
    save(folder, *testers)
    app = open_app(folder)
    wait(lambda: not app.window._dashboard._found.isHidden())
    assert saved(app) == [("A", "COM_GONE"), ("B", "COM_GONE2")]


def test_a_test_that_lost_its_tester_is_not_stopped_unasked(
    open_app,
    desk,
    tmp_path,
    monkeypatch,
):
    folder = tmp_path / "data"
    save(folder, SavedTester("Mine", "COM_GONE"))
    monkeypatch.setattr("ebx_studio.ui.live_store.LiveStore.active_runs", lambda *_: 1)
    app = open_app(folder)
    text = app.window._dashboard._found_text
    wait(lambda: "bài chạy dở" in text.text())
    assert saved(app) == [("Mine", "COM_GONE")]
    monkeypatch.undo()

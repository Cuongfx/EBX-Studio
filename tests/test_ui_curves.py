"""The window for curves, used with the mouse."""

import os
import sys
import time
from dataclasses import replace
from types import SimpleNamespace

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest
from curve_data import add_steps, saved
from PySide6.QtCore import QEvent, QLocale, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QPushButton

from ebx_studio.analysis.pieces import Axis, Show
from ebx_studio.storage.database import open_for_writing
from ebx_studio.storage.settings import SettingsStore
from ebx_studio.ui.application import Application
from ebx_studio.ui.background import Background
from ebx_studio.ui.channel import page as channel_module
from ebx_studio.ui.curves import window as window_module
from ebx_studio.ui.curves.quantities import Quantity
from ebx_studio.ui.curves.save import with_names
from ebx_studio.ui.curves.selection import Compare
from ebx_studio.ui.curves.window import CurveWindow
from ebx_studio.ui.history import detail as detail_module
from ebx_studio.ui.history.detail import RunDetail
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.live_store import LiveStore
from ebx_studio.ui.main_window import MainWindow
from ebx_studio.ui.theme import LIGHT


@pytest.fixture(scope="module")
def qt():
    QLocale.setDefault(QLocale.c())
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def slot_errors(monkeypatch):
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *error: errors.append(error))
    yield errors
    assert not errors


@pytest.fixture
def context(qt, tmp_path):
    def fail(error):
        raise error

    return SimpleNamespace(
        background=Background(fail),
        database=tmp_path / "runs.sqlite",
        texts=Texts("en"),
        palette=LIGHT,
        store=LiveStore(),
    )


@pytest.fixture
def open_window(context):
    opened = []

    def make(run_ids):
        window = CurveWindow(context, run_ids)
        window.show()
        opened.append(window)
        wait(lambda: window._lines)
        settle()
        return window

    yield make
    for window in opened:
        window.close()


def wait(condition, seconds=10):
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "timed out"
        settle(0.01)


def settle(seconds=0.05):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.002)


def pick(choice, value):
    choice.setCurrentIndex(choice.findData(value))
    settle()


def spot(window, x, y, quantity=Quantity.VOLTAGE) -> QPoint:
    """Where a point of the curves is on the screen."""
    box = window._chart._plots[quantity].vb
    scene = box.mapViewToScene(QPointF(x, y))
    return window._chart._area.mapFromScene(scene)


def drag(window, start: QPoint, end: QPoint) -> None:
    target, none = window._chart._area.viewport(), Qt.KeyboardModifier.NoModifier
    QTest.mousePress(target, Qt.MouseButton.LeftButton, none, start)
    for part in (0.3, 0.6, 1.0):
        QTest.mouseMove(target, start + (end - start) * part)
        settle(0.03)
    QTest.mouseRelease(target, Qt.MouseButton.LeftButton, none, end)
    settle()


def wheel(window, at: QPoint, modifier=Qt.KeyboardModifier.NoModifier) -> None:
    target = window._chart._area.viewport()
    event = QWheelEvent(
        QPointF(at), target.mapToGlobal(QPointF(at)), QPoint(), QPoint(0, 120),
        Qt.MouseButton.NoButton, modifier, Qt.ScrollPhase.NoScrollPhase, False,
    )  # fmt: skip
    QApplication.sendEvent(target, event)
    settle()


def double_click(window, at: QPoint) -> None:
    """In the order Windows sends it; QTest puts one press too many before it."""
    target, left = window._chart._area.viewport(), Qt.MouseButton.LeftButton
    QTest.mouseClick(target, left, pos=at)
    event = QMouseEvent(
        QEvent.Type.MouseButtonDblClick, QPointF(at), target.mapToGlobal(QPointF(at)),
        left, left, Qt.KeyboardModifier.NoModifier,
    )  # fmt: skip
    QApplication.sendEvent(target, event)
    QTest.mouseRelease(target, left, pos=at)
    settle()


def height(window, quantity=Quantity.VOLTAGE):
    low, high = window._chart._plots[quantity].vb.viewRange()[1]
    return high - low


def width(window):
    low, high = window._chart.x_range
    return high - low


def test_sweeping_over_an_area_zooms_into_it_and_back(context, open_window):
    window = open_window(saved(context.database))
    drag(window, spot(window, 20, 3.40), spot(window, 50, 3.25))
    low, high = window._chart.x_range
    assert (low, high) == pytest.approx((20, 50), abs=1)
    assert height(window) == pytest.approx(0.15, abs=0.02)
    # The other chart keeps showing the whole height of what is now in view.
    assert height(window, Quantity.CURRENT) > 7
    wait(lambda: window._controls.back.isEnabled())
    window._controls.back.click()
    settle()
    assert width(window) > 89
    window._controls.forward.click()
    settle()
    assert window._chart.x_range == pytest.approx((low, high), abs=0.5)
    double_click(window, spot(window, 35, 3.3))
    wait(lambda: width(window) > 89)


def test_the_wheel_zooms_both_ways_or_only_one(context, open_window):
    window = open_window(saved(context.database))
    at = spot(window, 45, 3.3)
    sizes = width(window), height(window)
    wheel(window, at, Qt.KeyboardModifier.ControlModifier)
    assert width(window) < sizes[0]
    sizes = width(window), height(window)
    wheel(window, at, Qt.KeyboardModifier.ShiftModifier)
    assert width(window) == pytest.approx(sizes[0]) and height(window) < sizes[1]
    sizes = width(window), height(window)
    wheel(window, at)
    assert width(window) < sizes[0] and height(window) < sizes[1]


def test_moving_and_the_strip(context, open_window):
    window = open_window(saved(context.database))
    window._chart.show_x(20, 50)
    window._controls.pan.click()
    drag(window, spot(window, 40, 3.3), spot(window, 30, 3.3))
    assert window._chart.x_range[0] == pytest.approx(29.4, abs=1)
    window._strip._frame.setRegion((5, 25))
    settle()
    assert window._chart.x_range == pytest.approx((5, 25))


def test_a_step_is_jumped_to(context, open_window):
    window = open_window(saved(context.database))
    step = window._side.topLevelItem(1).child(2)
    assert step.text(0) == "3. Discharge"
    window._side.itemClicked.emit(step, 0)
    settle()
    assert window._chart.x_range == pytest.approx((50, 59), abs=0.5)


def test_measuring_from_a_to_b(context, open_window):
    window = open_window(saved(context.database))
    window._controls.markers.click()
    window._chart.markers.place(0, 8)
    text = window._readings.text
    assert "From A to B" in text and "0.008 Ah" in text and "+8 mV" in text
    # Dragging A moves it, not the curves.
    before = window._chart.x_range
    drag(window, spot(window, 0, 3.35), spot(window, 5, 3.35))
    assert window._chart.markers.at[0] == pytest.approx(5, abs=0.5)
    assert window._chart.x_range == pytest.approx(before)
    window._controls.markers.click()
    assert "Part in view" in window._readings.text


def test_cycles_are_compared_over_time_and_ah(context, open_window, monkeypatch):
    window = open_window(saved(context.database, cycles=10))
    pick(window._controls.compare, Compare.CYCLES)
    assert len(window._lines) == 8  # as many as there are colours
    assert window._selection.cycles[0] == (1,) and window._selection.cycles[-1] == (10,)
    assert window._chart.x_range[1] < 35
    told = []
    monkeypatch.setattr(window_module, "tell", lambda *a, **k: told.append(a[2]))
    free = next(
        row
        for row in map(window._side.topLevelItem, range(10))
        if row.checkState(0) is Qt.CheckState.Unchecked
    )
    free.setCheckState(0, Qt.CheckState.Checked)
    settle()
    assert told and len(window._lines) == 8
    window._side.topLevelItem(0).setCheckState(0, Qt.CheckState.Unchecked)
    settle()
    assert len(window._lines) == 7
    pick(window._controls.axis, Axis.CAPACITY)
    assert len(window._lines) == 14
    pick(window._controls.steps, Show.DISCHARGE)
    assert len(window._lines) == 7
    assert window._chart.x_range[1] < 0.02


def test_channels_that_ran_together_are_compared(context, open_window):
    run_ids = saved(context.database, channels=3)
    window = open_window([run_ids[1]])
    assert window._controls.run.count() == 3
    pick(window._controls.compare, Compare.RUNS)
    wait(lambda: len(window._lines) == 3)
    assert [line.name for line in window._lines] == ["Channel 1", "Channel 2", "Channel 3"]
    window._controls.cycle.setCurrentIndex(2)
    settle()
    assert window._selection.cycle == (2,)
    assert window._lines[0].piece.first == 30


def test_a_running_test_is_followed_until_it_is_zoomed(context, open_window):
    (run_id,) = saved(context.database, cycles=1, running=True)
    window = open_window([run_id])
    live = window._controls.live
    assert live.isChecked()

    def go_on(begin, done):
        db = open_for_writing(context.database)
        add_steps(db, run_id, begin, [(0, done), (1, done), (2, done)])
        db.commit()
        db.close()
        points = len(window._lines[0].piece.x)
        window._refresh()
        wait(lambda: len(window._lines[0].piece.x) == points + 30)
        settle()

    go_on(3, 1)
    assert window._chart.x_range[1] >= 59
    window._chart.show_x(10, 20)
    settle()
    assert not live.isChecked()
    still = window._chart.x_range
    go_on(6, 2)
    assert window._chart.x_range == pytest.approx(still)
    live.click()
    settle()
    assert window._chart.x_range[1] == pytest.approx(89)
    assert width(window) == pytest.approx(still[1] - still[0])


def test_one_quantity_is_always_left_and_all_can_be_shown(context, open_window):
    window = open_window(saved(context.database))
    boxes = window._controls._boxes
    for box in boxes.values():
        box.setChecked(True)
    settle()
    assert list(window._chart._plots) == list(Quantity)
    for box in boxes.values():
        box.setChecked(False)
    settle()
    assert len(window._chart._plots) == 1


def test_picture_and_points_are_saved(context, open_window, monkeypatch, tmp_path):
    window = open_window(saved(context.database))
    for name, press in (
        ("a.png", window._controls.picture),
        ("a.csv", window._controls.points),
    ):
        target = tmp_path / name
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, to=target: (str(to), ""))
        press.click()
        wait(lambda to=target: to.exists() and to.stat().st_size > 1000)
        wait(lambda to=target: str(to) in window.statusBar().currentMessage())


@pytest.mark.parametrize(("compare", "names"), [(None, 0), (Compare.CYCLES, 3), (Compare.RUNS, 2)])
def test_a_picture_names_what_is_compared(context, open_window, compare, names):
    window = open_window(saved(context.database, channels=2)[:1])
    if compare:
        pick(window._controls.compare, compare)
        wait(lambda: len({line.group for line in window._lines}) == names)
    plain = window._chart.grab()
    picture = with_names(plain, window._lines, LIGHT)
    assert (picture.height() > plain.height()) == bool(names)
    image, found = picture.toImage(), set()
    for y in range(plain.height(), image.height()):
        found |= {image.pixelColor(x, y).name() for x in range(image.width())}
    colors = {line.color for line in window._lines if line.group}
    assert len(colors) == names
    assert {color.lower() for color in colors} <= found


def test_a_deleted_run_says_so(context):
    saved(context.database)
    window = CurveWindow(context, [99])
    window.show()
    wait(lambda: "deleted" in window._note.text())
    window.close()


def expand_button(widget):
    return next(b for b in widget.findChildren(QPushButton) if b.text() == "Expand")


def test_expand_in_history_opens_the_chosen_runs(context, monkeypatch):
    asked, told = [], []
    monkeypatch.setattr(detail_module, "tell", lambda _, __, text: told.append(text))
    detail = RunDetail(context)
    detail.expand_requested.connect(asked.append)
    expand = [b for b in detail.findChildren(QPushButton) if b.text() == "Expand"]
    assert len(expand) == 3
    expand[0].click()
    assert not asked
    assert told == ["Choose a run to look at."]
    detail._runs = [SimpleNamespace(id=4), SimpleNamespace(id=7)]
    expand[1].click()
    assert asked == [[4, 7]]
    detail._runs = []


@pytest.fixture
def open_app(qt, tmp_path, monkeypatch):
    """The whole app on data that an earlier session left: nothing has run since."""
    opened = []
    monkeypatch.setattr(qt, "exit", lambda code: None)

    def make(channels):
        store = SettingsStore(tmp_path / "settings.json")
        store.save(replace(store.current, language="en"))
        if channels:
            saved(tmp_path / "runs.sqlite", channels)
        app = Application(qt, tmp_path)
        app.window.show()
        opened.append(app)
        return app

    yield make
    for app in opened:
        app.window.let_go()
        app.context.session.close()
        app.window.hide()


def test_expand_after_a_restart_opens_the_latest_run_of_the_channel(open_app):
    window = open_app(channels=2).window
    window._open_channel("T", 1)
    QTest.mouseClick(expand_button(window._channel), Qt.MouseButton.LeftButton)
    wait(lambda: window._curve_windows)
    (curves,) = window._curve_windows
    assert curves.run_ids == [2]
    assert curves.isVisible()
    wait(lambda: curves._lines)


def test_expand_opens_the_run_that_goes_on(open_app):
    app = open_app(channels=2)
    app.context.store.channel("T", 1).run_id = 1
    app.window._open_channel("T", 1)
    expand_button(app.window._channel).click()
    assert app.window._curve_windows[0].run_ids == [1]


def test_expand_says_so_if_the_channel_never_ran(open_app, monkeypatch):
    told = []
    monkeypatch.setattr(channel_module, "tell", lambda _, __, text: told.append(text))
    window = open_app(channels=0).window
    window._open_channel("T", 0)
    expand_button(window._channel).click()
    wait(lambda: told)
    assert told == ["This channel has no saved run."]
    assert not window._curve_windows


def test_a_window_is_opened_once_and_closed_with_the_app(context):
    saved(context.database)
    main = SimpleNamespace(
        _context=context, _curve_windows=[], _finder=SimpleNamespace(stop=lambda: None)
    )
    main._forget_curves = lambda: main._curve_windows.clear()
    MainWindow.open_curves(main, [1])
    MainWindow.open_curves(main, [1])
    assert len(main._curve_windows) == 1
    MainWindow.let_go(main)
    assert not main._curve_windows

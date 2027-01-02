"""The real window, hidden, driving a simulated tester."""

import json
import os
import shutil
import sqlite3
import string
import subprocess
import sys
import threading
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import numpy as np
import pytest
from PySide6.QtCore import QLocale, QModelIndex, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFormLayout, QPushButton

import ebx_studio
from ebx_studio.core.blocks import HppcStep, Level, OcvStep, Pulse, PulseStep, SocStep
from ebx_studio.core.c_rate import Amps
from ebx_studio.core.expand import expand
from ebx_studio.core.profile import CurrentProfile
from ebx_studio.core.program import ChargeStep, DischargeStep, LoopStep, Program, RestStep
from ebx_studio.core.run_types import Checkpoint, EndReason, Phase
from ebx_studio.exporters.tf_file import tf_bytes
from ebx_studio.importers.tf_file import read_tf
from ebx_studio.storage import database
from ebx_studio.storage import run_repository as repository
from ebx_studio.storage.assignments import Assignment
from ebx_studio.storage.export_csv import export_run
from ebx_studio.storage.history import History
from ebx_studio.storage.run_repository import RunState
from ebx_studio.storage.settings import DEFAULT_CELL, Settings, SettingsStore
from ebx_studio.templates.tf_parts import Parts, to_commands
from ebx_studio.ui import application, channel_actions, export, main_window
from ebx_studio.ui.application import Application
from ebx_studio.ui.background import Background
from ebx_studio.ui.channel.goto_dialog import GotoDialog
from ebx_studio.ui.channel.run_editor import RunEditor
from ebx_studio.ui.channel_menu import channel_menu
from ebx_studio.ui.channel_state import ChannelState
from ebx_studio.ui.charts import with_gaps
from ebx_studio.ui.dashboard import name_field, program_choices, run_dialog
from ebx_studio.ui.dashboard.recovery_dialog import RecoveryDialog
from ebx_studio.ui.dashboard.start_dialog import StartDialog
from ebx_studio.ui.describe import progress, step_detail
from ebx_studio.ui.history import page as history_page
from ebx_studio.ui.i18n import texts
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.program import library_dialog as library_dialog_module
from ebx_studio.ui.program import page as program_page
from ebx_studio.ui.program import shelf
from ebx_studio.ui.program.block_forms import HppcForm, ProfileForm
from ebx_studio.ui.program.hppc_table import HppcTable
from ebx_studio.ui.program.library_dialog import LibraryDialog
from ebx_studio.ui.program.ocv_editor import OcvEditor
from ebx_studio.ui.program.pulse_editor import PulseEditor
from ebx_studio.ui.program.template_dialog import TemplateDialog
from ebx_studio.ui.program.tf_form import TfForm
from ebx_studio.ui.results_table import Lines, ResultRow, ResultsTable
from ebx_studio.ui.settings.cell_dialog import CellDialog
from ebx_studio.ui.step_colors import step_color
from ebx_studio.ui.theme import DARK, LIGHT
from ebx_studio.ui.widgets import CurrentBox, NumberBox, SampleBox

CHARGE = Program((ChargeStep(Amps(2), 3.65, Amps(0.1)), RestStep(5)))


@pytest.fixture(scope="module")
def qt():
    QLocale.setDefault(QLocale.c())
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def slot_errors(monkeypatch):
    """Qt swallows errors raised in slots, so they are collected here."""
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *error: errors.append(error))
    yield errors
    assert not errors


@pytest.fixture
def open_app(qt, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(qt, "exit", lambda code: None)

    def make(folder=tmp_path / "data"):
        settings = SettingsStore(folder / "settings.json")
        folder.mkdir(exist_ok=True)
        settings.save(replace(settings.current, language="vi"))
        app = Application(qt, folder)
        app.window.show()
        opened.append(app)
        return app

    yield make
    for app in opened:
        if not app._closing:
            app.context.session.close()
        app.window.hide()
    for left in qt.topLevelWidgets():  # such as the "closing" box: ``exit`` does nothing here
        left.close() if left.isModal() else left.hide()


def wait(condition, seconds=10):
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "timed out"
        QApplication.processEvents()
        time.sleep(0.005)


def answer(monkeypatch, reply=True):
    asked = []
    for module in (application, channel_actions, main_window):
        if hasattr(module, "ask"):
            monkeypatch.setattr(module, "ask", lambda *a, **k: asked.append(a[2]) or reply)
        if hasattr(module, "tell"):
            monkeypatch.setattr(module, "tell", lambda *a, **k: asked.append(a[2]))
    return asked


def confirm(monkeypatch, first=lambda dialog: None):
    """Press Start in the dialog that asks for the name."""
    seen = []

    def press(dialog):
        seen.append(dialog)
        first(dialog)
        click(dialog, "Bắt đầu")
        return dialog.result()

    monkeypatch.setattr(StartDialog, "exec", press)
    return seen


def click(widget, text):
    def buttons():
        named = [b for b in widget.findChildren(QPushButton) if b.text() == text]
        return [b for b in named if b.isEnabled() and not b.isHidden()]

    wait(lambda: len(buttons()) == 1, 2)  # a new button shows one event later
    buttons()[0].click()


def pick_cell(dialog, name=DEFAULT_CELL.name):
    dialog._cell.setCurrentText(name)


def start_demo_run(app, monkeypatch, channel=0):
    """As the user would: add the demo tester, choose the program, press start."""
    click(app.window._dashboard, "Dùng máy giả lập")
    tester = app.context.settings.current.testers[0].name
    card = app.window._dashboard._cards[tester, channel]
    wait(lambda: app.context.store.state(tester, channel) is ChannelState.READY)
    app.context.library.save("Sạc", CHARGE)

    def press_start(dialog):
        assert [n for n, box in dialog._boxes.items() if box.isChecked()] == [(tester, channel)]
        pick_cell(dialog)
        click(dialog, "Bắt đầu")

    monkeypatch.setattr(run_dialog.RunDialog, "exec", press_start)
    click(card, "Chọn quy trình…")
    wait(lambda: app.context.store.state(tester, channel) is ChannelState.CHARGING)
    return tester, card


def run_states(app):
    history = History(app.context.database)
    try:
        return [run.state for run in history.runs()]
    finally:
        history.close()


def test_both_languages_use_the_same_values():
    fields = [
        [{f for _, f, _, _ in string.Formatter().parse(text) if f} for text in pair]
        for pair in texts._TEXT.values()
    ]
    assert all(vi == en for vi, en in fields)


def test_background_results_come_back_on_the_ui_thread(qt):
    seen, errors = [], []
    background = Background(errors.append)
    background.run(threading.get_ident, lambda worker: seen.append((worker, threading.get_ident())))
    background.run(lambda: 1 / 0)
    wait(lambda: seen and errors)
    assert seen[0][0] != seen[0][1] == threading.get_ident()
    assert isinstance(errors[0], ZeroDivisionError)


def test_run_pause_resume_and_stop(open_app, monkeypatch):
    app = open_app()
    asked = answer(monkeypatch)
    tester, card = start_demo_run(app, monkeypatch)
    state = lambda: app.context.store.state(tester, 0)  # noqa: E731
    assert app.context.store.active_runs() == 1
    app.window._open_channel(tester, 0)
    page = app.window._channel
    wait(lambda: page._chart._seconds.size >= 3)  # keeps growing while it is drawn
    click(page, "Tạm dừng")
    wait(lambda: state() is ChannelState.PAUSED)
    assert "2.00 A" not in card._current.text()
    click(page, "Chạy tiếp")
    wait(lambda: state() is ChannelState.CHARGING)
    click(page, "Dừng")
    wait(lambda: state() is ChannelState.STOPPED)
    assert len(asked) == 1 and "Kênh 1" in asked[0]
    assert app.context.store.active_runs() == 0


def test_closing_asks_then_stops_and_saves(open_app, monkeypatch):
    app = open_app()
    start_demo_run(app, monkeypatch)
    asked = answer(monkeypatch, reply=False)
    app.window.close()
    wait(lambda: asked)
    assert not app._closing and app.window.isVisible()
    answer(monkeypatch, reply=True)
    app.window.close()
    wait(lambda: app._session_closed)
    assert run_states(app) == [RunState.STOPPED_BY_USER]


def test_windows_shutdown_stops_and_can_be_resumed(open_app, monkeypatch):
    app = open_app()
    tester, _ = start_demo_run(app, monkeypatch)
    live = app.context.store.channel(tester, 0)
    wait(lambda: live.sample.run.progress.elapsed_s > 1)
    elapsed = live.sample.run.progress.elapsed_s
    asked = answer(monkeypatch)
    began = time.monotonic()
    app._windows_is_ending(None)
    assert time.monotonic() - began < 4 and not asked
    assert run_states(app) == [RunState.INTERRUPTED]

    again = open_app()  # after the restart
    (run,) = again.context.session.interrupted_runs()
    assert not run.checkpoint.running and run.checkpoint.elapsed_s >= elapsed
    wait(lambda: again.context.store.state(tester, 0) is ChannelState.READY)
    again.context.session.load_interrupted(run.id)
    wait(lambda: again.context.store.state(tester, 0) is ChannelState.PAUSED)
    again.context.session.resume(tester, 0)
    wait(lambda: again.context.store.state(tester, 0) is ChannelState.CHARGING)
    assert again.context.store.channel(tester, 0).sample.run.progress.elapsed_s >= elapsed


def test_an_interrupted_run_is_restored_paused_then_resumed(open_app, monkeypatch, tmp_path):
    first = open_app()
    tester, _ = start_demo_run(first, monkeypatch)
    wait(lambda: len(first.context.store.channel(tester, 0).trace.seconds) >= 8)
    expected = first.context.store.channel(tester, 0).sample.run.progress.elapsed_s
    copy = tmp_path / "after_crash"  # what a sudden power cut would leave behind
    copy.mkdir()
    shutil.copy(first.context.database.parent / "settings.json", copy)
    source = sqlite3.connect(first.context.database)
    target = sqlite3.connect(copy / "runs.sqlite")
    source.backup(target)
    source.close()
    target.close()

    app = open_app(copy)
    answer(monkeypatch)
    wait(lambda: app.window._dashboard._banner.isVisible())
    wait(lambda: app.context.store.state(tester, 0) is ChannelState.READY)
    dialog = RecoveryDialog(app.context, app.context.session.interrupted_runs(), app.window)
    click(dialog, "Khôi phục")
    wait(lambda: app.context.store.state(tester, 0) is ChannelState.PAUSED)
    live = app.context.store.channel(tester, 0)
    assert live.sample.reading.output_off and live.run.name == "Sạc"
    # The chart goes on from what was drawn before.
    assert len(live.trace.seconds) >= 5 and live.trace.seconds[-1] > expected
    assert len(live.trace.breaks) == 1
    elapsed = live.sample.run.progress.elapsed_s
    assert expected - 1.6 <= elapsed <= expected + 1.1  # saved about once a second
    assert expected > 2
    click(app.window._dashboard._cards[tester, 0], "Chạy tiếp")
    wait(lambda: app.context.store.state(tester, 0) is ChannelState.CHARGING)
    assert app.context.store.channel(tester, 0).sample.run.progress.elapsed_s >= elapsed
    assert not app.context.restored


def test_resume_compares_the_cell_with_the_run_on_the_channel_only(open_app, monkeypatch):
    app = open_app()
    tester, card = start_demo_run(app, monkeypatch)
    asked = answer(monkeypatch)
    # Left behind by a run that was restored and then stopped.
    older = SimpleNamespace(id=app.context.store.channel(tester, 0).run_id + 1)
    app.context.restored[tester, 0] = older
    monkeypatch.setattr(app.context.session, "check_cell", lambda run: pytest.fail("compared"))
    click(card, "Tạm dừng")
    wait(lambda: app.context.store.state(tester, 0) is ChannelState.PAUSED)
    click(card, "Chạy tiếp")
    wait(lambda: app.context.store.state(tester, 0) is ChannelState.CHARGING)
    assert not asked and not app.context.restored


def test_language_and_theme_change_keeps_the_run_and_the_draft(open_app, monkeypatch):
    app = open_app()
    tester, _ = start_demo_run(app, monkeypatch)
    app.window._program._load("Nháp", CHARGE, saved=False)
    old = app.window
    app.window._settings._set_look(language="en", dark=True)
    wait(lambda: app.window is not old)
    assert app.context.texts("stop") == "Stop"
    assert app.window._program._name.text() == "Nháp"
    before = len(app.context.store.channel(tester, 0).trace.seconds)
    wait(lambda: len(app.context.store.channel(tester, 0).trace.seconds) > before + 1)
    assert app.context.store.channel(tester, 0).sample.run.phase is Phase.RUNNING


def test_editing_steps(open_app):
    page = open_app().window._program
    for kind in ("charge", "rest", "discharge", "loop"):
        page._add(kind)
    assert [type(s) for s in page._draft.program.steps] == [
        ChargeStep,
        RestStep,
        DischargeStep,
        LoopStep,
    ]
    model = page._list.model()
    assert model.moveRow(QModelIndex(), 0, QModelIndex(), 2)  # what dragging does
    wait(lambda: isinstance(page._draft.program.steps[1], ChargeStep))
    assert page._list.count() == 4 and page._draft.program.steps[3] == LoopStep(1, 2)
    page._pick(1)
    page._form._update(current=Amps(12))
    assert "10 A" in page._problems.text()
    page._form._update(current=Amps(1))
    assert not page._problems.text()


def test_each_hppc_row_is_set_on_its_own(qt):
    form = HppcForm(DEFAULT_CELL, Texts("vi"))
    table = form._table
    table._count.setValue(2)
    # Level 2 is rows 3 to 5: discharge pulse, charge pulse, SOC step.
    for row, current, volts, seconds, rest in ((3, 0.25, 2.5, 18, 40), (5, 0.5, 2.4, 700, 900)):
        table._table.cellWidget(row, 2).number.setValue(current)
        for column, value in enumerate((volts, seconds, rest), 3):
            table._table.cellWidget(row, column).setValue(value)
    table._table.selectRow(2)
    table._add_pulse()  # one more charge pulse in level 1 only
    steps = expand(form.build()).steps
    kinds = "".join("C" if isinstance(s, ChargeStep) else "D" for s in steps[::2])
    assert kinds == "C" + "DCCD" + "DCD"
    changed = [s for s in steps if isinstance(s, DischargeStep)]
    assert [(s.current.value, s.cutoff_v, s.end_when[0].criteria[0].value) for s in changed] == [
        (1, 2.0, 10),
        (1, 2.0, 360),
        (0.25, 2.5, 18),
        (0.5, 2.4, 700),
    ]
    assert [steps[steps.index(s) + 1] for s in changed[2:]] == [RestStep(40), RestStep(900)]


def test_tab_takes_the_typed_number_and_leaves_the_box_in_the_hppc_table(qt):
    form = HppcForm(DEFAULT_CELL, Texts("en"))
    form.show()
    form.activateWindow()
    qt.processEvents()
    table = form._table
    current = table._table.cellWidget(0, 2)
    current.number.setFocus()
    assert current.number.hasFocus()
    current.number.selectAll()
    QTest.keyClicks(current.number, "2")
    QTest.keyClick(current.number, Qt.Key.Key_Tab)
    assert not current.number.hasFocus()
    assert table.step.levels[0].pulses[0].current.value == 2
    form.close()


def test_a_second_copy_says_so_in_the_chosen_language(qt, open_app, tmp_path, monkeypatch):
    app = open_app()
    app.context.settings.save(Settings(language="en"))
    told = answer(monkeypatch)
    assert application.run(qt, tmp_path / "data") == 1
    assert told == ["EBX Studio is already running."]


def test_profile_form_asks_what_the_file_does_not_say(qt, tmp_path):
    form = ProfileForm(DEFAULT_CELL, Texts("en"))
    with pytest.raises(ValueError, match="Choose a file"):
        form.build()
    file = tmp_path / "p.txt"
    file.write_text("".join(f"{s}\t{1 + s // 10}\n" for s in range(20)))
    form.load(file)
    assert (
        "20 points" in form._editor._summary.text() and "2 segments" in form._editor._summary.text()
    )
    with pytest.raises(ValueError, match="positive"):
        form.build()
    form._editor._unit.setCurrentIndex(0)
    form._editor._sign.setCurrentIndex(0)
    steps = expand(form.build()).steps
    assert [(type(s), s.current) for s in steps] == [
        (DischargeStep, Amps(1)),
        (DischargeStep, Amps(2)),
    ]
    file.write_text("0\t1\n1\tx\n")
    form.load(file)
    assert form._editor._summary.text() == "Line 2: not a number."
    with pytest.raises(ValueError):
        form.build()


def test_the_process_ends_after_the_window_is_closed(tmp_path):
    """In a process of its own, because Qt itself can refuse to quit."""
    code = (
        "import pathlib, sys\n"
        "from PySide6.QtCore import QTimer\n"
        "from PySide6.QtWidgets import QApplication\n"
        "from ebx_studio.ui.application import Application\n"
        "app = QApplication([])\n"
        "studio = Application(app, pathlib.Path(sys.argv[1]))\n"
        "studio.window.show()\n"
        "QTimer.singleShot(100, studio.window.close)\n"
        "QTimer.singleShot(15000, lambda: app.exit(3))\n"
        "sys.exit(app.exec())\n"
    )
    env = {**os.environ, "PYTHONPATH": str(Path(ebx_studio.__file__).parents[1])}
    done = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path)], env=env, timeout=40, check=False
    )
    assert done.returncode == 0


def test_english_is_the_first_language():
    assert Settings().language == "en"


def entries(app, tester, channel=0):
    card = app.window._dashboard._cards[tester, channel]
    menu = channel_menu(app.context, app.window._actions, tester, channel, card)
    return {a.text(): a for a in menu.actions() if not a.isSeparator()}


def test_menu_sets_a_program_then_starts_jumps_and_clears(open_app, monkeypatch):
    app = open_app()
    click(app.window._dashboard, "Dùng máy giả lập")
    tester = app.context.settings.current.testers[0].name
    state = lambda: app.context.store.state(tester, 0)  # noqa: E731
    wait(lambda: state() is ChannelState.READY)
    before = entries(app, tester)
    on = {name for name, a in before.items() if a.isEnabled()}
    assert on == {"Đặt quy trình / profile…", "Xem chi tiết", "Lịch sử kênh"}

    program = Program((RestStep(600), RestStep(500), CHARGE.steps[0]))
    app.context.library.save("Dài", program)
    monkeypatch.setattr(
        run_dialog.RunDialog, "exec", lambda d: (pick_cell(d), click(d, "Đặt, chạy sau"))
    )
    before["Đặt quy trình / profile…"].trigger()
    assert app.context.assignments.get(tester, 0).name == "Dài"
    assert state() is ChannelState.READY and run_states(app) == []  # set, not started
    app.context.library.save("Dài", CHARGE)

    answer(monkeypatch)
    dialogs = confirm(monkeypatch, lambda d: d._version.setChecked(False))
    entries(app, tester)["Bắt đầu"].trigger()
    assert "3 step" in dialogs[0]._about.text()
    wait(lambda: state() is ChannelState.RESTING)
    running = entries(app, tester)
    assert not running["Đặt quy trình / profile…"].isEnabled()
    assert not running["Bắt đầu"].isEnabled()

    def jump(dialog):
        dialog._list.setCurrentRow(2)
        dialog._choose()
        return True

    monkeypatch.setattr(GotoDialog, "exec", jump)
    running["Nhảy tới step…"].trigger()
    wait(lambda: state() is ChannelState.CHARGING)
    assert app.context.store.channel(tester, 0).sample.run.step_index == 2
    entries(app, tester)["Dừng"].trigger()
    wait(lambda: state() is ChannelState.STOPPED)

    entries(app, tester)["Lịch sử kênh"].trigger()
    wait(lambda: app.window._history._table.rowCount() == 1)
    entries(app, tester)["Bỏ quy trình đã đặt: Dài"].trigger()
    assert app.context.assignments.get(tester, 0) is None
    assert not entries(app, tester)["Bắt đầu"].isEnabled()


def test_start_all_starts_only_the_channels_that_are_set(open_app, monkeypatch):
    app = open_app()
    click(app.window._dashboard, "Dùng máy giả lập")
    tester = app.context.settings.current.testers[0].name
    wait(lambda: app.context.store.state(tester, 6) is ChannelState.READY)
    limits = DEFAULT_CELL.limits
    actions = app.window._actions
    actions.assign([Assignment(tester, n, "Nghỉ", CHARGE, limits, "cell") for n in (1, 3)])
    dialogs = confirm(monkeypatch)
    entries(app, tester)["Bắt đầu mọi kênh đã đặt (2)"].trigger()
    text = dialogs[0]._about.text()
    assert "Kênh 2" in text and "Kênh 4" in text
    wait(lambda: app.context.store.active_runs() == 2)
    assert app.context.store.state(tester, 0) is ChannelState.READY


def test_start_all_leaves_out_a_channel_with_a_fault(open_app, monkeypatch):
    app = open_app()
    click(app.window._dashboard, "Dùng máy giả lập")
    tester = app.context.settings.current.testers[0].name
    wait(lambda: app.context.store.state(tester, 0) is ChannelState.READY)
    actions = app.window._actions
    too_low = replace(DEFAULT_CELL.limits, max_voltage_v=3.0)
    item = Assignment(tester, 0, "A", Program((DischargeStep(Amps(1), 2.5),)), too_low, "cell")
    actions.assign([item])
    ready = lambda: actions.ready_to_start([(tester, 0)])  # noqa: E731
    assert ready() == [item]
    actions.start(item)
    wait(lambda: app.context.store.state(tester, 0) is ChannelState.FAULT)
    wait(lambda: actions.can_start(tester, 0))  # by itself it may be started again
    assert ready() == []


def test_sampling_is_set_per_step_for_all_and_in_a_template(open_app):
    app = open_app()
    page = app.window._program
    for kind in ("rest", "discharge", "loop"):
        page._add(kind)
    page._pick(1)
    page._form.findChild(SampleBox).setValue(30)
    assert [s.sample_every_s for s in page._draft.program.steps[:2]] == [None, 30]
    assert "lấy mẫu 30 s" in step_detail(page._draft.program.steps[1], app.context.texts)
    click(page._form, "Dùng cho mọi step")
    assert [s.sample_every_s for s in page._draft.program.steps[:2]] == [30, 30]
    page._form.findChild(SampleBox).setValue(0.1)  # faster than the tester is read
    assert page._draft.program.steps[1].sample_every_s is None

    dialog = TemplateDialog(DEFAULT_CELL, app.context.texts, app.window)
    dialog.choose("capacity")
    dialog._sampling.setValue(5)
    dialog._create()
    steps = [s for s in dialog.program.steps if not isinstance(s, LoopStep)]
    assert steps and {s.sample_every_s for s in steps} == {5}


def drag(page, first, last, modifier=Qt.KeyboardModifier.NoModifier):
    """Press on one card, move, and release on another, as a mouse would."""
    window, left = page.window().windowHandle(), Qt.MouseButton.LeftButton
    centre = lambda card: card.mapTo(page.window(), card.rect().center())  # noqa: E731
    start, end = centre(page._cards[first]), centre(page._cards[last])
    QTest.mousePress(window, left, modifier, start)
    QTest.mouseMove(window, (start + end) / 2)
    QTest.mouseMove(window, end)
    assert first == last or page._area._band.isVisible()
    QTest.mouseRelease(window, left, modifier, end)


def test_a_click_selects_a_card_and_a_double_click_opens_it(open_app):
    app = open_app()
    page = app.window._dashboard
    click(page, "Dùng máy giả lập")
    key = (app.context.settings.current.testers[0].name, 2)
    wait(lambda: app.context.store.state(*key) is ChannelState.READY)
    drag(page, key, key)
    assert page._selected == {key} and app.window._pages.currentWidget() is page
    card = page._cards[key]
    place = card.mapTo(app.window, card.rect().center())
    QTest.mouseDClick(app.window.windowHandle(), Qt.MouseButton.LeftButton, pos=place)
    assert app.window._pages.currentWidget() is app.window._channel
    assert app.window._channel._key == key and not page._selected


def edit_steps(monkeypatch, act):
    """Do ``act`` in the window for the steps of a paused run."""
    seen = []

    def use(editor):
        editor.show()
        act(editor)
        seen.append(editor)
        return editor.result()

    monkeypatch.setattr(RunEditor, "exec", use)
    return seen


def test_steps_are_edited_in_a_pause_and_the_run_goes_on(open_app, monkeypatch):
    app = open_app()
    tester, _ = start_demo_run(app, monkeypatch)
    state = lambda: app.context.store.state(tester, 0)  # noqa: E731
    live = app.context.store.channel(tester, 0)
    app.window._open_channel(tester, 0)
    page = app.window._channel
    assert page._battery._flow == 1
    wait(lambda: live.sample.run.progress.elapsed_s > 1)
    click(page, "Tạm dừng")
    wait(lambda: state() is ChannelState.PAUSED)
    before = live.sample.run.progress

    def lower_the_current(editor):
        editor._form.findChildren(CurrentBox)[0].number.setValue(1)
        assert "đếm tiếp" in editor._note.text()
        click(editor, "+ Nghỉ")
        click(editor, "Áp dụng và chạy tiếp")

    seen = edit_steps(monkeypatch, lower_the_current)
    click(page, "Sửa step…")
    wait(lambda: state() is ChannelState.CHARGING)
    wait(lambda: live.sample.reading.current_a == 1)
    assert seen and page._steps.count() == 3 and page._steps.currentRow() == 0
    assert live.sample.run.progress.elapsed_s >= before.elapsed_s
    assert app.context.library.get("Sạc").steps == CHARGE.steps

    click(page, "Tạm dừng")
    wait(lambda: state() is ChannelState.PAUSED)

    def turn_it_around(editor):
        editor._kind.setCurrentIndex(editor._kind.findData("discharge"))
        editor._kind.activated.emit(1)
        assert "từ đầu" in editor._note.text()
        click(editor, "Áp dụng, vẫn tạm dừng")

    edit_steps(monkeypatch, turn_it_around)
    click(page, "Sửa step…")
    wait(lambda: "step 1" in page._now.text() and page._steps.item(0).text().startswith("1.  Xả"))
    assert state() is ChannelState.PAUSED
    click(page, "Chạy tiếp")
    wait(lambda: state() is ChannelState.DISCHARGING)
    wait(lambda: page._battery._flow < 0)
    wait(lambda: len(live.results) == 1)
    assert live.results[0].reason is EndReason.CHANGED

    history = History(app.context.database)
    (run,) = history.runs()
    assert history.program(run.id) == live.run.program
    history.close()


def test_the_editor_keeps_track_of_where_the_run_goes_on(open_app):
    app = open_app()
    steps = (RestStep(1), RestStep(2), LoopStep(0, 2), RestStep(4))
    editor = RunEditor(app.context, Program(steps, 4.0), DEFAULT_CELL, 1, app.window)
    editor._pick(0)
    editor._duplicate()
    assert editor.edit.resume_at == 2 and editor.edit.came_from == (0, None, 1, 2, 3)
    editor._move(2, 0)
    assert editor.edit.resume_at == 0 and editor.edit.came_from == (1, 0, None, 2, 3)
    editor._undo_change()
    editor._undo_change()
    assert editor.untouched
    editor._pick(1)
    editor._remove()  # the loop is now at its place
    assert not editor._go.isEnabled() and "Lặp" in editor._problems.text()
    editor._set_resume(2)
    assert editor._go.isEnabled()
    for _ in range(3):
        editor._pick(0)
        editor._remove()
    assert not editor._go.isEnabled()  # nothing is left


def group_entries(page, key):
    return {a.text(): a for a in page._make_menu(key).actions() if not a.isSeparator()}


def test_sweeping_over_cards_selects_them_for_one_menu(open_app, monkeypatch):
    app = open_app()
    app.window.resize(1200, 760)
    page = app.window._dashboard
    click(page, "Dùng máy giả lập")
    tester = app.context.settings.current.testers[0].name
    state = app.context.store.state
    wait(lambda: state(tester, 6) is ChannelState.READY)
    drag(page, (tester, 0), (tester, 5))  # a square of four cards
    assert page._selected == {(tester, n) for n in (0, 1, 4, 5)}
    drag(page, (tester, 1), (tester, 1), Qt.KeyboardModifier.ControlModifier)
    assert page._selected == {(tester, n) for n in (0, 4, 5)}
    assert app.window._pages.currentWidget() is page  # nothing was opened

    app.context.library.save("Nghỉ", Program((RestStep(600), RestStep(600))))

    def assign(dialog):
        assert dialog._checked() == [(tester, n) for n in (0, 4, 5)]
        pick_cell(dialog)
        click(dialog, "Đặt, chạy sau")

    monkeypatch.setattr(run_dialog.RunDialog, "exec", assign)
    group_entries(page, (tester, 4))["Đặt quy trình / profile… (3)"].trigger()
    asked = answer(monkeypatch)
    dialogs = confirm(monkeypatch, lambda d: d._name._edit.setText("Haidi test1"))
    group_entries(page, (tester, 4))["Bắt đầu các kênh đã đặt quy trình (3)"].trigger()
    wait(lambda: app.context.store.active_runs() == 3)
    assert len(dialogs) == 1
    history = History(app.context.database)
    place = tester.replace(" ", "_")
    assert sorted(history.names()) == [f"Haidi_test1_{place}_{n}" for n in (1, 5, 6)]
    history.close()
    wait(lambda: all(state(tester, n) is ChannelState.RESTING for n in (0, 4, 5)))
    group_entries(page, (tester, 0))["Tạm dừng (3)"].trigger()
    wait(lambda: all(state(tester, n) is ChannelState.PAUSED for n in (0, 4, 5)))
    menu = group_entries(page, (tester, 0))
    assert menu["Chạy tiếp (3)"].isEnabled() and not menu["Tạm dừng (0)"].isEnabled()
    menu["Dừng (3)"].trigger()
    wait(lambda: app.context.store.active_runs() == 0)
    assert len(asked) == 1

    assert "Kênh 3" in group_entries(page, (tester, 2))  # outside: its own menu
    assert not page._selected
    drag(page, (tester, 3), (tester, 3))  # a click selects only that one
    assert page._selected == {(tester, 3)}


def library_dialog(app, parent=None):
    return LibraryDialog(app.context, app.window._actions, parent or app.window)


def select(dialog, *names):
    for row in range(dialog._list.count()):
        item = dialog._list.item(row)
        item.setSelected(item.data(Qt.ItemDataRole.UserRole) in names)


def test_a_saved_program_is_opened_from_the_list(open_app, monkeypatch):
    app = open_app()
    page, library = app.window._program, app.context.library
    dialog = library_dialog(app)
    assert not dialog._empty.isHidden() and not dialog._open.isEnabled()
    for name in ("Sạc nhanh", "Sạc chậm", "Xả"):
        library.save(name, CHARGE)
    dialog = library_dialog(app)
    dialog._search.setText("sạc")
    assert dialog._list.count() == 2

    def choose(dialog):
        select(dialog, "Xả")
        click(dialog, "Mở")
        return True

    monkeypatch.setattr(LibraryDialog, "exec", choose)
    click(page, "Mở quy trình đã lưu")
    assert page._name.text() == "Xả" and page._draft.program.steps == CHARGE.steps


def test_deleted_programs_are_gone_everywhere(open_app, monkeypatch):
    app = open_app()
    click(app.window._dashboard, "Dùng máy giả lập")
    tester = app.context.settings.current.testers[0].name
    page, context = app.window._program, app.context
    for name in ("A", "B", "C"):
        context.library.save(name, CHARGE)
    set_for = lambda name, n: Assignment(tester, n, name, CHARGE, DEFAULT_CELL.limits, "")  # noqa: E731
    app.window._actions.assign([set_for("A", 0), set_for("C", 1)])
    page._open_saved("A")
    asked, answer = [], [False]
    monkeypatch.setattr(shelf, "ask", lambda *a, **k: asked.append(a[2]) or answer[0])
    dialog = library_dialog(app)
    select(dialog, "A", "B")
    dialog._remove()
    assert context.library.names == ["A", "B", "C"]
    answer[0] = True
    dialog._remove()
    assert "1 kênh" in asked[-1] and context.library.names == ["C"]
    assert context.assignments.get(tester, 0) is None and context.assignments.get(tester, 1)
    page.reload_draft()
    assert not page._draft.program.steps and page._name.text() == ""
    choices = run_dialog.RunDialog(context, app.window._actions, app.window, [(tester, 0)])
    assert [offer.name for offer in choices._offers] == ["C"]


def test_delete_on_the_page_clears_the_screen(open_app, monkeypatch):
    app = open_app()
    page, library = app.window._program, app.context.library
    monkeypatch.setattr(shelf, "ask", lambda *a, **k: True)
    monkeypatch.setattr(program_page, "ask", lambda *a, **k: True)
    assert not page._delete.isEnabled()
    page._add("rest")  # never saved
    page._delete_shown()
    assert not page._draft.program.steps and not page.unsaved
    library.save("A", CHARGE)
    page._open_saved("A")
    page._name.setText("B")
    page._rename("B")  # typed, not saved: A is still what is open
    page._delete_shown()
    assert not library.names and not page._draft.program.steps and page._name.text() == ""


def test_edits_outlive_the_deleted_program(open_app, monkeypatch):
    app = open_app()
    page, library = app.window._program, app.context.library
    monkeypatch.setattr(shelf, "ask", lambda *a, **k: True)
    library.save("A", CHARGE)
    page._open_saved("A")
    page._add("rest")
    dialog = library_dialog(app)
    dialog._remove()
    page.reload_draft()
    assert not library.names and page.unsaved and len(page._draft.program.steps) == 3
    assert page._save() and library.names == ["A"]


def test_programs_are_renamed_and_copied(open_app, monkeypatch):
    app = open_app()
    page, context = app.window._program, app.context
    click(app.window._dashboard, "Dùng máy giả lập")
    tester = context.settings.current.testers[0].name
    for name in ("A", "B"):
        context.library.save(name, CHARGE, "Big")
    app.window._actions.assign([Assignment(tester, 0, "A", CHARGE, DEFAULT_CELL.limits, "Big")])
    monkeypatch.setattr(program_page, "tell", lambda *a, **k: None)
    page._open_saved("A")
    told, new = [], ["B"]
    monkeypatch.setattr(library_dialog_module, "tell", lambda *a, **k: told.append(a[2]))
    monkeypatch.setattr(LibraryDialog, "_ask_name", lambda *_: new[0])
    dialog = library_dialog(app)
    dialog._ask_rename()
    assert len(told) == 1 and context.library.names == ["A", "B"]
    new[0] = "Mới"
    dialog._ask_rename()
    assert context.library.names == ["B", "Mới"] and context.library.cell_of("Mới") == "Big"
    assert context.assignments.get(tester, 0).name == "Mới"
    page.reload_draft()
    assert page._name.text() == "Mới"
    dialog._duplicate()
    dialog._duplicate()
    assert "Mới (2)" in context.library.names and dialog.selected == ["Mới (2) (2)"]


def test_a_channel_is_cleared_with_one_click(open_app):
    app = open_app()
    click(app.window._dashboard, "Dùng máy giả lập")
    tester = app.context.settings.current.testers[0].name
    wait(lambda: app.context.store.state(tester, 0) is ChannelState.READY)
    app.window._actions.assign([Assignment(tester, 0, "A", CHARGE, DEFAULT_CELL.limits, "")])
    click(app.window._dashboard._cards[tester, 0], "✕")
    assert app.context.assignments.get(tester, 0) is None


def test_the_list_is_managed_while_setting_a_channel(open_app, monkeypatch):
    app = open_app()
    monkeypatch.setattr(shelf, "ask", lambda *a, **k: True)
    for name in ("A", "B", "C"):
        app.context.library.save(name, CHARGE)
    dialog = run_dialog.RunDialog(app.context, app.window._actions, app.window, [("T", 0)])
    pick_cell(dialog)
    assert dialog._program.currentText() == "A"

    def delete_a(library):
        select(library, "A")
        library._remove()
        return False

    monkeypatch.setattr(LibraryDialog, "exec", delete_a)
    click(dialog, "Quản lý…")
    assert [dialog._program.itemText(n) for n in range(dialog._program.count())] == ["B", "C"]

    def use_c(library):
        select(library, "C")
        library._choose()
        return True

    monkeypatch.setattr(LibraryDialog, "exec", use_c)
    click(dialog, "Quản lý…")
    assert dialog._program.currentText() == "C" and dialog._selected().name == "C"


OCV = OcvStep(Amps(2), 3.65, Amps(0.2), Amps(0.2), 2.0, Amps(0.2), 3.65, Amps(0.1))
LEVELS = (
    Level(
        (Pulse(False, Amps(12), 2.0, 10, 20), Pulse(True, Amps(4), 3.65, 10, 20)),
        SocStep(Amps(4), 2.0, 360, 60),
    ),
) * 2


def test_tf_parts_are_edited_and_saved(qt, tmp_path):
    source = tmp_path / "a.tf"
    commands = to_commands(Parts((OCV, HppcStep(LEVELS)), 3), None)
    source.write_bytes(tf_bytes(commands, b"BettaTestFile".ljust(1145, b"\0")))
    form = TfForm(DEFAULT_CELL, Texts("vi"))
    form.load(source)
    choices = [form._what.itemText(i) for i in range(form._what.count())]
    assert choices == ["Cả file", "1. OCV", "2. HPPC", "Chọn theo số lệnh"]
    whole = form.build()
    assert whole.steps[-1].count == 3 and form.program_name == "a"
    form._what.setCurrentIndex(2)
    assert not form._panels[1].isHidden() and form._panels[0].isHidden()
    table = form._panels[1]._table
    assert table.cellWidget(0, 2).number.value() == 10  # was 12
    table.cellWidget(0, 3).setValue(2.2)
    program = form.build()
    assert form.program_name == "a 2. HPPC"
    (hppc,) = program.steps
    assert hppc.levels[0].pulses[0].voltage_limit_v == 2.2
    form._most.setValue(8)
    form.save(tmp_path / "b.tf")
    again = read_tf(tmp_path / "b.tf")
    assert again[8].until_v == 2.2 and max(c.current_a or 0 for c in again) == 8


def test_blocks_are_added_and_edited_like_other_steps(open_app, tmp_path):
    page = open_app().window._program
    for text in ("+ OCV", "+ HPPC", "+ Pulse"):
        click(page, text)
    kinds = lambda: [type(s) for s in page._draft.program.steps]  # noqa: E731
    assert kinds() == [OcvStep, HppcStep, PulseStep] and page._list.count() == 3
    assert "chọn file" in page._problems.text()
    file = tmp_path / "wave.txt"
    file.write_text("".join(f"{s}\t{5 + s % 7}\n" for s in range(600)))
    editor = page._form.widget().findChild(PulseEditor)
    editor.load(file)
    editor._unit.setCurrentIndex(0)
    editor._sign.setCurrentIndex(1)
    assert not page._problems.text() and page._draft.program.steps[2].name == "wave"
    page._form._update(sample_every_s=2.0)
    editor._max.setValue(3.6)
    pulse = page._draft.program.steps[2]
    assert (pulse.sample_every_s, pulse.max_voltage_v) == (2.0, 3.6)
    page._pick(1)
    table = page._form.widget().findChild(HppcTable)
    table._table.cellWidget(3, 5).setValue(77)
    assert page._draft.program.steps[1].levels[1].pulses[0].rest_after_s == 77
    page._pick(0)
    page._form.widget().findChild(OcvEditor)._rest_charge.number.setValue(3)
    assert page._draft.program.steps[0].rest_after_charge_s == 3 * 3600
    page._selected = 2
    page._shift(-1)
    assert kinds() == [OcvStep, PulseStep, HppcStep]


def test_a_running_pulse_is_one_step_everywhere(open_app, monkeypatch, tmp_path):
    app = open_app()
    click(app.window._dashboard, "Dùng máy giả lập")
    tester = app.context.settings.current.testers[0].name
    state = app.context.store.state
    wait(lambda: state(tester, 0) is ChannelState.READY)
    source = CurrentProfile(tuple(range(1000)), (2.0,) * 1000)
    pulse = PulseStep("wave", source, False, False, 10, 3.65, 2.0)
    program = Program((pulse, RestStep(600)), 4.0)
    item = Assignment(tester, 0, "P", program, DEFAULT_CELL.limits, DEFAULT_CELL.name)
    app.window._actions.start(item)
    wait(lambda: state(tester, 0) is ChannelState.DISCHARGING)
    card = app.window._dashboard._cards[tester, 0]
    wait(lambda: card._step.text() == "Step 1/2 · 1/100")
    app.window._open_channel(tester, 0)
    page = app.window._channel
    wait(lambda: page._steps.count() == 2 and "1/100" in page._now.text())
    app.window._actions.perform("skip", tester, 0)  # all of it, not one segment
    wait(lambda: state(tester, 0) is ChannelState.RESTING)
    wait(lambda: page._results.rowCount() == 1 and not page._now.text())
    assert page._results.item(0, 0).text() == "1"
    run_id = app.context.store.channel(tester, 0).run_id
    app.context.session.request(tester, lambda loop: loop.runner(0).stop())
    wait(lambda: app.context.store.active_runs() == 0)
    count = export_run(app.context.database, run_id, tmp_path / "a.csv")
    lines = (tmp_path / "a.csv").read_text(encoding="utf-8-sig").splitlines()
    assert count > 2 and lines[0].split(",")[2:4] == ["step", "part"]
    assert lines[1].split(",")[2:4] == ["1", "1"] and lines[-1].split(",")[2:4] == ["2", "1"]
    # 3.26, not 3.2600000000000002
    assert all(len(value) <= 7 for line in lines[1:] for value in line.split(",")[7:9])


def lines_of(results, program):
    lines = Lines(program)
    for result in results:
        lines.add(result)
    return lines.rows


def test_segments_of_a_pulse_are_added_up():
    source = CurrentProfile(tuple(range(30)), (2.0,) * 30)
    pulse = PulseStep("wave", source, False, False, 10, 3.65, 2.0, repeats=2)
    program = expand(Program((RestStep(5), pulse, OCV), 4.0))
    results = [ResultRow(i, EndReason.CONDITION, 10, 1, 3, 3.2) for i in (0, 1, 2, 3, 1, 2, 5, 6)]
    lines = [(name, row.capacity_ah) for name, row in lines_of(results, program)]
    assert lines == [("1", 1), ("2", 3), ("2", 2), ("3.1", 1), ("3.2", 1)]


def test_charge_modes_show_only_what_they_use(open_app, tmp_path):
    page = open_app().window._program
    click(page, "+ Sạc")
    form = page._form.widget().findChildren(QFormLayout)[0]
    mode = form.itemAt(0, QFormLayout.ItemRole.FieldRole).widget()
    cutoff = page._form.widget().findChildren(CurrentBox)[1]
    assert [mode.itemText(i) for i in range(mode.count())] == ["CC-CV", "CC"]
    mode.setCurrentIndex(1)
    assert not form.isRowVisible(cutoff)
    assert not page._draft.program.steps[0].constant_voltage and not page._problems.text()
    click(page, "+ Pulse")
    editor = page._form.widget().findChild(PulseEditor)
    file = tmp_path / "wave.txt"
    file.write_text("".join(f"{s}\t5\n" for s in range(600)))
    editor.load(file)
    editor._unit.setCurrentIndex(0)
    editor._sign.setCurrentIndex(1)
    rows = (editor._mode, editor._max, editor._cutoff, editor._min, editor._repeats)
    visible = lambda: [editor._form.isRowVisible(box) for box in rows]  # noqa: E731
    assert visible() == [True, True, True, False, False]
    editor._cutoff.number.setValue(0.3)
    assert page._draft.program.steps[1].cv_cutoff == Amps(0.3) and not page._problems.text()
    editor._mode.setCurrentIndex(1)
    assert page._draft.program.steps[1].cv_cutoff is None
    assert visible() == [True, True, False, False, True]
    editor._sign.setCurrentIndex(0)
    assert visible() == [False, False, False, True, True]


def test_the_cv_of_a_pulse_has_its_own_row():
    source = CurrentProfile(tuple(range(30)), (2.0,) * 30)
    pulse = PulseStep("w", source, False, True, 10, 3.65, 2.0, cv_cutoff=Amps(0.1))
    program = expand(Program((pulse, RestStep(5)), 4.0))
    assert progress(program, 1, Texts("en")) == "Step 1/2 · 2/3"
    assert progress(program, 5, Texts("en")) == "Step 1/2 · CV"
    results = [ResultRow(i, EndReason.CUTOFF, 10, 1, 3, 3.2) for i in (0, 1, 2, 0, 5, 6)]
    names = [(name, row.capacity_ah) for name, row in lines_of(results, program)]
    assert names == [("1", 3), ("1", 1), ("1 CV", 1), ("2", 1)]


def test_results_that_come_one_by_one_look_as_if_read_at_once(qt):
    source = CurrentProfile(tuple(range(30)), (2.0,) * 30)
    pulse = PulseStep("w", source, False, True, 10, 3.65, 2.0, cv_cutoff=Amps(0.1))
    program = expand(Program((pulse, RestStep(5)), 4.0))
    results = [ResultRow(i, EndReason.CUTOFF, 10, 1, 3, 3.2) for i in (0, 1, 2, 0, 5, 6)]

    def texts(table):
        rows, columns = range(table.rowCount()), range(table.columnCount())
        return [[table.item(row, column).text() for column in columns] for row in rows]

    def at_once(rows, of=program):
        table = ResultsTable(Texts("en"))
        table.show_rows(rows, of)
        return texts(table)

    table = ResultsTable(Texts("en"))
    for count in range(len(results) + 1):
        table.show_rows(results[:count], program)
        table.show_rows(results[:count], program)  # nothing new
        assert texts(table) == at_once(results[:count])
    other = [replace(row, capacity_ah=2) for row in results]
    table.show_rows(other, program)  # another run with as many
    assert texts(table) == at_once(other) != at_once(results)
    table.show_rows(other[:2], program)  # and one with fewer
    assert texts(table) == at_once(other[:2])
    table.show_rows(other[:2], None)  # the program is not known any more
    assert texts(table) == at_once(other[:2], None)
    table.show_rows([], program)
    assert table.rowCount() == 0


def test_every_kind_of_step_has_its_own_color(open_app):
    page = open_app().window._program
    for text in ("Sạc", "Xả", "Nghỉ", "Lặp", "Pulse", "OCV", "HPPC"):
        click(page, f"+ {text}")
    steps = page._draft.program.steps
    for palette in (LIGHT, DARK):
        assert len({step_color(step, palette) for step in steps}) == len(steps) == 7


def test_a_comma_is_a_decimal_point(qt):
    for typed, expected in (("0,5", 0.5), ("0,05", 0.05), ("1.5", 1.5), ("12", 12)):
        box = NumberBox(7, "A", 3)
        box.show()
        box.selectAll()
        QTest.keyClicks(box, typed)
        QTest.keyClick(box, Qt.Key.Key_Return)
        assert box.value() == expected
    whole = NumberBox(7, decimals=0)
    whole.show()
    whole.selectAll()
    QTest.keyClicks(whole, "2,5")
    assert whole.lineEdit().text() == "25"  # the comma is refused in sight of the user


def test_the_program_on_the_screen_is_offered_before_the_saved_one(open_app):
    app = open_app()
    page = app.window._program
    app.context.library.save("A", CHARGE)
    page._open_saved("A")
    limits = DEFAULT_CELL.limits
    item = Assignment("T", 0, "A", replace(CHARGE, cell_capacity_ah=4.0), limits, "cell")
    assert program_choices.newer_version(app.context, item) is None
    page._form._update(current=Amps(3))
    offered = program_choices.offers(app.context, item)
    assert [(o.name, o.program.steps[0].current.value) for o in offered] == [("A", 3), ("A", 2)]
    assert "chưa lưu" in offered[0].label
    assert program_choices.newer_version(app.context, item).program.steps[0].current == Amps(3)
    dialog = StartDialog(app.context, [item], app.window)
    assert dialog.items[0].program.steps[0].current == Amps(3)
    dialog._version.setChecked(False)
    assert dialog.items == [item]
    page._form._update(current=Amps(30))  # not possible, so the one that was set runs
    assert StartDialog(app.context, [item], app.window).items == [item]


def test_closing_offers_to_save_the_program(open_app, monkeypatch):
    app = open_app()
    page = app.window._program
    page._add("rest")
    replies = [None, True, False]
    monkeypatch.setattr(program_page, "ask_to_save", lambda *a: replies.pop(0))
    monkeypatch.setattr(program_page, "tell", lambda *a, **k: None)
    app._ask_to_close()  # cancelled
    app._ask_to_close()  # wants to save, but there is no name
    assert not app._closing and len(replies) == 1
    app._ask_to_close()
    wait(lambda: app._session_closed)


def test_saving_asks_before_replacing_another_program(open_app, monkeypatch):
    app = open_app()
    page, library = app.window._program, app.context.library
    asked = []
    monkeypatch.setattr(program_page, "ask", lambda *a, **k: asked.append(a[2]))
    library.save("A", CHARGE)
    page._add("rest")
    page._name.setText("A")
    assert not page._save() and len(asked) == 1 and library.get("A") == CHARGE
    page._name.setText("B")
    assert page._save() and page._save() and len(asked) == 1  # its own name
    assert "Đã lưu" in page._saved.text()
    page._add("rest")
    assert "Chưa lưu" in page._saved.text()


def test_undo_and_redo(open_app):
    page = open_app().window._program
    for kind in ("charge", "rest"):
        page._add(kind)
    page._pick(0)
    page._form._update(current=Amps(3))
    page._remove()
    steps = lambda: page._draft.program.steps  # noqa: E731
    assert len(steps()) == 1
    click(page, "↶")
    assert len(steps()) == 2 and steps()[0].current == Amps(3)
    click(page, "↶")
    assert steps()[0].current.value == 0.5
    assert page._form.widget().findChildren(CurrentBox)[0].number.value() == 0.5
    click(page, "↷")
    assert steps()[0].current == Amps(3)
    page._add("rest")
    assert not page._redo.isEnabled()


def test_a_program_remembers_its_cell(open_app, monkeypatch):
    app = open_app()
    big = replace(DEFAULT_CELL, name="Big", capacity_ah=10.0)
    app.window._settings._save_cells((DEFAULT_CELL, big))
    page = app.window._program
    page._cell.setCurrentText("Big")
    page._cell_picked()
    page._add("charge")
    page._name.setText("A")
    assert page._save()
    page._new()
    page._cell.setCurrentText(DEFAULT_CELL.name)
    page._cell_picked()
    page._open_saved("A")
    assert page._cell.currentText() == "Big" and page._draft.program.cell_capacity_ah == 10
    app._change_look()
    assert app.window._program._cell.currentText() == "Big"
    dialog = run_dialog.RunDialog(app.context, app.window._actions, app.window, [("T", 0)])
    pick_cell(dialog)
    assert "Big" in dialog._summary.text()  # says that it was written for another cell
    told = []
    monkeypatch.setattr(program_page, "tell", lambda *a, **k: told.append(a[2]))
    app.window._settings._save_cells((DEFAULT_CELL,))
    app.window._program._open_saved("A")
    assert "Big" in told[0]


def test_a_name_in_use_is_replaced_or_changed(open_app, monkeypatch):
    app = open_app()
    tester, _ = start_demo_run(app, monkeypatch)
    app.context.session.request(tester, lambda loop: loop.runner(0).stop())
    wait(lambda: app.context.store.active_runs() == 0)

    def names():
        history = History(app.context.database)
        try:
            return [(run.id, run.file_name) for run in history.runs()]
        finally:
            history.close()

    old = names()
    assert old == [(1, f"Sạc_{tester.replace(' ', '_')}_1")]
    asked, reply = [], [False]
    monkeypatch.setattr(name_field, "ask", lambda *a, **k: asked.append(a[2]) or reply[0])
    item = app.context.assignments.get(tester, 0)
    dialog = StartDialog(app.context, [item], app.window)
    assert not dialog._name._warning.isHidden()
    dialog._accept()
    assert old[0][1] in asked[0] and not dialog.result()  # stays open for another name
    dialog._name._edit.setText("Khác")
    assert dialog._name._warning.isHidden() and dialog._name.settle() and not dialog.replace
    dialog._name._edit.clear()
    reply[0] = True
    dialog._accept()
    assert dialog.result() and dialog.replace
    app.window._actions.start(item, dialog.name, dialog.replace)
    wait(lambda: app.context.store.active_runs() == 1)
    wait(lambda: names() == [(2, old[0][1])])


def test_cycles_and_time_are_shown_while_running(open_app, tmp_path):
    app = open_app()
    click(app.window._dashboard, "Dùng máy giả lập")
    tester = app.context.settings.current.testers[0].name
    wait(lambda: app.context.store.state(tester, 0) is ChannelState.READY)
    program = Program((RestStep(1), LoopStep(0, 3), RestStep(1)), 4.0)
    ended = []
    app.context.store.finished.connect(lambda *key: ended.append(key))
    app.window._actions.start(Assignment(tester, 0, "P", program, DEFAULT_CELL.limits, "cell"))
    app.window._open_channel(tester, 0)
    page, card = app.window._channel, app.window._dashboard._cards[tester, 0]
    overall = page._overall.text
    wait(lambda: overall().startswith("Chu kỳ 2/3") and "Còn khoảng" in overall())
    assert card._cycle.text() == "Chu kỳ 2/3" and "Ah" in card._total.text()
    wait(lambda: ended == [(tester, 0)])
    wait(lambda: page._results.rowCount() == 4)
    assert [page._results.item(n, 1).text() for n in range(4)] == ["1", "2", "3", ""]
    assert "Còn" not in page._overall.text()
    wait(lambda: run_states(app) == [RunState.FINISHED])
    export_run(app.context.database, 1, tmp_path / "a.csv")
    lines = (tmp_path / "a.csv").read_text(encoding="utf-8-sig").splitlines()
    found = [line.split(",")[4] for line in lines]
    assert list(dict.fromkeys(found)) == ["cycle", "1", "2", "3", ""]


def test_channels_that_end_together_make_one_message(open_app, monkeypatch):
    app = open_app()
    told = []
    # On this one only: an app of an earlier test may still have a message to tell.
    monkeypatch.setattr(app._notifier, "_show", lambda lines, fault: told.append((lines, fault)))
    for channel in (0, 1, 1):
        app.context.store.finished.emit("T", channel)
    wait(lambda: told)
    assert told == [(["T, Kênh 1: đã chạy xong", "T, Kênh 2: đã chạy xong"], False)]


def test_a_zoomed_chart_can_be_shown_whole_again(open_app):
    chart = open_app().window._history._detail._chart
    chart.show_data([0, 50, 100], [3, 3.1, 3.2], [1, 1, 1])
    box = chart._plots[0].vb
    QApplication.processEvents()
    box.setXRange(10, 20)
    box.sigRangeChangedManually.emit([True, False])
    assert not chart._all.isHidden()
    chart._all.click()
    chart.show_data([0, 100, 200], [3, 3.1, 3.2], [1, 1, 1])
    box.updateAutoRange()  # done when painting, and this page is not on screen
    low, high = box.viewRange()[0]
    assert chart._all.isHidden() and low <= 0 and high >= 200


def test_a_step_is_copied_and_deleted_with_the_keyboard(open_app):
    app = open_app()
    app.window.show_page("program")
    page = app.window._program
    for kind in ("charge", "rest", "loop"):
        page._add(kind)
    page._pick(0)
    page._duplicate()
    steps = page._draft.program.steps
    assert steps[0] == steps[1] and len(steps) == 4 and page._selected == 1
    assert steps[3].back_to == 0  # the loop still covers both
    app.window.activateWindow()
    page._list.setFocus()
    wait(lambda: page._list.hasFocus())
    QTest.keyClick(page._list, Qt.Key.Key_Delete)
    assert len(page._draft.program.steps) == 3
    page._show_chart(False)
    assert page._chart.isHidden()


def test_the_channel_page_shows_and_changes_the_program_that_is_set(open_app, monkeypatch):
    app = open_app()
    click(app.window._dashboard, "Dùng máy giả lập")
    tester = app.context.settings.current.testers[0].name
    wait(lambda: app.context.store.state(tester, 0) is ChannelState.READY)
    app.window._open_channel(tester, 0)
    page = app.window._channel
    assert page._steps.count() == 0
    item = Assignment(tester, 0, "A", CHARGE, DEFAULT_CELL.limits, DEFAULT_CELL.name)
    app.window._actions.assign([item])
    assert page._steps.count() == 2 and "A" in page._program.text()
    asked = []
    monkeypatch.setattr(run_dialog.RunDialog, "exec", lambda d: asked.append(d._checked()))
    click(page, "Đổi quy trình…")
    assert asked == [[(tester, 0)]]


def make_runs(app, names):
    """Finished runs: 1.5 Ah in by a finished step, 0.5 Ah out by one that was stopped."""
    db = database.open_for_writing(app.context.database)
    now = datetime.now(UTC)
    program = Program((ChargeStep(Amps(2), 3.65, Amps(0.1)), DischargeStep(Amps(1), 2.0)), 4.0)
    limits = DEFAULT_CELL.limits
    for name in names:
        run = repository.create_run(db, "T 1", 0, "P", program, limits, now, name)
        db.execute(
            "INSERT INTO step_results (run_id, at, step_index, passes, reason, elapsed_s,"
            " capacity_ah, energy_wh, end_voltage_v)"
            " VALUES (?, 1, 0, '{}', 'cutoff', 9, 1.5, 5, 3)",
            (run,),
        )
        db.execute(
            "INSERT INTO samples (run_id, at, step_index, passes, phase, current_a, voltage_v,"
            " step_elapsed_s, step_capacity_ah, step_energy_wh)"
            " VALUES (?, 2, 1, '{}', 'running', -1, 3.1, 5, 0.5, 1.5)",
            (run,),
        )
        repository.set_state(db, run, RunState.STOPPED_BY_USER, now)
    db.close()


def test_history_is_searched_sorted_and_exported_together(open_app, monkeypatch, tmp_path):
    app = open_app()
    make_runs(app, ("Haidi b", "Haidi a", "Other"))
    app.window.show_page("history")
    page = app.window._history
    table = page._table
    wait(lambda: table.rowCount() == 3)
    column = lambda n: [table.item(row, n).text() for row in range(3)]  # noqa: E731
    assert column(1) == ["Other_T_1_1", "Haidi_a_T_1_1", "Haidi_b_T_1_1"]  # the latest first
    assert column(2) == ["1.500"] * 3 and column(3) == ["0.500"] * 3
    table.sortByColumn(1, Qt.SortOrder.AscendingOrder)
    assert column(1)[0] == "Haidi_a_T_1_1"
    page._search.setText("haidi t 1")
    assert table.shown_count == 2 and "2/3" in page._count.text()
    table.selectAll()
    assert table.selected_ids() == [2, 1] and "(2)" in page._export.text()
    page.reload()
    wait(lambda: not page._loading)
    assert table.selected_ids() == [2, 1]
    (tmp_path / "Haidi_a_T_1_1.csv").write_text("old")
    asked, told, reply = [], [], [False]
    monkeypatch.setattr(export.QFileDialog, "getExistingDirectory", lambda *a: str(tmp_path))
    monkeypatch.setattr(export, "ask", lambda *a, **k: asked.append(a[2]) or reply[0])
    monkeypatch.setattr(export, "tell", lambda *a, **k: told.append(a[2]))
    page._export_runs()
    assert "Haidi_a_T_1_1.csv" in asked[0] and not (tmp_path / "Haidi_b_T_1_1.csv").exists()
    reply[0] = True
    page._export_runs()
    wait(lambda: told)
    assert (tmp_path / "Haidi_a_T_1_1.csv").read_text(encoding="utf-8-sig").startswith("time")
    assert (tmp_path / "Haidi_b_T_1_1.csv").exists()
    page._state.setCurrentIndex(1)  # running
    assert table.shown_count == 0 and not page._export.isEnabled()


def test_a_file_open_in_excel_is_explained(open_app, monkeypatch, tmp_path):
    app = open_app()
    make_runs(app, ("A",))
    target = tmp_path / "a.csv"
    target.mkdir()  # cannot be written, like a file that Excel holds
    monkeypatch.setattr(export.QFileDialog, "getSaveFileName", lambda *a: (str(target), ""))
    told = []
    monkeypatch.setattr(export, "tell", lambda *a, **k: told.append(a[2]))
    export.export_with_dialog(app.context, app.window, [1])
    wait(lambda: told)
    assert "Excel" in told[0]


def test_the_window_keeps_its_size(open_app):
    app = open_app()
    app.window.show()
    app.window.resize(1200, 700)
    QApplication.processEvents()
    app._ask_to_close()
    wait(lambda: app._session_closed)
    assert app.context.settings.current.window


def test_ctrl_s_saves_wherever_the_focus_is_but_only_on_its_page(open_app):
    app = open_app()
    app.window.show()
    page, library = app.window._program, app.context.library
    page._add("rest")
    page._name.setText("A")
    tab = app.window._tabs.button(1)
    app.window.activateWindow()
    wait(lambda: QApplication.activeWindow() is app.window)
    QTest.keyClick(tab, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    assert not library.names  # another page is shown
    app.window.show_page("program")
    QApplication.processEvents()
    QTest.keyClick(tab, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    assert library.names == ["A"]


def test_starting_over_an_interrupted_run_is_warned_about(open_app):
    app = open_app()
    make_runs(app, ("A", "B"))
    db = database.open_for_writing(app.context.database)
    at = Checkpoint(0, {}, 1.0, 0.1, 0.3, None, None, False, 0, 3.2, 0.1, 0.3)
    repository.save_checkpoint(db, 2, datetime.now(UTC), at)
    repository.set_state(db, 2, RunState.INTERRUPTED, None)
    db.close()
    app.window.refresh_interrupted()
    wait(lambda: app.context.interrupted == {("T 1", 0)})
    limits = DEFAULT_CELL.limits
    for channel, warned in ((0, True), (1, False)):
        item = Assignment("T 1", channel, "C", CHARGE, limits, "cell")
        dialog = StartDialog(app.context, [item], app.window)
        assert dialog._name._gives_up.isHidden() is not warned


def test_runs_are_deleted_for_good_but_not_running_ones(open_app, monkeypatch):
    app = open_app()
    make_runs(app, ("A", "B", "C"))
    db = database.open_for_writing(app.context.database)
    repository.set_state(db, 2, RunState.RUNNING, None)
    app.window.show_page("history")
    page = app.window._history
    wait(lambda: page._table.rowCount() == 3)
    page._table.selectAll()
    page._table.setFocus()
    app.window.activateWindow()
    wait(lambda: QApplication.focusWidget() is page._table)
    monkeypatch.setattr(history_page, "ask", lambda *args, **more: False)
    QTest.keyClick(page._table, Qt.Key.Key_Delete)
    asked = []
    monkeypatch.setattr(history_page, "ask", lambda *args, **more: asked.append(args[2]) or True)
    assert app.context.session._highest_deleted == 0  # the first answer was no
    QTest.keyClick(page._table, Qt.Key.Key_Delete)
    wait(lambda: page._table.rowCount() == 1)
    assert set(page._detail._read([1, 2, 3])) == {2}  # deleted while it was being read
    assert "C_T_1_1" in asked[0] and "B_T_1_1" not in asked[0]
    for table in ("samples", "step_results"):
        rows = db.execute(f"SELECT DISTINCT run_id FROM {table}").fetchall()
        assert [row[0] for row in rows] == [2]
    db.close()
    limits = DEFAULT_CELL.limits
    new = app.context.session._save(
        lambda db: repository.create_run(
            db, "T 1", 0, "P", CHARGE, limits, datetime.now(UTC), above=3
        )
    )
    assert new == 4  # never that of a deleted run


def test_runs_are_compared_over_time_and_per_cycle(open_app):
    app = open_app()
    make_runs(app, ("A", "B"))
    looped = Program((*CHARGE.steps, DischargeStep(Amps(1), 2.0), LoopStep(0, 3)), 4.0)
    db = database.open_for_writing(app.context.database)
    run = repository.create_run(
        db, "T 1", 1, "P", looped, DEFAULT_CELL.limits, datetime.now(UTC), "Loop"
    )
    for passes, charge_ah in ((0, 1.5), (1, 1.4)):
        for index, ah in ((0, charge_ah), (2, charge_ah - 0.1)):
            db.execute(
                "INSERT INTO step_results (run_id, at, step_index, passes, reason, elapsed_s,"
                " capacity_ah, energy_wh, end_voltage_v) VALUES (?, 1, ?, ?, 'cutoff', 9, ?, 5, 3)",
                (run, index, json.dumps({"3": passes} if passes else {}), ah),
            )
    repository.set_state(db, run, RunState.FINISHED, datetime.now(UTC))
    db.close()
    app.window.show_page("history")
    page, detail = app.window._history, app.window._history._detail
    wait(lambda: page._table.rowCount() == 3)
    page._table.selectRow(0)
    wait(lambda: detail._data)
    detail._view.setCurrentIndex(1)
    (line,) = detail._cycles._lines
    assert list(line.x) == [1, 2]
    assert line.upper == pytest.approx([1.4, 1.3]) and line.lower == pytest.approx([1.5, 1.4])
    page._table.selectAll()
    wait(lambda: len(detail._data) == 3)
    colors = [line.color for line in detail._cycles._lines]
    assert len(colors) == 1  # the others have no loop
    detail._view.setCurrentIndex(0)
    lines = detail._overlay._lines
    assert len({line.color for line in lines}) == 3 and lines[0].color == colors[0]
    assert detail._charts.currentWidget() is detail._overlay and detail._results.isHidden()


def test_the_program_being_written_survives_a_crash(open_app, tmp_path):
    first = open_app()
    page = first.window._program
    page._add("rest")
    page._name.setText("Half done")
    page._rename("Half done")
    kept = first.context.database.parent / "draft.json"
    wait(kept.exists)
    copy = tmp_path / "after_crash"
    copy.mkdir()
    shutil.copy(kept, copy)
    second = open_app(copy)
    assert second.window._program._name.text() == "Half done"
    assert second.window._program.unsaved
    assert len(second.context.draft.program.steps) == 1
    assert second.window._program._save()
    wait(lambda: not (copy / "draft.json").exists())
    (copy / "draft.json").write_text("{broken", encoding="utf-8")
    second.context.session.close()
    second._closing = True
    assert not open_app(copy).context.draft.program.steps


def test_no_line_is_drawn_over_the_time_after_a_power_cut(open_app):
    app = open_app()
    make_runs(app, ("A",))
    db = database.open_for_writing(app.context.database)
    db.execute("DELETE FROM samples")
    # Paused by the user at 2 s, cut short after 4 s, restored at 60 s.
    for at, phase in ((0, "running"), (1, "running"), (2, "paused"), (3, "running")):
        add_sample(db, at, phase)
    for at, phase in ((4, "running"), (60, "paused"), (61, "running")):
        add_sample(db, at, phase)
    db.close()
    history = History(app.context.database)
    curve = history.curve(1)
    history.close()
    assert curve.breaks == (4,)
    x, y = with_gaps(np.array(curve.seconds), np.array(curve.voltage_v), curve.breaks)
    assert list(x) == [0, 1, 2, 3, 4, 4, 60, 61] and np.flatnonzero(np.isnan(y)) == [5]


def add_sample(db, at, phase):
    db.execute(
        "INSERT INTO samples (run_id, at, step_index, passes, phase, current_a, voltage_v,"
        " step_elapsed_s, step_capacity_ah, step_energy_wh)"
        " VALUES (1, ?, 0, '{}', ?, 1, 3.1, 0, 0, 0)",
        (at, phase),
    )


def test_the_cell_must_be_chosen_for_a_channel(open_app):
    app = open_app()
    app.context.library.save("A", CHARGE, DEFAULT_CELL.name)
    dialog = run_dialog.RunDialog(app.context, app.window._actions, app.window, [("T", 0)])
    assert dialog._cell.currentIndex() == 0 and not dialog._assign.isEnabled()
    assert "Hãy chọn loại pin" in dialog._problem.text()
    pick_cell(dialog, "Samsung INR18650-35E 3.4 Ah")
    assert dialog._assign.isEnabled()
    text = dialog._summary.text()
    assert "sạc tối đa 2 A, xả tối đa 8 A" in text and DEFAULT_CELL.name in text
    dialog._save()
    item = app.context.assignments.get("T", 0)
    assert item.limits.charge_a == 2 and item.program.cell_capacity_ah == 3.4
    again = run_dialog.RunDialog(app.context, app.window._actions, app.window, [("T", 0)])
    assert again._cell.currentText() == item.cell_name  # what this channel already has


def test_a_program_for_another_kind_of_cell_is_refused(open_app):
    app = open_app()
    app.context.library.save("4.2 V", Program((ChargeStep(Amps(3), 4.2, Amps(0.1)),)))
    dialog = run_dialog.RunDialog(app.context, app.window._actions, app.window, [("T", 0)])
    pick_cell(dialog)  # 3.70 V at most
    assert not dialog._start.isEnabled() and not dialog._assign.isEnabled()
    pick_cell(dialog, "Samsung INR18650-35E 3.4 Ah")  # 2 A at most
    assert "sạc 2 A" in dialog._problem.text() and not dialog._assign.isEnabled()
    pick_cell(dialog, "Samsung INR21700-40T 4.0 Ah")
    assert dialog._assign.isEnabled()


def test_the_user_adds_a_cell_while_setting_a_channel(open_app, monkeypatch):
    app = open_app()
    app.context.library.save("A", CHARGE)
    problems = []

    def describe(dialog):
        assert dialog._capacity.value() == 0
        dialog._accept()
        problems.append(dialog._problem.text())
        dialog._name.setText(DEFAULT_CELL.name)
        dialog._accept()
        problems.append(dialog._problem.text())
        dialog._name.setText("Pin của tao")
        dialog._accept()
        problems.append(dialog._problem.text())
        dialog._from.setCurrentIndex(1)
        dialog._copy(1)
        dialog._min_v.setValue(2.1)
        dialog._accept()
        problems.append(dialog._problem.text())
        dialog._min_v.setValue(1.8)
        dialog._charge_a.setValue(3)
        dialog._accept()
        return dialog.result()

    monkeypatch.setattr(CellDialog, "exec", describe)
    dialog = run_dialog.RunDialog(app.context, app.window._actions, app.window, [("T", 0)])
    click(dialog, "Thêm loại pin…")
    assert len(set(problems)) == 4 and all(problems)
    assert dialog._cell.currentText() == "Pin của tao"
    limits = dialog._selected().limits
    assert (limits.min_voltage_v, limits.charge_a, limits.discharge_a) == (1.8, 3, 10)
    reopened = SettingsStore(app.context.settings._path).current.cells
    assert reopened[-1].name == "Pin của tao" and not reopened[-1].not_for_cycling


def test_a_number_still_being_typed_is_saved_by_ctrl_s(open_app):
    app = open_app()
    app.window.show()
    app.window.show_page("program")
    page = app.window._program
    page._add("discharge")
    page._name.setText("A")
    app.window.activateWindow()
    wait(lambda: QApplication.activeWindow() is app.window)
    box = page._form.findChildren(CurrentBox)[0].number
    box.setFocus()
    box.selectAll()
    QTest.keyClicks(box, "2")
    QTest.keyClick(box, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    assert app.context.library.get("A").steps[0].current.value == 2
    box.selectAll()
    QTest.keyClicks(box, "3")
    app.window._program._duplicate()
    assert [step.current.value for step in page._draft.program.steps] == [3, 3]

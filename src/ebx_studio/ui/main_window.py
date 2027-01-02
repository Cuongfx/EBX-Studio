"""The frame: navigation on the left, the chosen page on the right."""

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ebx_studio.core.faults import Fault
from ebx_studio.ui.channel.page import ChannelPage
from ebx_studio.ui.channel_actions import ChannelActions, Key
from ebx_studio.ui.context import Context
from ebx_studio.ui.curves.window import CurveWindow
from ebx_studio.ui.dashboard.page import DashboardPage
from ebx_studio.ui.dashboard.recovery_dialog import RecoveryDialog
from ebx_studio.ui.dashboard.run_dialog import RunDialog
from ebx_studio.ui.history.page import HistoryPage
from ebx_studio.ui.i18n.fault_text import fault_text
from ebx_studio.ui.program.page import ProgramPage
from ebx_studio.ui.settings.page import SettingsPage
from ebx_studio.ui.tester_finder import Found, TesterFinder
from ebx_studio.ui.widgets import ask, button, label, take_typed_number

MESSAGE_MS = 15_000


class MainWindow(QMainWindow):
    look_changed = Signal()
    close_requested = Signal()

    def __init__(self, context: Context) -> None:
        super().__init__()
        self._context = context
        self.setWindowTitle("EBX Studio")
        self.setMinimumSize(1080, 680)
        self.resize(1320, 820)
        actions = ChannelActions(context, self)
        actions.assign_requested.connect(self._choose_run)
        actions.detail_requested.connect(self._open_channel)
        actions.history_requested.connect(self._open_history)
        actions.started.connect(self.refresh_interrupted)
        self._actions = actions
        self._dashboard = DashboardPage(context, actions)
        self._program = ProgramPage(context, actions)
        self._history = HistoryPage(context)
        self._settings = SettingsPage(context)
        self._channel = ChannelPage(context, actions)
        self._pages = QStackedWidget()
        self._tabs = QButtonGroup(self)
        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._make_rail())
        layout.addWidget(self._pages, 1)
        self._pages.addWidget(self._channel)
        self.setCentralWidget(central)

        self._dashboard.channel_opened.connect(self._open_channel)
        self._dashboard.add_tester_requested.connect(self._settings.add_tester)
        self._dashboard.add_demo_requested.connect(self._settings.add_demo)
        self._dashboard.restore_requested.connect(self._offer_restore)
        self._dashboard.found_accepted.connect(self._use_found)
        self._channel.closed.connect(self.show_dashboard)
        self._settings.testers_changed.connect(self._dashboard.rebuild)
        self._settings.cells_changed.connect(self._program.reload_cells)
        self._settings.look_changed.connect(self.look_changed)
        self._history.deleted.connect(self.refresh_interrupted)
        self._curve_windows: list[CurveWindow] = []
        self._channel.expand_requested.connect(self.open_curves)
        self._history.expand_requested.connect(self.open_curves)
        context.store.faulted.connect(self._show_fault)
        context.store.orphan_stopped.connect(self._show_orphan)
        self._found = Found()
        self._finder = TesterFinder(context, self)
        self._finder.searched.connect(self._show_found)
        self.refresh_interrupted()

    def show_dashboard(self) -> None:
        self.show_page("dashboard")

    def show_page(self, name: str) -> None:
        names = ("dashboard", "program", "history", "settings")
        self._tabs.button(names.index(name)).setChecked(True)
        self._pages.setCurrentIndex(names.index(name))
        if name == "history":
            self._history.show_channel(None)

    def may_close(self) -> bool:
        """Offers to save the program being written."""
        take_typed_number()
        if self._program.unsaved:
            self.show_page("program")
        return self._program.may_leave()

    def come_forward(self) -> None:
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def show_message(self, text: str) -> None:
        self.statusBar().showMessage(text, MESSAGE_MS)

    def let_go(self) -> None:
        """Before the testers are closed or another window takes the place of this one."""
        self._finder.stop()
        for window in list(self._curve_windows):
            window.close()

    def open_curves(self, run_ids: list[int]) -> None:
        """No parent, so that it can lie behind this window or fill another screen."""
        window = next((w for w in self._curve_windows if w.run_ids == run_ids), None)
        if window is None:
            window = CurveWindow(self._context, run_ids)
            window.closed.connect(self._forget_curves)
            self._curve_windows.append(window)
        window.setWindowState(window.windowState() & ~Qt.WindowState.WindowMinimized)
        window.show()
        window.raise_()
        window.activateWindow()

    def _forget_curves(self) -> None:
        window = self.sender()
        self._curve_windows.remove(window)
        window.deleteLater()

    def _show_found(self, found: Found) -> None:
        if self._settings.switching:
            return
        self._found = found
        t, moved = self._context.texts, found.moved
        if moved and not self._runs_on(moved.name):
            port = found.ports[0]
            self._dashboard.show_found("")
            self._settings.move_tester(moved, port)
            self.show_message(t("found.moved", name=moved.name, old=moved.port, port=port))
        elif moved:
            text = t("found.moved_running", name=moved.name, port=found.ports[0])
            self._dashboard.show_found(text)
        elif found.ports:
            self._dashboard.show_found(t("found.new", port=found.ports[0]))
        else:
            self._dashboard.show_found("")

    def _use_found(self) -> None:
        found = self._found
        if not found.ports or self._settings.switching:
            return
        self._dashboard.show_found("")
        if found.moved:
            self._settings.move_tester(found.moved, found.ports[0], careful=True)
        else:
            self._settings.add_found(found.ports[0])
        self._found = Found()

    def _runs_on(self, tester: str) -> bool:
        return self._context.store.active_runs(tester) > 0

    def refresh_interrupted(self) -> None:
        def show(runs: list) -> None:
            self._context.interrupted = {(run.tester, run.channel) for run in runs}
            self._dashboard.show_interrupted(len(runs))

        self._context.background.run(self._context.session.interrupted_runs, show)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        event.ignore()  # the application closes once the testers are off
        QTimer.singleShot(0, self, self.close_requested.emit)

    def _make_rail(self) -> QWidget:
        t = self._context.texts
        rail = QWidget()
        rail.setObjectName("rail")
        rail.setFixedWidth(184)
        layout = QVBoxLayout(rail)
        layout.setContentsMargins(12, 20, 12, 16)
        layout.setSpacing(4)
        layout.addWidget(label("EBX Studio", "brand"))
        layout.addSpacing(16)
        pages = {
            "dashboard": self._dashboard,
            "program": self._program,
            "history": self._history,
            "settings": self._settings,
        }
        for number, (name, page) in enumerate(pages.items()):
            tab = button(t(f"nav.{name}"), lambda name=name: self.show_page(name), "nav")
            tab.setCheckable(True)
            tab.setChecked(number == 0)
            self._tabs.addButton(tab, number)
            layout.addWidget(tab)
            self._pages.addWidget(page)
        layout.addStretch()
        layout.addWidget(button(t("stop_all"), self._stop_all, "danger", t("tip.stop_all")))
        return rail

    def _open_channel(self, tester: str, channel: int) -> None:
        self._channel.open(tester, channel)
        self._tabs.button(0).setChecked(True)  # where "Back" leads
        self._pages.setCurrentWidget(self._channel)

    def _open_history(self, tester: str, channel: int) -> None:
        self.show_page("history")
        self._history.show_channel((tester, channel))

    def _choose_run(self, keys: list[Key]) -> None:
        RunDialog(self._context, self._actions, self, keys).exec()
        # Programs and cell types may have been added or deleted there.
        self._program.reload_draft()
        self._program.reload_cells()
        self._settings.show_cells()

    def _offer_restore(self) -> None:
        def show(runs: list) -> None:
            RecoveryDialog(self._context, runs, self).exec()
            self.refresh_interrupted()

        self._context.background.run(self._context.session.interrupted_runs, show)

    def _stop_all(self) -> None:
        t, session = self._context.texts, self._context.session
        if not ask(self, t, t("stop_all.ask"), t("stop_all"), careful=True):
            return
        for tester in self._context.settings.current.testers:
            self._context.background.run(
                lambda name=tester.name: session.request(name, lambda loop: loop.stop_all())
            )

    def _show_fault(self, tester: str, channel: int, fault: Fault) -> None:
        t = self._context.texts
        place = f"{tester}, {t('channel', n=channel + 1)}"
        # It stays until something else is shown.
        self.statusBar().showMessage(f"{place}: {fault_text(fault, t.language)}")

    def _show_orphan(self, tester: str, channel: int) -> None:
        t = self._context.texts
        self.show_message(t("orphan", place=f"{tester}, {t('channel', n=channel + 1)}"))

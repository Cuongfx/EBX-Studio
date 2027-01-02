"""Opens the session and the window, and closes both safely."""

import logging
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QByteArray, QLocale, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QProgressDialog

from ebx_studio.app.demo import DemoPorts
from ebx_studio.app.instance_lock import AlreadyRunningError
from ebx_studio.app.keep_awake import keep_awake
from ebx_studio.app.session import CloseReport, Session, TesterConfig
from ebx_studio.device.profiles import EBC_X0510A
from ebx_studio.storage.assignments import AssignmentStore
from ebx_studio.storage.draft_file import DraftFile
from ebx_studio.storage.program_library import ProgramLibrary
from ebx_studio.storage.settings import SettingsStore
from ebx_studio.ui.background import Background
from ebx_studio.ui.context import Context, Draft
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.icon import app_icon
from ebx_studio.ui.live_store import LiveStore
from ebx_studio.ui.main_window import MainWindow
from ebx_studio.ui.notifier import Notifier
from ebx_studio.ui.theme import DARK, LIGHT, TEXT_FONT, style_sheet
from ebx_studio.ui.widgets import ask, tell

AWAKE_CHECK_MS = 5_000

log = logging.getLogger(__name__)


class Application(QObject):
    _storage_failed = Signal(str)  # comes from the thread that writes the data

    def __init__(self, app: QApplication, data_folder: Path) -> None:
        """Raises AlreadyRunningError if another copy uses the same folder."""
        super().__init__()
        self._app = app
        self._session_closed = False
        self._closing = False
        app.setQuitOnLastWindowClosed(False)
        store = LiveStore()
        settings = SettingsStore(data_folder / "settings.json")
        look = settings.current
        session = Session(
            data_folder,
            [TesterConfig(s.name, s.port, EBC_X0510A) for s in look.testers],
            store.receive,
            lambda error: self._storage_failed.emit(str(error)),
            DemoPorts().open,
        )
        self.context = Context(
            session=session,
            store=store,
            background=Background(self._show_error),
            settings=settings,
            library=ProgramLibrary(data_folder / "programs.json"),
            assignments=AssignmentStore(data_folder / "assignments.json"),
            draft_file=DraftFile(data_folder / "draft.json"),
            database=data_folder / "runs.sqlite",
            texts=Texts(look.language),
            palette=DARK if look.dark else LIGHT,
            restored={},
        )
        kept = self.context.draft_file.read()
        if kept is not None:
            draft = Draft(kept.name, kept.program, False, kept.cell_name, kept.opened_as)
            self.context.draft = draft
        self.window = self._make_window()
        if kept is not None:
            self.window.show_message(self.context.texts("program.draft_kept"))
        self.window.restoreGeometry(QByteArray.fromBase64(look.window.encode()))
        self._notifier = Notifier(self.context, self)
        self._notifier.clicked.connect(lambda: self.window.come_forward())
        self._storage_failed.connect(self._show_storage_error)
        app.commitDataRequest.connect(self._windows_is_ending, Qt.ConnectionType.DirectConnection)
        self._awake = QTimer(self)
        self._awake.timeout.connect(lambda: keep_awake(store.active_runs() > 0))
        self._awake.start(AWAKE_CHECK_MS)

    def _make_window(self) -> MainWindow:
        self._app.setStyleSheet(style_sheet(self.context.palette))
        window = MainWindow(self.context)
        # Later, since the change comes from a widget of the window being replaced.
        window.look_changed.connect(self._change_look, Qt.ConnectionType.QueuedConnection)
        window.close_requested.connect(self._ask_to_close)
        return window

    def _change_look(self) -> None:
        look, old = self.context.settings.current, self.window
        self.context.texts = Texts(look.language)
        self.context.palette = DARK if look.dark else LIGHT
        self.window = self._make_window()
        self.window.restoreGeometry(old.saveGeometry())
        self.window.show_page("settings")
        self.window.show()
        old.let_go()
        old.hide()
        old.deleteLater()

    def _ask_to_close(self) -> None:
        if self._closing:
            return
        if not self.window.may_close():
            return
        t, running = self.context.texts, self.context.store.active_runs()
        if running and not ask(
            self.window, t, t("quit.ask", n=running), t("quit.now"), t("quit.title"), careful=True
        ):
            return
        self._closing = True
        self.window.let_go()
        busy = QProgressDialog(t("quit.stopping"), "", 0, 0, self.window)
        busy.setCancelButton(None)
        busy.setWindowTitle("EBX Studio")
        busy.setWindowModality(Qt.WindowModality.ApplicationModal)
        busy.show()
        self.context.background.run(self.context.session.close, self._closed, self._close_failed)

    def _closed(self, report: CloseReport) -> None:
        self._session_closed = True
        self._warn(report)
        self._leave()

    def _close_failed(self, error: Exception) -> None:
        self._show_error(error)
        self._leave()  # the watchdog and the testers' own timeout take over

    def _leave(self) -> None:
        # Not quit(): that asks the window to close, which it refuses, and the app
        # would stay open with its session gone.
        place = bytes(self.window.saveGeometry().toBase64()).decode()
        self.context.draft_file.clear()  # the user was asked what to do with it
        store = self.context.settings
        store.save(replace(store.current, window=place))
        self._notifier.close()  # else its icon stays in the taskbar
        self._app.exit(0)

    def _warn(self, report: CloseReport) -> None:
        t = self.context.texts
        if report.testers_not_confirmed_off:
            names = ", ".join(report.testers_not_confirmed_off)
            tell(self.window, t, t("quit.not_off", names=names), warning=True)
        if not report.all_saved:
            tell(self.window, t, t("quit.not_saved"), warning=True)

    def _windows_is_ending(self, _: object) -> None:
        """Windows waits only a few seconds, so nothing is asked. It may restart by
        itself, for example for an update, so the runs can be resumed."""
        if not self._closing:
            self._closing = True
            self.window.let_go()
            report = self.context.session.close(resumable=True)
            log.info("closed because Windows is ending: %s", report)

    def _show_error(self, error: Exception) -> None:
        t = self.context.texts
        text = f"{t('error')}: {error or type(error).__name__}"
        tell(self.window, t, text, warning=True)

    def _show_storage_error(self, error: str) -> None:
        self.window.show_message(self.context.texts("storage.error", error=error))


def run(app: QApplication, data_folder: Path) -> int:
    QLocale.setDefault(QLocale.c())  # a point as the decimal sign, as in the files
    app.setStyle("Fusion")
    app.setWindowIcon(app_icon())
    app.setFont(QFont(TEXT_FONT, 9))  # charts do not use the style sheet
    try:
        application = Application(app, data_folder)
    except AlreadyRunningError:
        t = Texts(SettingsStore(data_folder / "settings.json").current.language)
        tell(None, t, t("already_running"))
        return 1
    application.window.show()
    return app.exec()

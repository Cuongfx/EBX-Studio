"""Tell the user, even in another program, that a channel finished or has a fault."""

import winsound

from PySide6.QtCore import QObject, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from ebx_studio.core.faults import Fault
from ebx_studio.ui.context import Context
from ebx_studio.ui.i18n.fault_text import fault_text
from ebx_studio.ui.icon import app_icon

GATHER_MS = 1_000  # channels that end together make one message
SHOWN_LINES = 4


class Notifier(QObject):
    clicked = Signal()

    def __init__(self, context: Context, parent: QObject) -> None:
        super().__init__(parent)
        self._context = context
        self._lines: list[str] = []
        self._fault = False
        self._timer = QTimer(self, singleShot=True, interval=GATHER_MS)
        self._timer.timeout.connect(self._tell)
        self._tray: QSystemTrayIcon | None = None
        # A hidden window, as in the tests, stays silent.
        self._real = QGuiApplication.platformName() == "windows"
        if self._real and QSystemTrayIcon.isSystemTrayAvailable():
            self._tray = QSystemTrayIcon(app_icon(), self)
            self._tray.setToolTip("EBX Studio")
            self._tray.messageClicked.connect(self.clicked)
            self._tray.activated.connect(lambda _: self.clicked.emit())
            self._tray.show()
        context.store.finished.connect(self._finished)
        context.store.faulted.connect(self._faulted)

    def close(self) -> None:
        self._timer.stop()
        if self._tray:
            self._tray.hide()

    @Slot(str, int)
    def _finished(self, tester: str, channel: int) -> None:
        self._add(tester, channel, self._context.texts("notify.finished"))

    @Slot(str, int, object)
    def _faulted(self, tester: str, channel: int, fault: Fault) -> None:
        self._fault = True
        self._add(tester, channel, fault_text(fault, self._context.texts.language))

    def _add(self, tester: str, channel: int, text: str) -> None:
        line = f"{tester}, {self._context.texts('channel', n=channel + 1)}: {text}"
        if line not in self._lines:
            self._lines.append(line)
        if not self._timer.isActive():
            self._timer.start()

    def _tell(self) -> None:
        lines, fault = self._lines, self._fault
        self._lines, self._fault = [], False
        self._show(lines, fault)

    def _show(self, lines: list[str], fault: bool) -> None:
        if not self._real:
            return
        text = "\n".join(lines[:SHOWN_LINES])
        if len(lines) > SHOWN_LINES:
            text += f"\n+{len(lines) - SHOWN_LINES}"
        if self._tray:
            kinds = QSystemTrayIcon.MessageIcon
            self._tray.showMessage(
                "EBX Studio", text, kinds.Warning if fault else kinds.Information
            )
        for window in QApplication.topLevelWidgets():
            if window.isVisible() and window.isWindow():
                QApplication.alert(window)  # flashes in the taskbar until looked at
        if self._context.settings.current.sound:
            winsound.MessageBeep(winsound.MB_ICONHAND if fault else winsound.MB_ICONASTERISK)

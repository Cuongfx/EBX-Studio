"""Looks for testers in the background and says where they are."""

from dataclasses import dataclass

from PySide6.QtCore import QObject, QTimer, Signal

from ebx_studio.app.demo import is_demo
from ebx_studio.app.events import LinkState
from ebx_studio.device.finder import PortScanner, Scan
from ebx_studio.storage.settings import SavedTester
from ebx_studio.ui.context import Context

SEARCH_EVERY_MS = 3_000


@dataclass(frozen=True)
class Found:
    ports: tuple[str, ...] = ()  # testers the app does not use yet
    lost: tuple[SavedTester, ...] = ()  # saved ones whose port is gone

    @property
    def moved(self) -> SavedTester | None:
        """The saved tester that must be the one found. A tester has no serial number, so
        with more than one on either side only the user can tell."""
        return self.lost[0] if len(self.lost) == len(self.ports) == 1 else None


class TesterFinder(QObject):
    searched = Signal(object)  # Found

    def __init__(self, context: Context, parent: QObject) -> None:
        super().__init__(parent)
        self._context = context
        self._scanner = PortScanner()
        self._busy = self._stopped = False
        self._timer = QTimer(self, interval=SEARCH_EVERY_MS)
        self._timer.timeout.connect(self.search)
        self._timer.start()
        QTimer.singleShot(0, self, self.search)

    def stop(self) -> None:
        self._stopped = True  # a search may still be out; its window may be gone when it ends
        self._timer.stop()

    def search(self) -> None:
        if self._busy or self._stopped:
            return
        self._busy = True
        ports = {tester.port for tester in self._context.settings.current.testers}
        self._context.background.run(lambda: self._scanner.scan(ports), self._done, self._failed)

    def _done(self, scan: Scan) -> None:
        self._busy = False
        if self._stopped:
            return
        testers = self._context.settings.current.testers
        in_use = {tester.port for tester in testers}
        lost = tuple(tester for tester in testers if self._is_lost(tester, scan))
        self.searched.emit(Found(tuple(p for p in scan.testers if p not in in_use), lost))

    def _failed(self, _: Exception) -> None:
        self._busy = False  # logged already; the next search may work

    def _is_lost(self, tester: SavedTester, scan: Scan) -> bool:
        if is_demo(tester.port):
            return False
        link = self._context.store.link(tester.name)
        if link is LinkState.WRONG_DEVICE:
            return True
        return link is not LinkState.CONNECTED and tester.port not in scan.present

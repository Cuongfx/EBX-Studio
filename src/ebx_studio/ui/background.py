"""Run slow work off the UI thread and come back with the result."""

import logging
from collections.abc import Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

log = logging.getLogger(__name__)


class _Outcome(QObject):
    """Lives on the UI thread, so that its slots run there."""

    done = Signal(object)
    failed = Signal(object)

    def __init__(
        self,
        parent: QObject,
        on_done: Callable[[object], None],
        on_failed: Callable[[Exception], None],
    ) -> None:
        super().__init__(parent)
        self._on_done = on_done
        self._on_failed = on_failed
        self.done.connect(self._finish)
        self.failed.connect(self._fail)

    @Slot(object)
    def _finish(self, result: object) -> None:
        self.deleteLater()
        self._on_done(result)

    @Slot(object)
    def _fail(self, error: Exception) -> None:
        self.deleteLater()
        self._on_failed(error)


class _Job(QRunnable):
    def __init__(self, work: Callable[[], object], outcome: _Outcome) -> None:
        super().__init__()
        self._work = work
        self._outcome = outcome

    def run(self) -> None:
        try:
            result = self._work()
        except Exception as error:  # noqa: BLE001 - shown by the UI thread
            log.warning("background work failed", exc_info=True)
            self._outcome.failed.emit(error)
        else:
            self._outcome.done.emit(result)


class Background(QObject):
    """``on_error`` is used when a call gives no handler of its own."""

    def __init__(self, on_error: Callable[[Exception], None]) -> None:
        super().__init__()
        self._on_error = on_error
        self._pool = QThreadPool(self)

    def run(
        self,
        work: Callable[[], object],
        done: Callable[[object], None] = lambda result: None,
        failed: Callable[[Exception], None] | None = None,
    ) -> None:
        self._pool.start(_Job(work, _Outcome(self, done, failed or self._on_error)))

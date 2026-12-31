"""Allow one running app per data folder: a second one would take the first
one's runs for crashed."""

import msvcrt
from pathlib import Path


class AlreadyRunningError(Exception):
    pass


class InstanceLock:
    """Windows drops the lock when the process ends, however it ends."""

    def __init__(self, path: Path) -> None:
        self._file = path.open("a+b")
        self._file.seek(0)
        try:
            msvcrt.locking(self._file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            self._file.close()
            raise AlreadyRunningError(str(path)) from error

    def release(self) -> None:
        self._file.seek(0)
        msvcrt.locking(self._file.fileno(), msvcrt.LK_UNLCK, 1)
        self._file.close()

"""Starts the watchdog process and keeps it informed."""

import contextlib
import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from ebx_studio.watchdog.messages import Goodbye, Message, to_line

RESTART_PERIOD_S = 5.0

log = logging.getLogger(__name__)


class WatchdogLink:
    """Safe to call from every tester thread. If the watchdog dies it is started
    again; the testers keep running, since they also stop by themselves."""

    def __init__(self, log_file: Path) -> None:
        self._log_file = log_file
        self._lock = threading.Lock()
        self._process: subprocess.Popen | None = None
        self._started_at = 0.0

    def start(self) -> None:
        with self._lock:
            self._launch()

    @property
    def alive(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def send(self, message: Message) -> None:
        with self._lock:
            if not self.alive and time.monotonic() - self._started_at >= RESTART_PERIOD_S:
                log.error("the watchdog is gone; starting it again")
                self._launch()
            if self._process is None or self._process.stdin is None:
                return
            try:
                self._process.stdin.write(to_line(message))
                self._process.stdin.flush()
            except OSError as error:
                log.error("cannot reach the watchdog: %s", error)

    def close(self) -> None:
        """It may live on for a while to finish stopping a tester."""
        self.send(Goodbye())
        with self._lock:
            self._close_pipe()

    def _close_pipe(self) -> None:
        if self._process is not None and self._process.stdin is not None:
            with contextlib.suppress(OSError):  # the other end may be gone
                self._process.stdin.close()

    def _launch(self) -> None:
        self._close_pipe()
        self._started_at = time.monotonic()
        try:
            self._process = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "ebx_studio.watchdog",
                    str(os.getpid()),
                    str(self._log_file),
                ],
                stdin=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                env=os.environ | {"PYTHONPATH": os.pathsep.join(filter(None, sys.path))},
                # Its own group, so that Ctrl+C in a console does not end it too.
                creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP,
            )
        except OSError as error:
            log.error("cannot start the watchdog: %s", error)
            self._process = None

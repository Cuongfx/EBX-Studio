"""Watchdog process: ``python -m ebx_studio.watchdog APP_PID LOG_FILE``."""

import logging
import os
import queue
import signal
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import TextIO

from ebx_studio.watchdog.emergency_stop import stop_tester
from ebx_studio.watchdog.messages import from_line
from ebx_studio.watchdog.monitor import Monitor

CHECK_PERIOD_S = 1.0

log = logging.getLogger(__name__)


def main(app_pid: int, log_file: str) -> None:
    logging.basicConfig(
        filename=log_file,
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        encoding="utf-8",
    )
    lines: queue.Queue[str | None] = queue.Queue()
    threading.Thread(target=_read_lines, args=(sys.stdin, lines), daemon=True).start()
    monitor = Monitor()
    with ThreadPoolExecutor() as stops:  # leaving waits for the stops to finish
        while not monitor.finished:
            try:
                line = lines.get(timeout=CHECK_PERIOD_S)
            except queue.Empty:
                line = ""
            if line is None:
                ports = monitor.app_died()
                log.warning("the app died; stopping %s", sorted(ports) or "nothing")
            else:
                ports = monitor.receive(from_line(line)) if line else set()
            for port in ports:
                stops.submit(stop_tester, port)
            if not monitor.finished and monitor.app_is_hung():
                log.error("the app is hung; ending process %d", app_pid)
                _end_process(app_pid)  # frees the port; the pipe then closes


def _read_lines(source: TextIO, lines: "queue.Queue[str | None]") -> None:
    for line in source:
        lines.put(line)
    lines.put(None)


def _end_process(pid: int) -> None:
    try:
        os.kill(pid, signal.SIGTERM)  # on Windows this ends it at once
    except OSError as error:
        log.error("cannot end process %d: %s", pid, error)


if __name__ == "__main__":
    main(int(sys.argv[1]), sys.argv[2])

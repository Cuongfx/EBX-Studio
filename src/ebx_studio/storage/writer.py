"""The one thread that writes to the database, committing about once a second."""

import logging
import queue
import sqlite3
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future
from pathlib import Path

from ebx_studio.storage.database import open_for_writing

COMMIT_PERIOD_S = 1.0
RETRY_PERIOD_S = 1.0
CLOSE_TIMEOUT_S = 10.0

log = logging.getLogger(__name__)

type Job = Callable[[sqlite3.Connection], object]


class DatabaseWriter:
    """If the disk refuses a batch it is kept in memory and tried again, so a
    full disk loses nothing as long as space returns before the app closes."""

    def __init__(self, path: Path, on_error: Callable[[Exception], None]) -> None:
        self._path = path
        self._on_error = on_error
        self._jobs: queue.Queue[tuple[Job, Future] | None] = queue.Queue()
        self._closing = threading.Event()
        self._all_saved = True
        self._ready: Future = Future()
        self._thread = threading.Thread(target=self._run, name="database-writer")

    def start(self) -> None:
        """Raises if the database cannot be opened."""
        self._thread.start()
        self._ready.result()

    def post(self, job: Job) -> None:
        """Save soon; nobody waits."""
        self._jobs.put((job, Future()))

    def submit(self, job: Job) -> Future:
        """Save now. The future resolves once the result is on disk."""
        if not self._thread.is_alive():  # nobody would ever answer
            raise RuntimeError("the database is closed")
        future: Future = Future()
        self._jobs.put((job, future))
        self._jobs.put(None)
        return future

    def close(self) -> bool:
        """Save what is left. False if some of it could not be saved."""
        self._closing.set()
        self._jobs.put(None)
        self._thread.join()
        return self._all_saved

    def _run(self) -> None:
        try:
            connection = open_for_writing(self._path)
        except Exception as error:  # noqa: BLE001 - raised again in start()
            self._ready.set_exception(error)
            return
        self._ready.set_result(None)
        try:
            while not (self._closing.is_set() and self._jobs.empty()):
                self._save(connection, self._collect())
        finally:
            connection.close()

    def _collect(self) -> list[tuple[Job, Future]]:
        """Gather jobs until the period ends or someone waits for a result."""
        batch = []
        deadline = time.monotonic() + COMMIT_PERIOD_S
        while (left_s := deadline - time.monotonic()) > 0:
            try:
                item = self._jobs.get(timeout=left_s)
            except queue.Empty:
                break
            if item is None:
                break
            batch.append(item)
        return batch

    def _save(self, connection: sqlite3.Connection, batch: list[tuple[Job, Future]]) -> None:
        give_up_at = None
        while batch:
            try:
                outcomes = _write(connection, batch)
            except sqlite3.OperationalError as error:
                log.error("cannot save, will try again: %s", error)
                self._on_error(error)
                if self._closing.is_set():
                    give_up_at = give_up_at or time.monotonic() + CLOSE_TIMEOUT_S
                    if time.monotonic() >= give_up_at:
                        self._all_saved = False
                        for _, future in batch:
                            future.set_exception(error)
                        return
                time.sleep(RETRY_PERIOD_S)
                continue
            for (_, future), (result, error) in zip(batch, outcomes, strict=True):
                if error is None:
                    future.set_result(result)
                else:
                    future.set_exception(error)
            return


def _write(
    connection: sqlite3.Connection, batch: list[tuple[Job, Future]]
) -> list[tuple[object, Exception | None]]:
    """One transaction. A job that is wrong in itself fails alone."""
    outcomes: list[tuple[object, Exception | None]] = []
    try:
        connection.execute("BEGIN IMMEDIATE")
        for job, _ in batch:
            connection.execute("SAVEPOINT job")
            try:
                outcomes.append((job(connection), None))
            except sqlite3.OperationalError:
                raise
            except Exception as error:
                log.exception("a database job failed")
                connection.execute("ROLLBACK TO job")
                outcomes.append((None, error))
            connection.execute("RELEASE job")
        connection.execute("COMMIT")
    except sqlite3.OperationalError:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        raise
    return outcomes

"""The thread that owns one tester's COM port."""

import logging
import queue
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future

from ebx_studio.app.tester_loop import TesterLoop
from ebx_studio.core.faults import FaultCode

POLL_PERIOD_S = 0.5
POLL_SHARE = 0.6  # of the period; a step that would end during a poll is ended before it
SHUTDOWN_TIMEOUT_S = 10.0
CRASHES_TO_GIVE_UP = 3

log = logging.getLogger(__name__)

type Request = Callable[[TesterLoop], object]


class TesterWorker:
    """Events are emitted on this thread; the UI must hand them to its own."""

    def __init__(
        self,
        loop: TesterLoop,
        name: str,
        period_s: float = POLL_PERIOD_S,
        on_beat: Callable[[bool], None] = lambda may_have_output: None,
        on_exit: Callable[[bool], None] = lambda all_off: None,
    ) -> None:
        """``on_beat`` is called after every poll, ``on_exit`` once the port is closed."""
        self._loop = loop
        self._period_s = period_s
        self._on_beat = on_beat
        self._on_exit = on_exit
        self._requests: queue.Queue[tuple[Request, Future]] = queue.Queue()
        self._closing = threading.Event()
        self._stopped_cleanly = False
        # Not a daemon: the process must not exit before the outputs are off.
        self._thread = threading.Thread(target=self._run, name=f"tester-{name}")

    def start(self) -> None:
        self._thread.start()

    def submit(self, request: Request) -> Future:
        """Run ``request`` on the worker thread; its error lands in the future."""
        if self._closing.is_set():
            raise RuntimeError("the worker is shutting down")
        future: Future = Future()
        self._requests.put((request, future))
        return future

    def shutdown(self, timeout_s: float = SHUTDOWN_TIMEOUT_S) -> bool:
        """Stop every output and close the port. True if all were confirmed off."""
        self._closing.set()
        self._requests.put((lambda loop: None, Future()))  # wake the thread
        self._thread.join(timeout_s * 2)
        return self._stopped_cleanly

    def _run(self) -> None:
        crashes = 0
        try:
            while not self._closing.is_set() and crashes < CRASHES_TO_GIVE_UP:
                next_at = time.monotonic() + self._period_s  # reading takes part of the period
                crashes = 0 if self._guarded(self._loop.tick) else crashes + 1
                self._on_beat(self._loop.may_have_output)
                self._wait(until=next_at)
            self._stop_outputs()
        finally:
            # If anything is still on, silence makes the tester stop by itself.
            self._closing.set()
            self._refuse_waiting_requests()
            self._loop.close()
            self._on_exit(self._stopped_cleanly)

    def _guarded(self, action: Callable[[], None]) -> bool:
        try:
            action()
        except Exception:  # a bug must still lead to a stop
            log.exception("tester loop failed; stopping all channels")
            self._loop.abort(FaultCode.INTERNAL_ERROR)
            return False
        return True

    def _wait(self, until: float) -> None:
        """Serve requests and end steps on time until the next poll. What is already
        waiting is served even when the last poll took too long. Steps that end one
        after another put the poll off by one period at most: it checks the limits."""
        while not self._closing.is_set():
            ahead_s = until - time.monotonic()
            left_s = max(0.0, ahead_s)
            due_in_s = self._loop.due_in_s
            step_ends_first = due_in_s is not None and due_in_s <= min(
                left_s + POLL_SHARE * self._period_s, ahead_s + self._period_s
            )
            if step_ends_first:
                if due_in_s == 0:
                    self._guarded(self._loop.finish_due)
                    continue
                left_s = due_in_s
            try:
                request, future = self._requests.get(timeout=left_s)
            except queue.Empty:
                if step_ends_first:
                    continue
                return
            try:
                future.set_result(request(self._loop))
            except Exception as error:  # noqa: BLE001 - belongs to whoever asked
                future.set_exception(error)

    def _stop_outputs(self) -> None:
        self._loop.stop_all()
        deadline = time.monotonic() + SHUTDOWN_TIMEOUT_S
        while time.monotonic() < deadline:
            self._guarded(self._loop.tick)
            self._on_beat(self._loop.may_have_output)
            if self._loop.all_off:
                self._stopped_cleanly = True
                return
            time.sleep(min(self._period_s, 0.2))

    def _refuse_waiting_requests(self) -> None:
        while True:
            try:
                _, future = self._requests.get_nowait()
            except queue.Empty:
                return
            future.set_exception(RuntimeError("the worker has shut down"))

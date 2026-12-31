"""Decides, from the app's messages, when a tester must be stopped."""

import time
from collections.abc import Callable

from ebx_studio.watchdog.messages import Beat, Goodbye, Message, Release, TakeOver

# Longer than the slowest honest gap: a stop of all channels with no replies
# takes about 7 s. Shorter than the 30 s after which the tester stops itself.
HUNG_AFTER_S = 15.0
# The computer was asleep if the monitor itself was not called for this long.
ASLEEP_AFTER_S = 5.0


class Monitor:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._beats: dict[str, tuple[float, bool]] = {}  # port -> time, may have output
        self._last_check = clock()
        self.finished = False

    def receive(self, message: Message) -> set[str]:
        """Returns ports to stop now."""
        match message:
            case Beat(port, may_have_output):
                self._beats[port] = (self._clock(), may_have_output)
            case TakeOver(port):
                self._beats.pop(port, None)
                return {port}
            case Release(port):
                self._beats.pop(port, None)
            case Goodbye():
                self.finished = True
        return set()

    def app_died(self) -> set[str]:
        """The pipe closed. Returns ports to stop now."""
        self.finished = True
        return {port for port, (_, may_have_output) in self._beats.items() if may_have_output}

    def app_is_hung(self) -> bool:
        """Call about once a second."""
        now = self._clock()
        slept = now - self._last_check > ASLEEP_AFTER_S
        self._last_check = now
        if slept:
            self._beats = {port: (now, on) for port, (_, on) in self._beats.items()}
        return any(on and now - at > HUNG_AFTER_S for at, on in self._beats.values())

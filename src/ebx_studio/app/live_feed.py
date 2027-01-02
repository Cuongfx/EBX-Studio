"""Shows other programs what every channel reads right now, also those without a test.

The database only has the readings of tests. This is one small file, written over and
over, that the live view reads."""

import contextlib
import json
import logging
import threading
from dataclasses import asdict, dataclass
from pathlib import Path

from ebx_studio.app.events import ChannelSampled, Event, LinkChanged, LinkState

FILE_NAME = "live.json"
WRITE_EVERY_S = 0.5
TRIES = 5  # Windows refuses to replace a file while someone reads it
TRY_AGAIN_S = 0.02

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChannelNow:
    at: float
    voltage_v: float
    current_a: float
    run_id: int | None = None
    phase: str | None = None  # None without a test
    fault: str | None = None


@dataclass(frozen=True)
class TesterNow:
    name: str
    port: str
    link: str | None  # None until the first contact
    channels: dict[int, ChannelNow]


@dataclass(frozen=True)
class Now:
    open: bool  # False once the app was closed the normal way
    testers: tuple[TesterNow, ...]


class LiveFeed:
    """Has a thread of its own, so that a slow disk never delays a tester."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._testers: dict[str, TesterNow] = {}
        self._closing = threading.Event()
        self._works = True
        self._thread = threading.Thread(target=self._run, name="live-feed", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def add(self, tester: str, port: str) -> None:
        with self._lock:
            self._testers[tester] = TesterNow(tester, port, None, {})

    def remove(self, tester: str) -> None:
        with self._lock:
            self._testers.pop(tester, None)

    def receive(self, tester: str, event: Event) -> None:
        """Called on tester threads; only remembers."""
        with self._lock:
            now = self._testers.get(tester)
            if now is None:
                return
            match event:
                case LinkChanged(_, state, _):
                    channels = now.channels if state is LinkState.CONNECTED else {}
                    self._testers[tester] = TesterNow(now.name, now.port, state.value, channels)
                case ChannelSampled():
                    now.channels[event.channel] = _channel(event)

    def close(self) -> None:
        self._closing.set()
        if self._thread.is_alive():
            self._thread.join(2.0)
        self._write(is_open=False)

    def _run(self) -> None:
        while not self._closing.wait(WRITE_EVERY_S):
            self._write(is_open=True)

    def _write(self, is_open: bool) -> None:
        with self._lock:
            now = Now(is_open, tuple(self._testers.values()) if is_open else ())
            text = json.dumps(asdict(now))
        draft = self._path.with_suffix(".live-tmp")
        try:
            draft.write_text(text, encoding="utf-8")
            self._replace(draft)
        except OSError as error:
            if self._works:  # said once, not twice a second
                log.warning("cannot write the live file: %s", error)
            self._works = False
        else:
            self._works = True

    def _replace(self, draft: Path) -> None:
        for _ in range(TRIES - 1):
            with contextlib.suppress(PermissionError):
                draft.replace(self._path)
                return
            threading.Event().wait(TRY_AGAIN_S)
        draft.replace(self._path)


def read_now(path: Path) -> Now | None:
    """None if there is no such file, for example with an older app."""
    try:
        content = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    testers = tuple(
        TesterNow(
            it["name"],
            it["port"],
            it["link"],
            {int(number): ChannelNow(**values) for number, values in it["channels"].items()},
        )
        for it in content["testers"]
    )
    return Now(content["open"], testers)


def _channel(event: ChannelSampled) -> ChannelNow:
    run = event.run
    return ChannelNow(
        event.at.timestamp(),
        event.reading.voltage_v,
        event.reading.current_a or 0.0,
        event.run_id,
        run.phase.value if run else None,
        run.fault.code.value if run and run.fault else None,
    )

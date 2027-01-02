"""Reads what every channel does, as another process writes it. Read only."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from ebx_studio.app.live_feed import FILE_NAME, Now, TesterNow, read_now
from ebx_studio.liveview.reader import Followed, follow
from ebx_studio.liveview.test_status import TestLine
from ebx_studio.liveview.test_status import read as read_tests
from ebx_studio.storage.history import History

LOG_TAIL = 2_000  # bytes

type Key = tuple[str, int]  # tester, channel


@dataclass(frozen=True)
class Overview:
    now: Now | None = None  # None: no app has written here
    runs: Mapping[Key, Followed] = field(default_factory=dict)
    tests: tuple[TestLine, ...] = ()
    watchdog: str = ""  # its last words


def look_at_all(folder: Path, before: Overview) -> Overview:
    now = read_now(folder / FILE_NAME)
    runs = _runs(folder / "runs.sqlite", now.testers if now else (), before.runs)
    return Overview(now, runs, read_tests(folder), _last_line(folder / "watchdog.log"))


def _runs(
    path: Path, testers: tuple[TesterNow, ...], before: Mapping[Key, Followed]
) -> dict[Key, Followed]:
    wanted = {
        (tester.name, number): channel.run_id
        for tester in testers
        for number, channel in tester.channels.items()
        if channel.run_id is not None
    }
    if not wanted or not path.exists():
        return {}
    history = History(path)
    try:
        found = {}
        for key, run_id in wanted.items():
            run = next(iter(history.runs(1, key)), None)
            if run is not None and run.id == run_id:
                found[key] = follow(history, run, before.get(key))
        return {key: run for key, run in found.items() if run is not None}
    finally:
        history.close()


def _last_line(path: Path) -> str:
    try:
        with path.open("rb") as file:
            file.seek(0, 2)
            file.seek(max(0, file.tell() - LOG_TAIL))
            lines = file.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return ""
    return lines[-1] if lines else ""

"""Lines sent from the app to the watchdog, one JSON object each."""

import json
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Beat:
    """The app's thread for this port is alive."""

    port: str
    may_have_output: bool


@dataclass(frozen=True)
class TakeOver:
    """The app gave up on this port and closed it; stop the tester."""

    port: str


@dataclass(frozen=True)
class Release:
    """The port is closed and every output was confirmed off."""

    port: str


@dataclass(frozen=True)
class Goodbye:
    """The app is exiting normally."""


type Message = Beat | TakeOver | Release | Goodbye

_KINDS = {cls.__name__: cls for cls in (Beat, TakeOver, Release, Goodbye)}


def to_line(message: Message) -> str:
    return json.dumps({"kind": type(message).__name__, **asdict(message)}) + "\n"


def from_line(line: str) -> Message:
    content = json.loads(line)
    return _KINDS[content.pop("kind")](**content)

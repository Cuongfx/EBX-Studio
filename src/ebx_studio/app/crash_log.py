"""Write down where the app was when it is ended by an error outside Python.

Such a crash raises no exception, so without this it would leave no trace at all."""

import faulthandler
from datetime import datetime
from pathlib import Path
from typing import TextIO

NAME = "crash.log"
MOST_BYTES = 1_000_000

_kept: list[TextIO] = []  # the file must stay open as long as the app runs


def record_crashes(folder: Path) -> None:
    """Windows also reports some errors that it goes on from, so an entry does not always
    mean that the app ended there."""
    path = folder / NAME
    too_long = path.exists() and path.stat().st_size > MOST_BYTES
    file = path.open("w" if too_long else "a", encoding="utf-8")
    file.write(f"\n--- started {datetime.now():%Y-%m-%d %H:%M:%S}\n")
    file.flush()
    faulthandler.enable(file)
    _kept.append(file)

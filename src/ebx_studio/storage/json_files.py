"""Small JSON files that survive a crash while being written."""

import os
from pathlib import Path

from ebx_studio.storage import json_codec


def write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_suffix(".tmp")
    with draft.open("w", encoding="utf-8") as file:
        file.write(json_codec.dumps(value))
        file.flush()
        os.fsync(file.fileno())
    draft.replace(path)


def read(path: Path) -> object:
    return json_codec.loads(path.read_text(encoding="utf-8"))

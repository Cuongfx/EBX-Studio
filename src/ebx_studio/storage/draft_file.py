"""The program being written, kept so that a crash does not lose it."""

import logging
from dataclasses import dataclass
from pathlib import Path

from ebx_studio.core.program import Program
from ebx_studio.storage import json_codec, json_files

log = logging.getLogger(__name__)


@json_codec.register
@dataclass(frozen=True)
class SavedDraft:
    name: str
    program: Program
    cell_name: str
    opened_as: str


class DraftFile:
    def __init__(self, path: Path) -> None:
        self._path = path

    def read(self) -> SavedDraft | None:
        """None as well if the file is damaged: the app must start all the same."""
        if not self._path.exists():
            return None
        try:
            draft = json_files.read(self._path)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            log.warning("cannot read %s", self._path, exc_info=True)
            return None
        return draft if isinstance(draft, SavedDraft) else None

    def save(self, draft: SavedDraft) -> None:
        json_files.write(self._path, draft)

    def clear(self) -> None:
        self._path.unlink(missing_ok=True)

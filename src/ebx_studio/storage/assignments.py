"""The program set for each channel, ready to be started."""

from dataclasses import dataclass
from pathlib import Path

from ebx_studio.core.program import Program
from ebx_studio.core.protection import ChannelLimits
from ebx_studio.storage import json_codec, json_files


@json_codec.register
@dataclass(frozen=True)
class Assignment:
    """Holds a copy of the program, so later edits in the library do not
    change what a channel is about to do."""

    tester: str
    channel: int
    name: str
    program: Program
    limits: ChannelLimits
    cell_name: str


class AssignmentStore:
    def __init__(self, path: Path) -> None:
        self._path = path
        saved = json_files.read(path) if path.exists() else ()
        self._items: dict[tuple[str, int], Assignment] = {
            (item.tester, item.channel): item for item in saved
        }

    def get(self, tester: str, channel: int) -> Assignment | None:
        return self._items.get((tester, channel))

    def of_tester(self, tester: str) -> list[Assignment]:
        found = [item for item in self._items.values() if item.tester == tester]
        return sorted(found, key=lambda item: item.channel)

    def save(self, assignments: list[Assignment]) -> None:
        changed = self._items | {(item.tester, item.channel): item for item in assignments}
        json_files.write(self._path, tuple(changed.values()))
        self._items = changed

    def remove(self, tester: str, channel: int) -> None:
        left = {key: item for key, item in self._items.items() if key != (tester, channel)}
        json_files.write(self._path, tuple(left.values()))
        self._items = left

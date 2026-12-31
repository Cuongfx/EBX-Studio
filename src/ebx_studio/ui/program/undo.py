"""Steps as they were before each change."""

from dataclasses import dataclass, field

from ebx_studio.core.program import Step

MOST = 200


@dataclass(frozen=True)
class Snapshot:
    steps: tuple[Step, ...]
    selected: int


@dataclass
class UndoStack:
    _past: list[Snapshot] = field(default_factory=list)
    _future: list[Snapshot] = field(default_factory=list)

    @property
    def can_undo(self) -> bool:
        return bool(self._past)

    @property
    def can_redo(self) -> bool:
        return bool(self._future)

    def clear(self) -> None:
        self._past.clear()
        self._future.clear()

    def remember(self, now: Snapshot) -> None:
        """Call before a change."""
        self._past.append(now)
        del self._past[:-MOST]
        self._future.clear()

    def undo(self, now: Snapshot) -> Snapshot:
        self._future.append(now)
        return self._past.pop()

    def redo(self, now: Snapshot) -> Snapshot:
        self._past.append(now)
        return self._future.pop()

"""The saved readings of a run as arrays. A run that goes on is read piece by piece."""

import sqlite3
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ebx_studio.core.run_types import Phase
from ebx_studio.storage.database import open_for_reading
from ebx_studio.storage.history import OUTAGE_S, read_passes

MOST_READINGS = 400_000  # of one run; about 55 h at two per second
_ROWS = 20_000
_COLUMNS = (
    "id, at, voltage_v, current_a, step_index, step_elapsed_s, step_capacity_ah,"
    " step_energy_wh, passes, phase"
)


@dataclass(frozen=True)
class Samples:
    """``passes`` holds places in ``passes_found``."""

    seconds: np.ndarray
    voltage_v: np.ndarray
    current_a: np.ndarray
    step_index: np.ndarray
    step_s: np.ndarray
    step_ah: np.ndarray
    step_wh: np.ndarray
    passes: np.ndarray
    passes_found: tuple[str, ...] = ()
    breaks: tuple[float, ...] = ()  # the last second before nothing was measured
    start_s: float = 0.0  # the time of day of the first one
    stride: int = 1  # every how many readings one is kept
    read: int = 0  # how many there were, kept or not
    last_id: int = 0
    last_at: float = 0.0
    last_phase: str = ""

    def __len__(self) -> int:
        return len(self.seconds)

    def completed_passes(self, place: int) -> dict[int, int]:
        return read_passes(self.passes_found[self.passes[place]])


NOTHING = Samples(*(np.empty(0) for _ in range(3)), np.empty(0, int), *(np.empty(0),) * 3,
                  np.empty(0, int))  # fmt: skip


def read_samples(
    database: Path, run_id: int, known: Samples = NOTHING, most: int = MOST_READINGS
) -> Samples:
    """What is ``known`` is kept and only later readings are fetched."""
    db = open_for_reading(database)
    try:
        if not known.read:
            count = db.execute(
                "SELECT count(*) FROM samples WHERE run_id = ?", (run_id,)
            ).fetchone()[0]
            known = _with(known, stride=max(1, -(-count // most)))
        rows = db.execute(
            f"SELECT {_COLUMNS} FROM samples WHERE run_id = ? AND id > ? ORDER BY id",
            (run_id, known.last_id),
        )
        parts = _Parts(known)
        while found := rows.fetchmany(_ROWS):
            parts.add(found)
        return parts.joined()
    finally:
        db.close()


def _with(samples: Samples, **changes: object) -> Samples:
    return Samples(**(samples.__dict__ | changes))


class _Parts:
    def __init__(self, known: Samples) -> None:
        self._known = known
        self._arrays: list[list[np.ndarray]] = [
            [known.seconds], [known.voltage_v], [known.current_a], [known.step_index],
            [known.step_s], [known.step_ah], [known.step_wh], [known.passes],
        ]  # fmt: skip
        self._places = {text: place for place, text in enumerate(known.passes_found)}
        self._breaks = list(known.breaks)
        self._start = known.start_s if known.read else None
        self._read = known.read
        self._last = (known.last_id, known.last_at, known.last_phase)

    def add(self, rows: list[sqlite3.Row]) -> None:
        ids, at, volts, amps, steps, times, ah, wh, passes, phases = zip(*rows, strict=True)
        if self._start is None:
            self._start = at[0]
        self._find_breaks(at, phases)
        codes = [self._places.setdefault(text, len(self._places)) for text in passes]
        stride = self._known.stride
        keep = slice(-self._read % stride, None, stride)
        found = (
            np.array(at) - self._start,
            np.array(volts, dtype=float),
            np.array([value or 0.0 for value in amps]),
            np.array(steps, dtype=int),
            np.array(times, dtype=float),
            np.array(ah, dtype=float),
            np.array(wh, dtype=float),
            np.array(codes, dtype=int),
        )
        for arrays, values in zip(self._arrays, found, strict=True):
            arrays.append(values[keep])
        self._read += len(rows)
        self._last = (ids[-1], at[-1], phases[-1])

    def _find_breaks(self, at: tuple[float, ...], phases: tuple[str, ...]) -> None:
        """As ``History`` does: a restored run begins paused, after a while without any."""
        _, before, phase_before = self._last
        paused = Phase.PAUSED.value
        for now, phase in zip(at, phases, strict=True):
            if phase == paused != phase_before and phase_before and now - before > OUTAGE_S:
                self._breaks.append(before - self._start)
            before, phase_before = now, phase

    def joined(self) -> Samples:
        last_id, last_at, last_phase = self._last
        return Samples(
            *(np.concatenate(arrays) for arrays in self._arrays),
            passes_found=tuple(self._places),
            breaks=tuple(self._breaks),
            start_s=self._start or 0.0,
            stride=self._known.stride,
            read=self._read,
            last_id=last_id,
            last_at=last_at,
            last_phase=last_phase,
        )

"""Follows one saved run while another process writes it. Read only."""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from ebx_studio.core.program import Program
from ebx_studio.core.run_types import Phase
from ebx_studio.storage.history import OUTAGE_S, Curve, History, Reading, RunSummary, StepRow
from ebx_studio.storage.run_repository import RunState

RECENT_RUNS = 20
MOST_POINTS = 40_000  # then the curve is read again, thinned


@dataclass(frozen=True)
class Followed:
    """A run as it stands after one look at the file."""

    run: RunSummary
    program: Program
    latest: Reading | None = None
    steps: Sequence[StepRow] = ()
    curve: Curve = field(default_factory=lambda: Curve([], [], []))


@dataclass(frozen=True)
class Look:
    runs: tuple[RunSummary, ...]  # the latest first
    followed: Followed | None


def look(path: Path, wanted: int | None, before: Followed | None) -> Look:
    """``wanted`` is a run, or None for the latest one, running ones first.

    The file is opened for a moment only, so the app is never held up by it."""
    if not path.exists():
        return Look((), None)
    history = History(path)
    try:
        runs = tuple(history.runs(RECENT_RUNS))
        run = _choose(runs, wanted)
        return Look(runs, _follow(history, run, before) if run else None)
    finally:
        history.close()


def _choose(runs: Sequence[RunSummary], wanted: int | None) -> RunSummary | None:
    for run in runs:
        if run.id == wanted:
            return run
    running = [run for run in runs if run.state is RunState.RUNNING]
    return next(iter(running or runs), None)


def _follow(history: History, run: RunSummary, before: Followed | None) -> Followed | None:
    if before is None or before.run.id != run.id:
        return _read_all(history, run)
    new = history.readings_after(run.id, before.latest.id if before.latest else 0)
    if new and new[-1].step_index >= len(before.program.steps):
        return _read_all(history, run)  # it was edited, or is at its end
    if not new:
        return replace(before, run=run, steps=history.steps(run.id))
    curve = before.curve
    restored = (
        before.latest is not None
        and new[0].phase is Phase.PAUSED
        and new[0].at - before.latest.at > OUTAGE_S
    )
    if restored or not curve.seconds or len(curve.seconds) + len(new) > MOST_POINTS:
        return _read_all(history, run)
    curve = _longer(curve, new)
    return replace(before, run=run, latest=new[-1], steps=history.steps(run.id), curve=curve)


def _read_all(history: History, run: RunSummary) -> Followed | None:
    program = history.program(run.id)
    if program is None:
        return None  # deleted a moment ago
    latest = history.last_reading(run.id)
    curve = history.curve(run.id)
    if latest is not None and curve.seconds:
        # The app may have saved more in between, and thinning may drop the last one.
        end_s = curve.start_s + curve.seconds[-1]
        newest = [latest, *history.readings_after(run.id, latest.id)]
        latest = newest[-1]
        curve = _longer(curve, [reading for reading in newest if reading.at > end_s])
    return Followed(run, program, latest, history.steps(run.id), curve)


def _longer(curve: Curve, new: Sequence[Reading]) -> Curve:
    return replace(
        curve,
        seconds=[*curve.seconds, *(reading.at - curve.start_s for reading in new)],
        voltage_v=[*curve.voltage_v, *(reading.voltage_v for reading in new)],
        current_a=[*curve.current_a, *(reading.current_a for reading in new)],
    )

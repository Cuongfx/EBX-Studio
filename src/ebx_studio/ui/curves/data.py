"""Read the runs of the window; only what is new once they are known."""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from ebx_studio.analysis.run_curve import RunCurve
from ebx_studio.storage.history import History, RunSummary
from ebx_studio.storage.run_repository import RunState
from ebx_studio.storage.samples import NOTHING, read_samples

TOGETHER_S = 600.0  # started within this time, the same test counts as one experiment


@dataclass(frozen=True)
class LoadedRun:
    summary: RunSummary
    curve: RunCurve

    @property
    def runs(self) -> bool:
        return self.summary.state is RunState.RUNNING


def read_runs(
    database: Path, run_ids: Iterable[int], known: dict[int, LoadedRun]
) -> dict[int, LoadedRun]:
    """A run that was deleted is left out."""
    history, found = History(database), {}
    try:
        for run_id in run_ids:
            old = known.get(run_id)
            # Before the readings: a run that ends meanwhile is read once more.
            summary = history.run(run_id)
            if summary is None:
                continue
            if old is not None and not old.runs and old.summary == summary:
                found[run_id] = old
                continue
            program = history.program(run_id)
            samples = read_samples(database, run_id, old.curve.samples if old else NOTHING)
            if program is not None:
                curve = RunCurve(program, samples, history.steps(run_id))
                curve.parts  # noqa: B018 - worked out here, off the UI thread
                found[run_id] = LoadedRun(summary, curve)
        return found
    finally:
        history.close()


def offered_runs(database: Path, run_ids: list[int]) -> list[RunSummary]:
    """The chosen runs; for a single one also those that ran along with it."""
    history = History(database)
    try:
        chosen = [run for run in map(history.run, run_ids) if run is not None]
        if len(chosen) == 1:
            return history.started_with(chosen[0], TOGETHER_S)
        return chosen
    finally:
        history.close()

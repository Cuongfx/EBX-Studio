"""What the user chose to see, and the lines that follow from it."""

from collections.abc import Collection
from dataclasses import dataclass
from enum import Enum

from ebx_studio.analysis.pieces import Axis, Piece, Show, pieces
from ebx_studio.ui.curves.data import LoadedRun
from ebx_studio.ui.describe import step_name
from ebx_studio.ui.history.run_colors import RunColors
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.theme import Palette

type CycleKey = tuple[int, ...]


class Compare(Enum):
    NOTHING = "nothing"
    CYCLES = "cycles"
    RUNS = "runs"


@dataclass
class Selection:
    run_id: int | None = None  # the one shown unless runs are compared
    compare: Compare = Compare.NOTHING
    axis: Axis = Axis.TIME
    show: Show = Show.BOTH
    cycles: tuple[CycleKey, ...] = ()  # compared with each other
    runs: tuple[int, ...] = ()
    cycle: CycleKey | None = None  # of every compared run; None is all of them

    @property
    def needed_runs(self) -> tuple[int, ...]:
        if self.compare is Compare.RUNS:
            return self.runs
        return () if self.run_id is None else (self.run_id,)

    @property
    def is_plain(self) -> bool:
        """One run from its start to its end over time."""
        return self.compare is Compare.NOTHING and self.axis is Axis.TIME


@dataclass(frozen=True)
class DrawnLine:
    piece: Piece
    name: str
    color: str | None  # None: each quantity has its own
    group: str = ""  # the cycle or the run it belongs to, if several are compared


def spread_out(cycles: list[CycleKey], most: int) -> tuple[CycleKey, ...]:
    """All of them, or the first, the last and some evenly in between."""
    if len(cycles) <= most:
        return tuple(cycles)
    return tuple(cycles[round(n * (len(cycles) - 1) / (most - 1))] for n in range(most))


def cycle_name(cycle: CycleKey, t: Texts) -> str:
    return t("cycle", text=" > ".join(map(str, cycle)))


def run_name(run: LoadedRun, t: Texts) -> str:
    return f"{t('channel', n=run.summary.channel + 1)}  {run.summary.file_name}"


def _short_names(runs: list[LoadedRun], t: Texts) -> dict[int, str]:
    """The channel is enough while each run is from another one."""
    places = {(run.summary.tester, run.summary.channel) for run in runs}
    one_tester = len({tester for tester, _ in places}) == 1
    short = one_tester and len(places) == len(runs)
    return {
        run.summary.id: t("channel", n=run.summary.channel + 1) if short else run_name(run, t)
        for run in runs
    }


def lines(
    chosen: Selection,
    runs: dict[int, LoadedRun],
    colors: RunColors,
    palette: Palette,
    t: Texts,
) -> list[DrawnLine]:
    found: list[DrawnLine] = []
    if chosen.compare is Compare.RUNS:
        only = None if chosen.cycle is None else (chosen.cycle,)
        compared = [runs[run_id] for run_id in chosen.runs if run_id in runs]
        names = _short_names(compared, t)
        for run in compared:
            key = run.summary.id
            found += _lines(run, key, names[key], chosen, only, colors.of(key), t)
        return found
    run = runs.get(chosen.run_id)
    if run is None:
        return []
    if chosen.compare is Compare.CYCLES:
        for cycle in chosen.cycles:
            name = cycle_name(cycle, t)
            found += _lines(run, cycle, name, chosen, (cycle,), colors.of(cycle), t)
        return found
    if chosen.axis is Axis.TIME:
        return _lines(run, chosen.run_id, run_name(run, t), chosen, None, None, t)
    return [
        DrawnLine(
            piece,
            _step_text(piece, t, with_cycle=True),
            palette.charge if piece.part.direction > 0 else palette.discharge,
        )
        for piece in pieces(run.curve, chosen.run_id, chosen.axis, chosen.show)
    ]


def _lines(
    run: LoadedRun,
    key: object,
    name: str,
    chosen: Selection,
    only: Collection[CycleKey] | None,
    color: str | None,
    t: Texts,
) -> list[DrawnLine]:
    group = name if color else ""
    return [
        DrawnLine(piece, f"{name} · {_step_text(piece, t)}" if piece.part else name, color, group)
        for piece in pieces(run.curve, key, chosen.axis, chosen.show, only)
    ]


def _step_text(piece: Piece, t: Texts, with_cycle: bool = False) -> str:
    program, part = piece.curve.program, piece.part
    text = f"{program.number(part.step)}. {step_name(program.listed[part.step], t)}"
    return f"{cycle_name(part.cycle, t)} · {text}" if with_cycle and part.cycle else text

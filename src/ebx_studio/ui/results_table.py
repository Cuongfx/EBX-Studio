"""Finished steps with their capacity and energy."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableWidget, QTableWidgetItem

from ebx_studio.core.blocks import PulseStep
from ebx_studio.core.cycles import cycles
from ebx_studio.core.program import LoopStep, Position, Program
from ebx_studio.core.run_types import EndReason, StepResult
from ebx_studio.ui.describe import clock, in_pulse_cv
from ebx_studio.ui.i18n.texts import Texts

_NUMBER = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter


@dataclass(frozen=True)
class ResultRow:
    step_index: int
    reason: EndReason
    elapsed_s: float
    capacity_ah: float
    energy_wh: float
    end_voltage_v: float
    completed_passes: dict[int, int] = field(default_factory=dict)

    @classmethod
    def of(cls, result: StepResult) -> "ResultRow":
        done = result.progress
        return cls(
            result.step_index,
            result.reason,
            done.elapsed_s,
            done.capacity_ah,
            done.energy_wh,
            done.voltage_v,
            result.completed_passes,
        )


class ResultsTable(QTableWidget):
    def __init__(self, t: Texts) -> None:
        super().__init__(0, 7)
        self._t = t
        self._lines = Lines(None)
        self._first: object = None  # of the results shown, to notice another run
        headers = [
            t("col.step"),
            t("col.cycle"),
            t("time"),
            "Ah",
            "Wh",
            t("col.end_v"),
            t("col.reason"),
        ]
        self.setHorizontalHeaderLabels(headers)
        self.verticalHeader().hide()
        self.setShowGrid(False)
        self.setAlternatingRowColors(True)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.horizontalHeader().setStretchLastSection(True)

    def reset(self) -> None:
        self.setRowCount(0)
        self._lines, self._first = Lines(None), None

    def show_rows[T](
        self,
        results: Sequence[T],
        program: Program | None,
        as_row: Callable[[T], ResultRow] = lambda row: row,
    ) -> None:
        """Only the last row can change; before it nothing does. So only new results are
        looked at: a day of pulses has tens of thousands."""
        lines, first_result = self._lines, results[0] if results else None
        if (
            program != lines.program
            or len(results) < lines.seen
            or (lines.seen and first_result is not self._first and first_result != self._first)
        ):
            self.reset()
            lines = self._lines = Lines(program)
        self._first = first_result
        if len(results) == lines.seen and lines.seen:
            return
        loops = program is not None and any(isinstance(s, LoopStep) for s in program.listed)
        self.setColumnHidden(1, not loops)
        for result in results[lines.seen :]:
            lines.add(as_row(result))
        rows = lines.rows
        first = max(0, self.rowCount() - 1)
        self.setRowCount(len(rows))
        for number in range(first, len(rows)):
            name, item = rows[number]
            texts = (
                name,
                _cycle(item, program),
                clock(item.elapsed_s),
                f"{item.capacity_ah:.3f}",
                f"{item.energy_wh:.3f}",
                f"{item.end_voltage_v:.3f}",
                self._t(f"reason.{item.reason.value}"),
            )
            for column, text in enumerate(texts):
                cell = QTableWidgetItem(text)
                if column in (2, 3, 4, 5):
                    cell.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                self.setItem(number, column, cell)
        if len(rows) > first + 1:
            self.scrollToBottom()


def _cycle(item: ResultRow, program: Program | None) -> str:
    """The number of the cycle; 2 > 3 is the third one within the second."""
    if program is None:
        return ""
    found = cycles(program, item.step_index, item.completed_passes)
    return " > ".join(str(cycle.number) for cycle in found)


class Lines:
    """A Pulse is one row for each time through its profile and one for its CV; the steps inside an
    OCV or HPPC step are numbered 3.1, 3.2 and so on."""

    def __init__(self, program: Program | None) -> None:
        self.program = program
        self.rows: list[tuple[str, ResultRow]] = []
        self.seen = 0  # results, of which a row may hold several
        self._before: Position | None = None

    def add(self, item: ResultRow) -> None:
        self.seen += 1
        program, rows = self.program, self.rows
        if program is None:
            rows.append((str(item.step_index + 1), item))
            return
        at, before = program.position(item.step_index), self._before
        self._before = at
        if in_pulse_cv(program, item.step_index):
            rows.append((f"{program.number(at.step)} CV", item))
            return
        pulse = isinstance(program.listed[at.step], PulseStep)
        if pulse and before and before.step == at.step and before.part < at.part:
            rows[-1] = (rows[-1][0], _sum(rows[-1][1], item))
        else:
            name = str(program.number(at.step))
            rows.append((name if pulse or at.parts == 1 else f"{name}.{at.part}", item))


def _sum(first: ResultRow, last: ResultRow) -> ResultRow:
    return replace(
        last,
        elapsed_s=first.elapsed_s + last.elapsed_s,
        capacity_ah=first.capacity_ah + last.capacity_ah,
        energy_wh=first.energy_wh + last.energy_wh,
    )

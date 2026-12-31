"""Finished steps with their capacity and energy."""

from dataclasses import dataclass, field, replace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableWidget, QTableWidgetItem

from ebx_studio.core.blocks import PulseStep
from ebx_studio.core.cycles import cycles
from ebx_studio.core.program import LoopStep, Position, Program
from ebx_studio.core.run_types import EndReason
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


class ResultsTable(QTableWidget):
    def __init__(self, t: Texts) -> None:
        super().__init__(0, 7)
        self._t = t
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

    def show_rows(self, results: list[ResultRow], program: Program | None) -> None:
        """Only the last row can change; before it nothing does."""
        rows = _lines(results, program)
        loops = program is not None and any(isinstance(s, LoopStep) for s in program.listed)
        self.setColumnHidden(1, not loops)
        if len(rows) < self.rowCount() or not rows:
            self.setRowCount(0)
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


def _lines(results: list[ResultRow], program: Program | None) -> list[tuple[str, ResultRow]]:
    """A Pulse is one row for each time through its profile and one for its CV; the steps inside an
    OCV or HPPC step are numbered 3.1, 3.2 and so on."""
    lines: list[tuple[str, ResultRow]] = []
    before: Position | None = None
    for item in results:
        if program is None:
            lines.append((str(item.step_index + 1), item))
            continue
        at = program.position(item.step_index)
        if in_pulse_cv(program, item.step_index):
            lines.append((f"{program.number(at.step)} CV", item))
            before = at
            continue
        pulse = isinstance(program.listed[at.step], PulseStep)
        if pulse and before and before.step == at.step and before.part < at.part:
            lines[-1] = (lines[-1][0], _sum(lines[-1][1], item))
        else:
            name = str(program.number(at.step))
            lines.append((name if pulse or at.parts == 1 else f"{name}.{at.part}", item))
        before = at
    return lines


def _sum(first: ResultRow, last: ResultRow) -> ResultRow:
    return replace(
        last,
        elapsed_s=first.elapsed_s + last.elapsed_s,
        capacity_ah=first.capacity_ah + last.capacity_ah,
        energy_wh=first.energy_wh + last.energy_wh,
    )

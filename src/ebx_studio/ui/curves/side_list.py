"""The list beside the charts: the cycles with their steps, or the runs to compare."""

from collections.abc import Callable, Hashable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import QHeaderView, QTreeWidget, QTreeWidgetItem

from ebx_studio.analysis.run_curve import RunCurve, StepPart
from ebx_studio.storage.history import RunSummary
from ebx_studio.ui.curves.selection import CycleKey, cycle_name
from ebx_studio.ui.describe import clock, step_name
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.step_colors import swatch
from ebx_studio.ui.theme import Palette

_KEY = Qt.ItemDataRole.UserRole
_TIMES = Qt.ItemDataRole.UserRole + 1


class SideList(QTreeWidget):
    jump = Signal(float, float)  # to these seconds of the run
    checked = Signal(tuple)  # the keys of all ticked rows

    def __init__(self, palette: Palette, t: Texts) -> None:
        super().__init__()
        self._palette, self._t = palette, t
        self._shown: object = None
        self.setColumnCount(3)
        self.setHeaderLabels([t("name"), t("time"), "Ah"])
        self.header().setStretchLastSection(False)
        self.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in (1, 2):
            self.header().setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        self.setIndentation(14)
        self.itemClicked.connect(self._clicked)
        self.itemChanged.connect(self._changed)

    def show_steps(
        self,
        run_id: int,
        curve: RunCurve,
        ticked: tuple[CycleKey, ...] | None,
        color: Callable[[CycleKey], str],
    ) -> None:
        """With ``ticked`` the cycles can be chosen. The list stays as it is, open branches
        included, while only the last step grows."""
        parts = curve.parts
        now = (run_id, len(parts), ticked)
        self.blockSignals(True)
        if now == self._shown and parts:
            self._fill(self._last, curve, [parts[-1]])
            if parent := self._last.parent():
                cycle = [part for part in parts if part.cycle == parts[-1].cycle]
                self._fill(parent, curve, cycle)
        else:
            opened = self._opened() if self._shown and self._shown[0] == run_id else None
            self._shown = now
            self._rebuild(curve, ticked, color, opened)
        self.blockSignals(False)

    def show_runs(
        self, runs: list[RunSummary], ticked: tuple[int, ...], color: Callable[[int], str]
    ) -> None:
        now = ("runs", tuple(run.id for run in runs), ticked)
        if now == self._shown:
            return
        self._shown = now
        self.blockSignals(True)
        self.clear()
        for run in runs:
            name = f"{self._t('channel', n=run.channel + 1)}  {run.file_name}"
            item = QTreeWidgetItem(self, [name])
            item.setToolTip(0, name)
            item.setFirstColumnSpanned(True)
            self._tick(item, run.id, ticked, color)
        self.blockSignals(False)

    def _rebuild(
        self,
        curve: RunCurve,
        ticked: tuple[CycleKey, ...] | None,
        color: Callable[[CycleKey], str],
        opened: set[Hashable] | None,
    ) -> None:
        self.clear()
        branches: dict[CycleKey, QTreeWidgetItem] = {}
        of_cycle: dict[CycleKey, list[StepPart]] = {}
        for part in curve.parts:
            if part.cycle:
                of_cycle.setdefault(part.cycle, []).append(part)
            if part.cycle and part.cycle not in branches:
                branch = QTreeWidgetItem(self, [cycle_name(part.cycle, self._t)])
                branch.setData(0, _KEY, part.cycle)
                branches[part.cycle] = branch
                if ticked is not None:
                    self._tick(branch, part.cycle, ticked, color)
            step = curve.program.listed[part.step]
            text = f"{curve.program.number(part.step)}. {step_name(step, self._t)}"
            self._last = QTreeWidgetItem(branches.get(part.cycle, self), [text])
            self._last.setIcon(0, swatch(step, self._palette))
            self._fill(self._last, curve, [part])
        for cycle, branch in branches.items():
            self._fill(branch, curve, of_cycle[cycle])
            # A long ageing test would be a very long list.
            branch.setExpanded(len(branches) <= 5 if opened is None else cycle in opened)

    def _opened(self) -> set[Hashable]:
        rows = (self.topLevelItem(n) for n in range(self.topLevelItemCount()))
        return {row.data(0, _KEY) for row in rows if row.isExpanded()}

    def _fill(self, item: QTreeWidgetItem, curve: RunCurve, parts: list[StepPart]) -> None:
        """How long it took, and for a step the Ah it moved."""
        seconds = curve.samples.seconds
        start, end = float(seconds[parts[0].first]), float(seconds[parts[-1].last])
        item.setText(1, clock(end - start))
        moved = [float(curve.moved_ah(part)[-1]) for part in parts if part.direction]
        if len(parts) == 1:
            item.setText(2, f"{moved[0]:.3f}" if moved else "")
        item.setData(0, _TIMES, (start, end))
        for column in (1, 2):
            item.setTextAlignment(column, Qt.AlignmentFlag.AlignRight)

    def _tick(self, item: QTreeWidgetItem, key: Hashable, ticked: tuple, color: Callable) -> None:
        item.setData(0, _KEY, key)
        on = key in ticked
        item.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        pixmap = QPixmap(12, 12)
        pixmap.fill(QColor(color(key)) if on else Qt.GlobalColor.transparent)
        item.setIcon(0, QIcon(pixmap))

    def _clicked(self, item: QTreeWidgetItem) -> None:
        if times := item.data(0, _TIMES):
            self.jump.emit(*times)

    def _changed(self, _: QTreeWidgetItem) -> None:
        rows = (self.topLevelItem(n) for n in range(self.topLevelItemCount()))
        ticked = [row for row in rows if row.checkState(0) is Qt.CheckState.Checked]
        self._shown = None  # drawn again, with the colours that follow
        self.checked.emit(tuple(row.data(0, _KEY) for row in ticked))

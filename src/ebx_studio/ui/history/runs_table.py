"""The list of saved runs: sorted by a click on a column, filtered by words and result."""

from datetime import datetime

from PySide6.QtCore import QItemSelectionModel, Qt, Signal
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableWidget, QTableWidgetItem

from ebx_studio.storage.history import RunSummary
from ebx_studio.storage.run_repository import RunState
from ebx_studio.storage.run_totals import Totals
from ebx_studio.ui.i18n.texts import Texts

_COLUMNS = ("history.started", "name", "history.charged", "history.discharged", "history.state")
_SORT = Qt.ItemDataRole.UserRole
_RUN = Qt.ItemDataRole.UserRole + 1


class _Cell(QTableWidgetItem):
    def __lt__(self, other: QTableWidgetItem) -> bool:
        return self.data(_SORT) < other.data(_SORT)


class RunsTable(QTableWidget):
    selection_changed = Signal()

    def __init__(self, t: Texts) -> None:
        super().__init__(0, len(_COLUMNS))
        self._t = t
        self._runs: dict[int, RunSummary] = {}
        self._words: list[str] = []
        self._state: RunState | None = None
        self.setHorizontalHeaderLabels([t(name) for name in _COLUMNS])
        for column in (2, 3):
            self.horizontalHeaderItem(column).setToolTip(t("history.ah.tip"))
        self.verticalHeader().hide()
        self.setShowGrid(False)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        header = self.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.sortByColumn(0, Qt.SortOrder.DescendingOrder)
        self.setSortingEnabled(True)
        self.itemSelectionChanged.connect(self.selection_changed)

    def show_runs(self, runs: list[RunSummary], totals: dict[int, Totals]) -> None:
        """Keeps what is selected, also when the order changes."""
        selected, current = set(self.selected_ids()), self._run_at(self.currentRow())
        place = self.verticalScrollBar().value()
        self._runs = {run.id: run for run in runs}
        self.blockSignals(True)
        self.setSortingEnabled(False)
        self.setRowCount(len(runs))
        for number, run in enumerate(runs):
            self._fill(number, run, totals.get(run.id, Totals()))
        self.setSortingEnabled(True)
        self.clearSelection()
        flags = QItemSelectionModel.SelectionFlag
        for number in range(self.rowCount()):
            run_id = self._run_at(number)
            index = self.model().index(number, 0)
            if run_id == current:
                self.selectionModel().setCurrentIndex(index, flags.NoUpdate)
            if run_id in selected:
                self.selectionModel().select(index, flags.Select | flags.Rows)
        self.blockSignals(False)
        self._hide_others()
        self.verticalScrollBar().setValue(place)
        self.selection_changed.emit()

    def filter(self, text: str, state: RunState | None) -> None:
        self._words, self._state = _plain(text).split(), state
        self._hide_others()
        self.selection_changed.emit()

    def selected_ids(self) -> list[int]:
        """Only the rows that can be seen, from the top."""
        rows = sorted(index.row() for index in self.selectionModel().selectedRows())
        return [self._run_at(row) for row in rows if not self.isRowHidden(row)]

    @property
    def shown_count(self) -> int:
        return sum(not self.isRowHidden(number) for number in range(self.rowCount()))

    def _fill(self, number: int, run: RunSummary, total: Totals) -> None:
        started = run.started_at.astimezone()
        state = self._t(f"run_state.{run.state.value}")
        cells = (
            (_day_and_time(started), run.id),
            (run.file_name, run.file_name.casefold()),
            (f"{total.charged_ah:.3f}", total.charged_ah),
            (f"{total.discharged_ah:.3f}", total.discharged_ah),
            (state, state),
        )
        for column, (text, order) in enumerate(cells):
            item = _Cell(text)
            item.setData(_SORT, order)
            item.setData(_RUN, run.id)
            item.setToolTip(f"{started:%d/%m/%Y %H:%M:%S}" if column == 0 else text)
            if column in (2, 3):
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.setItem(number, column, item)

    def _hide_others(self) -> None:
        for number in range(self.rowCount()):
            run = self._runs[self._run_at(number)]
            text = _plain(f"{run.file_name} {run.name} {run.tester}")
            fits = self._state in (None, run.state) and all(word in text for word in self._words)
            self.setRowHidden(number, not fits)

    def _run_at(self, number: int) -> int | None:
        item = self.item(number, 0)
        return item.data(_RUN) if item else None


def _day_and_time(at: datetime) -> str:
    """The year only where it matters, to leave room for the name."""
    this_year = at.year == datetime.now().astimezone().year
    return at.strftime("%d/%m %H:%M" if this_year else "%d/%m/%Y %H:%M")


def _plain(text: str) -> str:
    """Names hold _ where the user may have typed a space."""
    return text.replace("_", " ").casefold()

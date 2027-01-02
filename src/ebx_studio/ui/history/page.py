"""Find a saved run, look at it and export it."""

from collections.abc import Callable

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QLineEdit, QMenu, QSplitter, QVBoxLayout, QWidget

from ebx_studio.storage.history import History, RunSummary
from ebx_studio.storage.run_repository import RunState
from ebx_studio.storage.run_totals import Totals, totals
from ebx_studio.ui.context import Context
from ebx_studio.ui.export import export_with_dialog
from ebx_studio.ui.history.detail import RunDetail
from ebx_studio.ui.history.runs_table import RunsTable
from ebx_studio.ui.widgets import Choice, ask, button, label, panel, row, tell

REFRESH_MS = 5_000
MOST_NAMES = 8  # in a question
# An interrupted run may still be resumed.
_ENDED = (RunState.FINISHED, RunState.STOPPED_BY_USER, RunState.ERROR)


class HistoryPage(QWidget):
    deleted = Signal()
    expand_requested = Signal(list)

    def __init__(self, context: Context) -> None:
        super().__init__()
        self.setObjectName("page")
        self._context = context
        self._runs: dict[int, RunSummary] = {}
        self._totals: dict[int, Totals] = {}
        self._loading = False
        self._was_running = False
        self._only: tuple[str, int] | None = None  # one channel, or None for all
        t = context.texts
        self._all = button("", lambda: self.show_channel(None))
        self._table = RunsTable(t)
        self._table.selection_changed.connect(self._selection_changed)
        self._search = QLineEdit()
        self._search.setPlaceholderText(t("history.search"))
        self._search.setClearButtonEnabled(True)
        self._search.setMinimumWidth(220)
        self._state = Choice()
        self._state.addItem(t("history.any_state"), None)
        for state in RunState:
            self._state.addItem(t(f"run_state.{state.value}"), state)
        self._search.textChanged.connect(self._filter)
        self._state.currentIndexChanged.connect(self._filter)
        self._count = label("", "muted")
        self._export = button(t("history.export"), self._export_runs, tip=t("history.export.tip"))
        self._export.setEnabled(False)
        self._delete = button(t("delete"), self._delete_runs, "danger", tip=t("history.delete.tip"))
        self._delete.setEnabled(False)
        delete = QShortcut(QKeySequence(QKeySequence.StandardKey.Delete), self._table)
        delete.setContext(Qt.ShortcutContext.WidgetShortcut)
        delete.activated.connect(self._delete_runs)
        self._table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._table.customContextMenuRequested.connect(self._open_menu)
        self._detail = RunDetail(context)
        self._detail.expand_requested.connect(self.expand_requested)
        detail = QVBoxLayout()
        detail.addWidget(self._detail)
        body = QSplitter()
        body.setHandleWidth(12)
        body.setChildrenCollapsible(False)
        body.addWidget(self._table)
        body.addWidget(panel(detail))
        body.setSizes([620, 460])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(12)
        layout.addLayout(
            row(
                label(t("nav.history"), "title"),
                self._all,
                None,
                button(t("history.refresh"), self.reload),
            )
        )
        layout.addLayout(
            row(self._search, self._state, self._count, None, self._export, self._delete)
        )
        layout.addWidget(body, 1)
        self._timer = QTimer(self, interval=REFRESH_MS)
        self._timer.timeout.connect(self._refresh_running)
        self._timer.start()

    def show_channel(self, only: tuple[str, int] | None) -> None:
        self._only = only
        self._all.setVisible(only is not None)
        if only is not None:
            place = self._context.texts("channel", n=only[1] + 1)
            self._all.setText(f"{only[0]}, {place}  ✕")
        self.reload()

    def reload(self) -> None:
        only, known = self._only, self._totals
        self._loading = True

        def read() -> tuple[list[RunSummary], dict[int, Totals]]:
            runs = self._read(lambda history: history.runs(only=only))
            missing = [run.id for run in runs if run.id not in known]
            return runs, known | totals(self._context.database, missing)

        def show(found: tuple[list[RunSummary], dict[int, Totals]]) -> None:
            self._loading = False
            if only == self._only:  # another choice was made meanwhile
                self._show_runs(*found)

        def failed(error: Exception) -> None:
            self._loading = False
            self._count.setText(str(error))

        self._context.background.run(read, show, failed)

    def _refresh_running(self) -> None:
        """While something runs, and once more after it ended."""
        running = self._context.store.active_runs() > 0
        if self.isVisible() and not self._loading and (running or self._was_running):
            self._was_running = running
            self.reload()

    def _read[T](self, query: Callable[[History], T]) -> T:
        history = History(self._context.database)
        try:
            return query(history)
        finally:
            history.close()

    def _show_runs(self, runs: list[RunSummary], found: dict[int, Totals]) -> None:
        self._runs = {run.id: run for run in runs}
        # Those of a run that goes on are read again next time.
        ended = {run.id for run in runs if run.state in _ENDED}
        self._totals = {run_id: total for run_id, total in found.items() if run_id in ended}
        self._table.show_runs(runs, found)
        self._show_count()
        if not runs:
            self._detail.clear(self._context.texts("history.empty"))
        elif not set(self._detail.run_ids) <= self._runs.keys():
            self._detail.clear()

    def _filter(self) -> None:
        self._table.filter(self._search.text(), self._state.currentData())
        self._show_count()

    def _show_count(self) -> None:
        t, shown = self._context.texts, self._table.shown_count
        self._count.setText(t("history.count", shown=shown, all=len(self._runs)))

    def _selection_changed(self) -> None:
        t, chosen = self._context.texts, [self._runs[n] for n in self._table.selected_ids()]
        many = f" ({len(chosen)})" if len(chosen) > 1 else ""
        self._export.setEnabled(bool(chosen))
        self._export.setText(t("history.export") + many)
        self._delete.setEnabled(any(run.state is not RunState.RUNNING for run in chosen))
        if chosen:
            self._detail.show_runs(chosen)

    def _open_menu(self, at: QPoint) -> None:
        if not self._table.selected_ids():
            return
        menu = QMenu(self)
        menu.addAction(self._export.text(), self._export_runs)
        delete = menu.addAction(self._context.texts("delete"), self._delete_runs)
        delete.setEnabled(self._delete.isEnabled())
        menu.exec(self._table.viewport().mapToGlobal(at))
        menu.deleteLater()

    def _delete_runs(self) -> None:
        t, chosen = self._context.texts, [self._runs[n] for n in self._table.selected_ids()]
        ended = [run for run in chosen if run.state is not RunState.RUNNING]
        if not ended:
            return
        names = [run.file_name for run in ended[:MOST_NAMES]]
        names += ["…"] if len(ended) > MOST_NAMES else []
        question = t("history.delete.ask", n=len(ended), names="\n".join(names))
        if resumable := sum(run.state is RunState.INTERRUPTED for run in ended):
            question += "\n" + t("history.delete.resumable", n=resumable)
        if running := len(chosen) - len(ended):
            question += "\n" + t("history.delete.running", n=running)
        if not ask(self, t, question, t("delete"), careful=True):
            return
        run_ids = [run.id for run in ended]
        self._delete.setEnabled(False)
        self._count.setText(t("history.deleting"))

        def done(_: object) -> None:
            self.reload()
            self.deleted.emit()

        def failed(error: Exception) -> None:
            self.reload()
            tell(self, t, f"{t('error')}: {error}", warning=True)

        self._context.background.run(
            lambda: self._context.session.delete_runs(run_ids), done, failed
        )

    def _export_runs(self) -> None:
        export_with_dialog(self._context, self, self._table.selected_ids())

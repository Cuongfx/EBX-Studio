"""Offer to continue runs that were cut short."""

from PySide6.QtWidgets import QDialog, QPushButton, QScrollArea, QVBoxLayout, QWidget

from ebx_studio.storage.run_repository import SavedRun
from ebx_studio.ui.context import Context
from ebx_studio.ui.describe import progress
from ebx_studio.ui.estimates import register_run
from ebx_studio.ui.live_store import Past, RunInfo
from ebx_studio.ui.past import read_past
from ebx_studio.ui.widgets import button, label, panel, row, tell

MOST_HEIGHT = 460


class RecoveryDialog(QDialog):
    def __init__(self, context: Context, runs: list[SavedRun], parent: QWidget) -> None:
        super().__init__(parent)
        self._context = context
        self._remaining = len(runs)
        t = context.texts
        self.setWindowTitle(t("interrupted.title"))
        self.setMinimumWidth(620)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        layout.addWidget(label(t("interrupted.title"), "title"))
        layout.addWidget(label(t("interrupted.help"), "muted", wrap=True))
        self._restores: list[QPushButton] = []
        entries = QWidget()
        inside = QVBoxLayout(entries)
        inside.setContentsMargins(0, 0, 8, 0)
        inside.setSpacing(12)
        for run in runs:
            inside.addWidget(self._entry(run))
        inside.addStretch()
        area = QScrollArea()  # there may be one run for each channel of every tester
        area.setWidgetResizable(True)
        area.setWidget(entries)
        area.setMinimumHeight(min(entries.sizeHint().height() + 4, MOST_HEIGHT))
        layout.addWidget(area, 1)
        every = button(t("interrupted.restore_all"), self._restore_all, "primary")
        every.setVisible(len(runs) > 1)
        layout.addLayout(row(None, every, button(t("close"), self.accept)))

    def _entry(self, run: SavedRun) -> QWidget:
        t = self._context.texts
        body = QVBoxLayout()
        place = f"{run.tester}, {t('channel', n=run.channel + 1)}"
        body.addWidget(label(run.file_name, "section"))
        body.addWidget(label(f"{t('run.program')}: {run.name}  ·  {place}", "muted"))
        if run.checkpoint is not None:
            step = progress(run.program, run.checkpoint.step_index, t)
            at = run.checkpoint_at.astimezone().strftime("%d/%m/%Y %H:%M:%S")
            body.addWidget(label(f"{step}  ·  {run.checkpoint.voltage_v:.3f} V  ·  {at}", "muted"))
        known = any(s.name == run.tester for s in self._context.settings.current.testers)
        if not known:
            body.addWidget(label(t("interrupted.no_tester"), "problem", wrap=True))
        entry = panel(body)
        restore = button(t("interrupted.restore"), lambda: self._restore(run, entry), "primary")
        restore.setEnabled(known and run.checkpoint is not None)
        self._restores.append(restore)
        discard = button(t("interrupted.discard"), lambda: self._discard(run, entry))
        body.addLayout(row(restore, discard, None))
        return entry

    def _restore_all(self) -> None:
        for restore in self._restores:
            restore.click()  # does nothing where it is disabled

    def _restore(self, run: SavedRun, entry: QWidget) -> None:
        entry.setEnabled(False)  # one click is enough
        context = self._context

        def restored(_: object) -> None:
            context.restored[run.tester, run.channel] = run
            self._remove(entry)

        def failed(error: Exception) -> None:
            entry.setEnabled(True)
            tell(self, context.texts, f"{context.texts('error')}: {error}", warning=True)

        def load(past: Past | None = None) -> None:
            if past is not None:
                context.store.set_past(run.id, past)
            # Before its first reading comes, which may be sooner than ``restored``.
            info = RunInfo(run.name, run.program, run.limits, run.started_at, run.file_name)
            register_run(context, run.id, info)
            context.background.run(
                lambda: context.session.load_interrupted(run.id), restored, failed
            )

        # Without its past the run can go on all the same.
        context.background.run(
            lambda: read_past(context.database, run.id), load, lambda error: load()
        )

    def _discard(self, run: SavedRun, entry: QWidget) -> None:
        context = self._context
        context.background.run(
            lambda: context.session.discard(run.id), lambda _: self._remove(entry)
        )

    def _remove(self, entry: QWidget) -> None:
        entry.hide()
        self._remaining -= 1
        if self._remaining == 0:
            self.accept()

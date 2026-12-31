"""Ask where to put the CSV files of runs and write them."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QProgressDialog, QWidget

from ebx_studio.storage.export_csv import export_run
from ebx_studio.storage.history import History
from ebx_studio.ui.context import Context
from ebx_studio.ui.widgets import ask, tell

BUSY_AFTER_MS = 500
_START = Path.home() / "Documents"


def export_with_dialog(context: Context, parent: QWidget, run_ids: list[int]) -> None:
    """One run: choose the file. Several: choose a folder, each keeps its name."""
    history = History(context.database)
    names = {run_id: history.file_name(run_id) for run_id in run_ids}
    history.close()
    if not all(names.values()):
        tell(parent, context.texts, context.texts("history.deleted"), warning=True)
        return
    names = {run_id: f"{name}.csv" for run_id, name in names.items()}
    choose = _one_file if len(names) == 1 else _folder
    targets = choose(context, parent, names)
    if not targets:
        return
    t = context.texts

    def write() -> int:
        return sum(export_run(context.database, run_id, path) for run_id, path in targets.items())

    def done(count: int) -> None:
        place = next(iter(targets.values()))
        if len(targets) == 1:
            tell(parent, t, t("history.exported", n=count, path=place))
        else:
            tell(parent, t, t("history.exported_many", n=len(targets), path=place.parent))

    busy = QProgressDialog(t("history.exporting"), "", 0, 0, parent)  # shown if it takes long
    busy.setCancelButton(None)
    busy.setWindowTitle("EBX Studio")
    busy.setWindowModality(Qt.WindowModality.WindowModal)
    busy.setMinimumDuration(BUSY_AFTER_MS)

    def finish(result: int | Exception) -> None:
        busy.reset()
        busy.deleteLater()
        if isinstance(result, PermissionError):
            tell(parent, t, t("history.file_in_use", path=result.filename), warning=True)
        elif isinstance(result, Exception):
            tell(parent, t, f"{t('error')}: {result}", warning=True)
        else:
            done(result)

    context.background.run(write, finish, finish)


def _one_file(context: Context, parent: QWidget, names: dict[int, str]) -> dict[int, Path]:
    # The dialog itself warns before replacing a file.
    ((run_id, name),) = names.items()
    title = context.texts("history.export")
    chosen, _ = QFileDialog.getSaveFileName(parent, title, str(_START / name), "CSV (*.csv)")
    return {run_id: Path(chosen)} if chosen else {}


def _folder(context: Context, parent: QWidget, names: dict[int, str]) -> dict[int, Path]:
    t = context.texts
    chosen = QFileDialog.getExistingDirectory(parent, t("history.export_folder"), str(_START))
    if not chosen:
        return {}
    targets = {run_id: Path(chosen) / name for run_id, name in names.items()}
    taken = [path.name for path in targets.values() if path.exists()]
    if taken:
        shown = "\n".join([*taken[:5], *(["…"] if len(taken) > 5 else [])])
        question = t("history.replace_files.ask", n=len(taken), names=shown)
        if not ask(parent, t, question, t("replace"), careful=True):
            return {}
    return targets

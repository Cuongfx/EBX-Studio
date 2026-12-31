"""Keep a copy of the unsaved program on disk while it is being written."""

import logging

from PySide6.QtCore import QObject, QTimer

from ebx_studio.storage.draft_file import DraftFile, SavedDraft
from ebx_studio.ui.context import Draft

WAIT_MS = 1_000  # after the last change

log = logging.getLogger(__name__)


class Autosave(QObject):
    def __init__(self, draft: Draft, file: DraftFile, parent: QObject) -> None:
        super().__init__(parent)
        self._draft = draft
        self._file = file
        self._timer = QTimer(self, singleShot=True, interval=WAIT_MS)
        self._timer.timeout.connect(self._write)

    def changed(self) -> None:
        self._timer.start()

    def _write(self) -> None:
        draft = self._draft
        try:
            if draft.unsaved:
                self._file.save(
                    SavedDraft(draft.name, draft.program, draft.cell_name, draft.opened_as)
                )
            else:
                self._file.clear()
        except OSError:  # only a safety net; writing goes on without it
            log.warning("cannot keep the draft", exc_info=True)

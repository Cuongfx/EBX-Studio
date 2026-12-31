"""The saved programs: open, rename, copy and delete."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QInputDialog,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ebx_studio.ui.channel_actions import ChannelActions
from ebx_studio.ui.context import Context
from ebx_studio.ui.program import shelf
from ebx_studio.ui.widgets import button, label, row, tell

_NAME = Qt.ItemDataRole.UserRole


class LibraryDialog(QDialog):
    """``chosen`` is the program to open or use, once accepted."""

    def __init__(
        self, context: Context, actions: ChannelActions, parent: QWidget, choose: str = "open"
    ) -> None:
        super().__init__(parent)
        self._context = context
        self._actions = actions
        self.chosen = ""
        t = context.texts
        self.setWindowTitle(t("library.title"))
        self.resize(620, 480)
        self._search = QLineEdit()
        self._search.setPlaceholderText(t("library.search"))
        self._search.setClearButtonEnabled(True)
        self._list = QListWidget()
        self._list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._empty = label(t("program.none_saved"), "muted", wrap=True)
        self._delete = button(t("delete"), self._remove, "danger", "Delete")
        self._rename = button(t("library.rename"), self._ask_rename, tip="F2")
        self._copy = button(t("library.copy"), self._duplicate)
        self._open = button(t(f"library.{choose}"), self._choose, "primary")
        self._open.setDefault(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        layout.addWidget(label(t("library.title"), "title"))
        layout.addWidget(self._search)
        layout.addWidget(self._empty)
        layout.addWidget(self._list, 1)
        close = button(t("close"), self.reject)
        layout.addLayout(row(self._delete, self._rename, self._copy, None, close, self._open))
        self._search.textChanged.connect(lambda _: self._fill())
        self._list.itemSelectionChanged.connect(self._show_buttons)
        self._list.itemDoubleClicked.connect(lambda _: self._choose())
        for keys, action in (
            (QKeySequence.StandardKey.Delete, self._remove),
            ("F2", self._ask_rename),
        ):
            shortcut = QShortcut(QKeySequence(keys), self._list, action)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)  # not while searching
        self._fill(context.draft.opened_as)
        self._list.setFocus()

    @property
    def selected(self) -> list[str]:
        return [item.data(_NAME) for item in self._list.selectedItems()]

    def _fill(self, select: str = "") -> None:
        t, library = self._context.texts, self._context.library
        words = self._search.text().casefold().split()
        self._list.clear()
        for name in library.names:
            if not all(word in name.casefold() for word in words):
                continue
            about = [t("library.steps", n=len(library.get(name).steps)), library.cell_of(name)]
            item = QListWidgetItem(f"{name}\n{'  ·  '.join(filter(None, about))}")
            item.setData(_NAME, name)
            self._list.addItem(item)
            if name == select:
                self._list.setCurrentItem(item)
        self._empty.setVisible(not library.names)
        self._show_buttons()

    def _show_buttons(self) -> None:
        count = len(self.selected)
        self._delete.setEnabled(count > 0)
        for one in (self._rename, self._copy, self._open):
            one.setEnabled(count == 1)

    def _choose(self) -> None:
        if len(self.selected) == 1:
            (self.chosen,) = self.selected
            self.accept()

    def _remove(self) -> None:
        names = self.selected
        if names and shelf.ask_delete(self, self._context, self._actions, names):
            self._fill()

    def _duplicate(self) -> None:
        library, (name,) = self._context.library, self.selected
        number = 2
        while f"{name} ({number})" in library.names:
            number += 1
        copy = f"{name} ({number})"
        library.save(copy, library.get(name), library.cell_of(name))
        self._search.clear()
        self._fill(copy)

    def _ask_rename(self) -> None:
        if len(self.selected) != 1:
            return
        t, (old,) = self._context.texts, self.selected
        new = self._ask_name(old)
        if not new or new == old:
            return
        if new in self._context.library.names:
            tell(self, t, t("library.name_taken", name=new), warning=True)
            return
        shelf.rename(self._context, self._actions, old, new)
        self._search.clear()
        self._fill(new)

    def _ask_name(self, old: str) -> str:
        t, box = self._context.texts, QInputDialog(self)
        box.setWindowTitle(t("library.rename"))
        box.setLabelText(t("library.new_name"))
        box.setTextValue(old)
        box.setOkButtonText(t("library.rename"))
        box.setCancelButtonText(t("cancel"))
        box.resize(420, box.sizeHint().height())
        return box.textValue().strip() if box.exec() else ""

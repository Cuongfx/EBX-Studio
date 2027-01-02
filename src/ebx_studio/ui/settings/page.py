"""Language, theme, testers and cell types."""

from dataclasses import replace

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QScrollArea, QVBoxLayout, QWidget

from ebx_studio.app.demo import DEMO_PREFIX, is_demo
from ebx_studio.app.events import LinkState
from ebx_studio.app.session import TesterConfig
from ebx_studio.core.cell_profile import CellProfile
from ebx_studio.device.profiles import EBC_X0510A
from ebx_studio.storage.settings import SavedTester
from ebx_studio.ui.cell_types import add_cell, limits_text, save_cells
from ebx_studio.ui.context import Context
from ebx_studio.ui.i18n.texts import LANGUAGES
from ebx_studio.ui.settings.cell_dialog import CellDialog
from ebx_studio.ui.settings.tester_dialog import TesterDialog
from ebx_studio.ui.widgets import Choice, ask, button, clear, label, panel, row, tell


class SettingsPage(QWidget):
    look_changed = Signal()
    testers_changed = Signal()
    cells_changed = Signal()

    def __init__(self, context: Context) -> None:
        super().__init__()
        self.setObjectName("page")
        self._context = context
        self._switching = False  # a tester is being taken off its port
        t, settings = context.texts, context.settings.current
        language = Choice()
        for code, name in LANGUAGES.items():
            language.addItem(name, code)
        language.setCurrentIndex(language.findData(settings.language))
        language.activated.connect(lambda _: self._set_look(language=language.currentData()))
        dark = QCheckBox(t("settings.dark"))
        dark.setChecked(settings.dark)
        dark.toggled.connect(lambda on: self._set_look(dark=on))
        sound = QCheckBox(t("settings.sound"))
        sound.setChecked(settings.sound)
        sound.toggled.connect(self._set_sound)
        look = QVBoxLayout()
        look.addWidget(label(t("settings.look"), "section"))
        look.addLayout(row(label(t("settings.language")), language, dark, sound, None))
        self._testers = QVBoxLayout()
        self._cells = QVBoxLayout()
        content, area = QWidget(), QScrollArea()  # the list of cells is long
        area.setWidgetResizable(True)
        area.setWidget(content)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(area)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(12)
        layout.addWidget(label(t("nav.settings"), "title"))
        for body in (look, self._testers, self._cells):
            body.setSpacing(10)
            layout.addWidget(panel(body))
        layout.addStretch()
        self._show_testers()
        self._show_cells()

    # Testers

    def add_tester(self) -> None:
        dialog = TesterDialog(self._context.texts, self._saved_testers(), None, self)
        if dialog.exec():
            self._connect(dialog.tester)

    def add_demo(self) -> None:
        demos = sum(is_demo(tester.port) for tester in self._saved_testers())
        name = f"{self._context.texts('demo_name')} {demos + 1}"
        self._connect(SavedTester(name, f"{DEMO_PREFIX}{demos + 1}"))

    @property
    def switching(self) -> bool:
        return self._switching

    def add_found(self, port: str) -> None:
        names = {tester.name for tester in self._saved_testers()}
        number = next(n for n in range(1, len(names) + 2) if f"EBC-X {n}" not in names)
        self._connect(SavedTester(f"EBC-X {number}", port))

    def move_tester(self, tester: SavedTester, port: str, careful: bool = False) -> None:
        """The same tester, now on another port. ``careful`` asks first if something runs."""
        t = self._context.texts
        question = t("settings.remove_tester.ask", name=tester.name)
        if not careful or not self._context.store.active_runs() or ask(self, t, question, t("ok")):
            self._disconnect(tester, SavedTester(tester.name, port))

    def _saved_testers(self) -> list[SavedTester]:
        return list(self._context.settings.current.testers)

    def _connect(self, tester: SavedTester) -> None:
        config = TesterConfig(tester.name, tester.port, EBC_X0510A)
        self._context.session.add_tester(config)
        self._save_testers([*self._saved_testers(), tester])

    def _remove(self, tester: SavedTester) -> None:
        t = self._context.texts
        if ask(
            self, t, t("settings.remove_tester.ask", name=tester.name), t("delete"), careful=True
        ):
            self._disconnect(tester)

    def _change_port(self, tester: SavedTester) -> None:
        others = [other for other in self._saved_testers() if other != tester]
        dialog = TesterDialog(self._context.texts, others, tester, self)
        t = self._context.texts
        question = t("settings.remove_tester.ask", name=tester.name)
        if (
            dialog.exec()
            and dialog.tester != tester
            and (not self._context.store.active_runs() or ask(self, t, question, t("ok")))
        ):
            self._disconnect(tester, dialog.tester)

    def _disconnect(self, tester: SavedTester, then: SavedTester | None = None) -> None:
        context = self._context
        self._switching = True
        link = context.store.link(tester.name)
        may_be_on = link is LinkState.CONNECTED or context.store.active_runs(tester.name) > 0

        def removed(confirmed_off: bool) -> None:
            self._switching = False
            context.store.forget_tester(tester.name)
            self._save_testers([other for other in self._saved_testers() if other != tester])
            # On its new port the app stops whatever is still on.
            if not confirmed_off and may_be_on and then is None:
                text = context.texts("quit.not_off", names=tester.name)
                tell(self, context.texts, text, warning=True)
            if then is not None:
                self._connect(then)

        def failed(error: Exception) -> None:
            self._switching = False
            tell(self, context.texts, f"{context.texts('error')}: {error}", warning=True)

        context.background.run(lambda: context.session.remove_tester(tester.name), removed, failed)

    def _save_testers(self, testers: list[SavedTester]) -> None:
        store = self._context.settings
        store.save(replace(store.current, testers=tuple(testers)))
        self._show_testers()
        self.testers_changed.emit()

    def _show_testers(self) -> None:
        t = self._context.texts
        clear(self._testers)
        self._testers.addWidget(label(t("settings.testers"), "section"))
        for tester in self._saved_testers():
            change = button(t("edit"), lambda tester=tester: self._change_port(tester))
            change.setEnabled(not is_demo(tester.port))
            remove = button(t("delete"), lambda tester=tester: self._remove(tester))
            name = label(tester.name)
            self._testers.addLayout(row(name, label(tester.port, "muted"), None, change, remove))
        self._testers.addLayout(
            row(
                button(t("add_tester"), self.add_tester),
                button(t("add_demo"), self.add_demo),
                None,
            )
        )

    # Cells

    def _show_cells(self) -> None:
        t = self._context.texts
        cells = self._context.settings.current.cells
        clear(self._cells)
        add = button(t("cell.add"), self._add_cell)
        self._cells.addLayout(row(label(t("settings.cells"), "section"), None, add))
        for cell in cells:
            detail = label(limits_text(cell.limits, t), "muted")
            remove = button(t("delete"), lambda cell=cell: self._delete_cell(cell))
            remove.setEnabled(len(cells) > 1)
            edit = button(t("edit"), lambda cell=cell: self._edit_cell(cell))
            self._cells.addLayout(row(label(cell.name), detail, None, edit, remove))

    def show_cells(self) -> None:
        """After one was added elsewhere."""
        self._show_cells()

    def _add_cell(self) -> None:
        if add_cell(self._context, self):
            self._show_cells()
            self.cells_changed.emit()

    def _edit_cell(self, cell: CellProfile) -> None:
        cells = self._context.settings.current.cells
        others = tuple(other for other in cells if other != cell)
        dialog = CellDialog(self._context.texts, cell, others, self)
        if dialog.exec():
            self._save_cells(tuple(dialog.cell if other == cell else other for other in cells))

    def _delete_cell(self, cell: CellProfile) -> None:
        t = self._context.texts
        if ask(self, t, t("cell.delete.ask", name=cell.name), t("delete"), careful=True):
            cells = self._context.settings.current.cells
            self._save_cells(tuple(other for other in cells if other != cell))

    def _save_cells(self, cells: tuple[CellProfile, ...]) -> None:
        save_cells(self._context, cells)
        self._show_cells()
        self.cells_changed.emit()

    def _set_sound(self, on: bool) -> None:
        store = self._context.settings
        store.save(replace(store.current, sound=on))

    def _set_look(self, **values: object) -> None:
        store = self._context.settings
        store.save(replace(store.current, **values))
        self.look_changed.emit()

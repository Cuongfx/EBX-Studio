"""Write, check and save programs."""

from dataclasses import replace

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ebx_studio.core import program_edit
from ebx_studio.core.cell_profile import CellProfile, find_cell
from ebx_studio.core.preview import preview
from ebx_studio.core.program import (
    Program,
    Step,
)
from ebx_studio.core.validation import validate
from ebx_studio.ui.channel_actions import ChannelActions
from ebx_studio.ui.charts import ProgramChart
from ebx_studio.ui.context import Context
from ebx_studio.ui.describe import duration, issue
from ebx_studio.ui.program import shelf
from ebx_studio.ui.program.autosave import Autosave
from ebx_studio.ui.program.library_dialog import LibraryDialog
from ebx_studio.ui.program.new_step import new_step
from ebx_studio.ui.program.step_form import StepForm
from ebx_studio.ui.program.step_list import StepList
from ebx_studio.ui.program.template_dialog import TemplateDialog
from ebx_studio.ui.program.undo import Snapshot
from ebx_studio.ui.step_colors import add_button_style
from ebx_studio.ui.widgets import (
    Choice,
    ask,
    ask_to_save,
    button,
    label,
    panel,
    row,
    take_typed_number,
    tell,
)

MAX_SHOWN_ISSUES = 4


class ProgramPage(QWidget):
    def __init__(self, context: Context, actions: ChannelActions) -> None:
        super().__init__()
        self.setObjectName("page")
        self._context = context
        self._actions = actions
        self._draft = context.draft
        self._autosave = Autosave(self._draft, context.draft_file, self)
        self._selected = 0 if self._draft.program.steps else -1
        t = context.texts
        self._name = QLineEdit(self._draft.name)
        self._name.setPlaceholderText(t("program.untitled"))
        self._name.setMinimumWidth(230)
        self._name.textEdited.connect(self._rename)
        self._cell = Choice()
        self._delete = button(t("delete"), self._delete_shown, tip=t("tip.program.delete"))
        self._saved = label()
        self._undo = button("↶", self._undo_change, tip=f"{t('undo')} (Ctrl+Z)")
        self._redo = button("↷", self._redo_change, tip=f"{t('redo')} (Ctrl+Y)")
        self._hide_chart = button("", self._toggle_chart, tip=t("program.chart.tip"))
        for keys, action in (
            (QKeySequence.StandardKey.Undo, self._undo_change),
            (QKeySequence.StandardKey.Redo, self._redo_change),
            (QKeySequence.StandardKey.Save, self._save),
            ("Ctrl+D", self._duplicate),
        ):
            QShortcut(QKeySequence(keys), self, action)  # while this page is on screen
        self._list = StepList(context.palette, t)
        self._form = StepForm(t)
        self._chart = ProgramChart(context.palette)
        self._note = label("", "muted")
        self._problems = label("", "problem", wrap=True)
        self._empty = label(t("program.empty"), "muted", wrap=True)

        steps = QVBoxLayout()
        steps.addLayout(
            row(
                self._add_button("charge"),
                self._add_button("discharge"),
                self._add_button("rest"),
                self._add_button("loop"),
                None,
            )
        )
        steps.addLayout(
            row(
                self._add_button("pulse"),
                self._add_button("ocv"),
                self._add_button("hppc"),
                None,
            )
        )
        steps.addWidget(self._empty)
        steps.addWidget(self._list, 1)
        steps.addLayout(
            row(
                button("↑", lambda: self._shift(-1), tip=t("step.up")),
                button("↓", lambda: self._shift(1), tip=t("step.down")),
                self._undo,
                self._redo,
                None,
                button(t("step.copy"), self._duplicate, tip="Ctrl+D"),
                button(t("delete"), self._remove, tip="Delete"),
            )
        )
        form = QVBoxLayout()
        form.addWidget(self._form)
        picture = QVBoxLayout()
        heading = label(t("program.preview"), "section")
        picture.addLayout(row(heading, self._note, None, self._hide_chart))
        picture.addWidget(self._chart)
        picture.addWidget(self._problems)
        self._picture = panel(picture)
        right = QSplitter(Qt.Orientation.Vertical)
        right.addWidget(panel(form))
        right.addWidget(self._picture)
        right.setStretchFactor(0, 1)
        right.setSizes([460, 240])
        self._split = right
        right.setChildrenCollapsible(False)

        body = QHBoxLayout()
        body.setSpacing(12)
        body.addWidget(panel(steps), 3)
        body.addWidget(right, 5)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(12)
        layout.addLayout(
            row(
                label(t("nav.program"), "title"),
                None,
                button(t("program.new"), self._new),
                button(t("program.template"), self._from_template, "primary"),
                button(t("w.open"), lambda: self._from_template("tf")),
                button(t("program.open"), self._open_library, tip=t("tip.program.open")),
            )
        )
        layout.addLayout(
            row(
                self._name,
                button(t("save"), self._save, tip=t("tip.program.save")),
                self._delete,
                self._saved,
                None,
                label(t("run.cell"), "muted"),
                self._cell,
            )
        )
        layout.addLayout(body, 1)
        self.reload_cells()
        self._cell.activated.connect(self._cell_picked)
        self._list.picked.connect(self._pick)
        self._list.moved.connect(self._move)
        self._list.customContextMenuRequested.connect(self._step_menu)
        delete = QShortcut(QKeySequence.StandardKey.Delete, self._list, self._remove)
        delete.setContext(Qt.ShortcutContext.WidgetShortcut)  # not while typing in the form
        self._show_chart(not self._draft.chart_hidden)
        self._form.changed.connect(self._step_changed)
        self._form.sample_all_requested.connect(self._sample_all)
        self._show_form()

    def reload_cells(self) -> None:
        chosen = self._draft.cell_name or self._cell.currentText()
        self._cell.clear()
        self._cell.addItems([cell.name for cell in self._context.settings.current.cells])
        self._cell.setCurrentIndex(max(0, self._cell.findText(chosen)))
        self._cell_chosen()

    # The library

    def _new(self) -> None:
        if self.may_leave():
            self._load("", Program((), self._profile().capacity_ah), saved=True)

    def _from_template(self, kind: str = "ocv") -> None:
        dialog = TemplateDialog(self._profile(), self._context.texts, self)
        dialog.choose(kind)
        if self.may_leave() and dialog.exec():
            self._load(dialog.name, dialog.program, saved=False)

    def _open_library(self) -> None:
        dialog = LibraryDialog(self._context, self._actions, self)
        chosen = dialog.exec() and dialog.chosen
        self.reload_draft()  # it may have been renamed or deleted there
        if chosen:
            self._open_saved(chosen)

    def reload_draft(self) -> None:
        self._name.setText(self._draft.name)
        self._selected = min(max(self._selected, 0), len(self._draft.program.steps) - 1)
        self._refresh()
        self._show_form()

    def _open_saved(self, name: str) -> None:
        if not self.may_leave():
            return
        t, library = self._context.texts, self._context.library
        program, cell_name = library.get(name), library.cell_of(name)
        cells = self._context.settings.current.cells
        cell = find_cell(cells, cell_name, program.cell_capacity_ah)
        if cell is not None:
            self._cell.setCurrentText(cell.name)
        self._load(name, program, saved=True, opened_as=name)
        if cell is None and cell_name:
            tell(self, t, t("program.cell_gone", name=cell_name), warning=True)

    def _save(self) -> bool:
        take_typed_number()
        t, library, name = self._context.texts, self._context.library, self._name.text().strip()
        if not name:
            tell(self, t, t("program.name_needed"))
            return False
        if name in library.names and name != self._draft.opened_as:
            question = t("program.replace.ask", name=name)
            if not ask(self, t, question, t("replace"), careful=True):
                return False
        library.save(name, self._draft.program, self._cell.currentText())
        self._draft.name, self._draft.opened_as, self._draft.saved = name, name, True
        self._refresh()
        return True

    def _delete_shown(self) -> None:
        """The saved program and what is on the screen, or only the latter if it
        was never saved."""
        t, name = self._context.texts, self._draft.opened_as
        if name in self._context.library.names:
            sure = shelf.ask_delete(self, self._context, self._actions, [name])
        else:
            shown = self._draft.name or t("program.untitled")
            question = t("program.discard.ask", name=shown)
            sure = ask(self, t, question, t("delete"), careful=True)
        if sure:
            shelf.empty_draft(self._context)
            self.reload_draft()

    @property
    def unsaved(self) -> bool:
        return self._draft.unsaved

    def may_leave(self) -> bool:
        """Offers to save the program first. False if the user wants to stay."""
        take_typed_number()
        if not self.unsaved:
            return True
        t = self._context.texts
        name = self._draft.name or t("program.untitled")
        save = ask_to_save(self, t, t("program.unsaved.ask", name=name))
        return save is not None and (not save or self._save())

    def _load(self, name: str, program: Program, saved: bool, opened_as: str = "") -> None:
        self._draft.name, self._draft.program, self._draft.saved = name, program, saved
        self._draft.opened_as = opened_as
        self._draft.undo.clear()
        self._name.setText(name)
        self._selected = 0 if program.steps else -1
        self._cell_chosen()
        self._show_form()

    # Editing

    def _profile(self) -> CellProfile:
        return self._context.settings.current.cells[max(0, self._cell.currentIndex())]

    def _cell_picked(self) -> None:
        self._draft.saved = False
        self._cell_chosen()
        self._show_form()

    def _cell_chosen(self) -> None:
        self._draft.cell_name = self._cell.currentText()
        capacity_ah = self._profile().capacity_ah
        self._draft.program = replace(self._draft.program, cell_capacity_ah=capacity_ah)
        self._refresh()

    def _rename(self, name: str) -> None:
        self._draft.name, self._draft.saved = name.strip(), False
        self._refresh()

    def _add_button(self, kind: str) -> QPushButton:
        widget = button("+ " + self._context.texts(f"step.{kind}"), lambda: self._add(kind))
        widget.setStyleSheet(add_button_style(kind, self._context.palette))
        return widget

    def _add(self, kind: str) -> None:
        cell, steps = self._profile(), self._draft.program.steps
        index = self._selected + 1
        step = new_step(kind, cell)
        self._edit(program_edit.insert(steps, index, step), index)

    def _remove(self) -> None:
        if self._selected >= 0:
            steps = program_edit.remove(self._draft.program.steps, self._selected)
            self._edit(steps, min(self._selected, len(steps) - 1))

    def _duplicate(self) -> None:
        take_typed_number()
        if self._selected >= 0:
            steps = program_edit.duplicate(self._draft.program.steps, self._selected)
            self._edit(steps, self._selected + 1)

    def _step_menu(self, place: QPoint) -> None:
        item = self._list.itemAt(place)
        if item is None:
            return
        t, last = self._context.texts, self._list.count() - 1
        self._list.setCurrentItem(item)
        menu = QMenu(self)
        menu.aboutToHide.connect(menu.deleteLater)
        menu.addAction(t("step.copy") + "\tCtrl+D", self._duplicate)
        menu.addAction(t("step.up"), lambda: self._shift(-1)).setEnabled(self._selected > 0)
        menu.addAction(t("step.down"), lambda: self._shift(1)).setEnabled(self._selected < last)
        menu.addSeparator()
        menu.addAction(t("delete") + "\tDel", self._remove)
        menu.popup(self._list.viewport().mapToGlobal(place))

    def _toggle_chart(self) -> None:
        self._draft.chart_hidden = not self._draft.chart_hidden
        self._show_chart(not self._draft.chart_hidden)

    def _show_chart(self, shown: bool) -> None:
        self._chart.setVisible(shown)
        text = "program.chart.hide" if shown else "program.chart.show"
        self._hide_chart.setText(self._context.texts(text))
        self._picture.setMaximumHeight(16_777_215 if shown else 130)
        self._split.setSizes([460, 240] if shown else [1000, 1])

    def _shift(self, by: int) -> None:
        target = self._selected + by
        if self._selected >= 0 and 0 <= target < len(self._draft.program.steps):
            self._move(self._selected, target)

    def _move(self, source: int, target: int) -> None:
        self._edit(program_edit.move(self._draft.program.steps, source, target), target)

    def _step_changed(self, step: Step) -> None:
        self._remember()
        steps = self._draft.program.steps
        changed = (*steps[: self._selected], step, *steps[self._selected + 1 :])
        self._draft.program = replace(self._draft.program, steps=changed)
        self._draft.saved = False
        self._refresh()

    def _now(self) -> Snapshot:
        return Snapshot(self._draft.program.steps, self._selected)

    def _remember(self) -> None:
        self._draft.undo.remember(self._now())

    def _undo_change(self) -> None:
        if self._draft.undo.can_undo:
            self._return_to(self._draft.undo.undo(self._now()))

    def _redo_change(self) -> None:
        if self._draft.undo.can_redo:
            self._return_to(self._draft.undo.redo(self._now()))

    def _return_to(self, snapshot: Snapshot) -> None:
        self._draft.program = replace(self._draft.program, steps=snapshot.steps)
        self._draft.saved = False
        self._selected = min(snapshot.selected, len(snapshot.steps) - 1)
        self._refresh()
        self._show_form()

    def _edit(self, steps: program_edit.Steps, selected: int) -> None:
        self._remember()
        self._draft.program = replace(self._draft.program, steps=steps)
        self._draft.saved = False
        self._selected = selected
        self._refresh()
        self._show_form()

    def _sample_all(self, every_s: float | None) -> None:
        self._edit(program_edit.sample_all(self._draft.program.steps, every_s), self._selected)

    def _pick(self, index: int) -> None:
        self._selected = index
        self._show_form()

    # Showing

    def _show_form(self) -> None:
        steps = self._draft.program.steps
        step = steps[self._selected] if 0 <= self._selected < len(steps) else None
        self._form.show_step(step, self._selected, len(steps), self._profile())

    def _refresh(self) -> None:
        self._autosave.changed()
        context, t, program = self._context, self._context.texts, self._draft.program
        limits = self._profile().limits
        issues = validate(program, limits, context.hardware)
        broken = {item.step_index for item in issues if item.step_index is not None}
        self._list.show_steps(program.steps, broken, self._selected)
        self._empty.setVisible(not program.steps)
        self._delete.setEnabled(
            bool(program.steps) or self._draft.opened_as in context.library.names
        )
        self._undo.setEnabled(self._draft.undo.can_undo)
        self._redo.setEnabled(self._draft.undo.can_redo)
        saved = t("program.unsaved") if self.unsaved else t("program.saved")
        self._saved.setText(saved if program.steps else "")
        self._saved.setStyleSheet(
            f"color: {context.palette.discharge if self.unsaved else context.palette.charge};"
        )
        self._note.clear()
        self._note.setToolTip("")
        self._problems.clear()
        if issues:
            self._chart.show_segments([], [])
            if program.steps:
                lines = [issue(item, limits, context.hardware, t) for item in issues]
                shown = lines[:MAX_SHOWN_ISSUES]
                if len(lines) > len(shown):
                    shown.append(f"+{len(lines) - len(shown)}")
                self._problems.setText("\n".join(shown))
            return
        expected = preview(program, self._profile().capacity_ah)
        self._chart.show_segments(
            [segment.duration_s for segment in expected.segments],
            [segment.current_a for segment in expected.segments],
        )
        time = duration(expected.duration_s)
        text = t("program.preview.note", time=time if expected.complete else f"> {time}")
        note = text if expected.complete else f"{text} {t('program.preview.more')}"
        self._note.setText(note)
        self._note.setToolTip(note)  # a small window cuts it off

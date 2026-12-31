"""Change the steps of a paused run and choose where it goes on."""

from dataclasses import dataclass, replace

from PySide6.QtCore import QPoint
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QDialog, QHBoxLayout, QMenu, QVBoxLayout, QWidget

from ebx_studio.core import program_edit
from ebx_studio.core.cell_profile import CellProfile
from ebx_studio.core.program import LoopStep, Program, Step
from ebx_studio.core.validation import validate
from ebx_studio.ui.context import Context
from ebx_studio.ui.describe import issue, step_detail, step_name
from ebx_studio.ui.program.new_step import KINDS, new_step
from ebx_studio.ui.program.step_form import StepForm
from ebx_studio.ui.program.step_list import StepList
from ebx_studio.ui.step_colors import add_button_style, step_kind
from ebx_studio.ui.widgets import Choice, button, label, panel, row, take_typed_number

MAX_SHOWN_ISSUES = 4


@dataclass(frozen=True)
class Edit:
    """``came_from`` gives for each step its place before the changes, or None."""

    steps: tuple[Step, ...]
    came_from: tuple[int | None, ...]
    resume_at: int
    selected: int


class RunEditor(QDialog):
    def __init__(
        self, context: Context, program: Program, cell: CellProfile, resume_at: int, parent: QWidget
    ) -> None:
        super().__init__(parent)
        self._context = context
        self._capacity_ah = program.cell_capacity_ah
        self._cell = cell
        steps = program.latest
        at = min(max(resume_at, 0), len(steps) - 1)
        self.edit = Edit(steps, tuple(range(len(steps))), at, at)
        self._first = self.edit
        self._past: list[Edit] = []
        self.resume_now = False
        t = context.texts
        self.setWindowTitle(t("run_edit.title"))
        self.resize(980, 680)
        self._list = StepList(context.palette, t)
        self._form = StepForm(t)
        self._kind = Choice()
        for kind in KINDS:
            self._kind.addItem(t(f"step.{kind}"), kind)
        self._kind.activated.connect(self._set_kind)
        self._resume = Choice()
        self._resume.setMinimumWidth(380)
        self._resume.activated.connect(self._set_resume)
        self._note = label("", "muted", wrap=True)
        self._problems = label("", "problem", wrap=True)
        self._undo = button("↶", self._undo_change, tip=f"{t('undo')} (Ctrl+Z)")
        self._apply = button(t("run_edit.apply"), lambda: self._accept(False))
        self._apply.setToolTip(t("tip.run_edit.apply"))
        self._go = button(t("run_edit.resume"), lambda: self._accept(True), "primary")
        self._build()
        self._list.picked.connect(self._pick)
        self._list.moved.connect(self._move)
        self._list.customContextMenuRequested.connect(self._menu)
        self._form.changed.connect(self._step_changed)
        self._form.sample_all_requested.connect(self._sample_all)
        QShortcut(QKeySequence(QKeySequence.StandardKey.Undo), self, self._undo_change)
        QShortcut(QKeySequence(QKeySequence.StandardKey.Delete), self._list, self._remove)
        self._show()

    @property
    def untouched(self) -> bool:
        now, first = self.edit, self._first
        return (now.steps, now.came_from, now.resume_at) == (
            first.steps,
            first.came_from,
            first.resume_at,
        )

    def _build(self) -> None:
        t = self._context.texts
        left = QVBoxLayout()
        for kinds in (KINDS[:4], KINDS[4:]):
            adds = []
            for kind in kinds:
                add = button(f"+ {t(f'step.{kind}')}", lambda kind=kind: self._add(kind))
                add.setStyleSheet(add_button_style(kind, self._context.palette))
                adds.append(add)
            left.addLayout(row(*adds, None))
        left.addWidget(self._list, 1)
        left.addLayout(
            row(
                button("↑", lambda: self._shift(-1), tip=t("step.up")),
                button("↓", lambda: self._shift(1), tip=t("step.down")),
                self._undo,
                None,
                button(t("step.copy"), self._duplicate),
                button(t("delete"), self._remove),
            )
        )
        right = QVBoxLayout()
        right.addLayout(row(label(t("run_edit.kind")), self._kind, None))
        right.addWidget(self._form, 1)
        body = QHBoxLayout()
        body.setSpacing(12)
        body.addWidget(panel(left), 4)
        body.addWidget(panel(right), 5)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        layout.addWidget(label(t("run_edit.title"), "title"))
        layout.addWidget(label(t("run_edit.help"), "muted", wrap=True))
        layout.addLayout(body, 1)
        layout.addLayout(row(label(t("run_edit.resume_at"), "section"), self._resume, None))
        layout.addWidget(self._note)
        layout.addWidget(self._problems)
        cancel = button(t("cancel"), self.reject)
        layout.addLayout(row(None, cancel, self._apply, self._go))

    # Editing

    def _change(self, edit: Edit) -> None:
        self._past.append(self.edit)
        self.edit = edit
        self._show()

    def _add(self, kind: str) -> None:
        take_typed_number()
        now, at = self.edit, self.edit.selected + 1
        steps = program_edit.insert(now.steps, at, new_step(kind, self._cell))
        self._change(self._inserted(now, steps, at))

    def _duplicate(self) -> None:
        take_typed_number()
        now = self.edit
        if now.steps:
            steps = program_edit.duplicate(now.steps, now.selected)
            self._change(self._inserted(now, steps, now.selected + 1))

    @staticmethod
    def _inserted(now: Edit, steps: tuple[Step, ...], at: int) -> Edit:
        came_from = (*now.came_from[:at], None, *now.came_from[at:])
        return Edit(steps, came_from, now.resume_at + (now.resume_at >= at), at)

    def _remove(self) -> None:
        """The run goes on at the same number, which is now the step after it."""
        now, at = self.edit, self.edit.selected
        if not now.steps:
            return
        steps = program_edit.remove(now.steps, at)
        came_from = (*now.came_from[:at], *now.came_from[at + 1 :])
        last = max(0, len(steps) - 1)
        resume_at = min(now.resume_at - (now.resume_at > at), last)
        self._change(Edit(steps, came_from, resume_at, min(at, last)))

    def _shift(self, by: int) -> None:
        target = self.edit.selected + by
        if self.edit.steps and 0 <= target < len(self.edit.steps):
            self._move(self.edit.selected, target)

    def _move(self, source: int, target: int) -> None:
        now = self.edit
        order = list(range(len(now.steps)))
        order.insert(target, order.pop(source))
        steps = program_edit.move(now.steps, source, target)
        came_from = tuple(now.came_from[old] for old in order)
        self._change(Edit(steps, came_from, order.index(now.resume_at), target))

    def _set_kind(self) -> None:
        """Another task for the step in its place."""
        now, kind = self.edit, self._kind.currentData()
        if now.steps and kind != step_kind(now.steps[now.selected]):
            self._change(replace(now, steps=self._with(new_step(kind, self._cell))))

    def _step_changed(self, step: Step) -> None:
        self._past.append(self.edit)
        self.edit = replace(self.edit, steps=self._with(step))
        self._refresh()  # not the form: the user is typing in it

    def _with(self, step: Step) -> tuple[Step, ...]:
        now = self.edit
        return (*now.steps[: now.selected], step, *now.steps[now.selected + 1 :])

    def _sample_all(self, every_s: float | None) -> None:
        self._change(replace(self.edit, steps=program_edit.sample_all(self.edit.steps, every_s)))

    def _undo_change(self) -> None:
        if self._past:
            self.edit = self._past.pop()
            self._show()

    def _pick(self, index: int) -> None:
        self.edit = replace(self.edit, selected=index)
        self._show_form()

    def _set_resume(self, index: int) -> None:
        self._past.append(self.edit)
        self.edit = replace(self.edit, resume_at=index)
        self._refresh()

    def _menu(self, place: QPoint) -> None:
        item = self._list.itemAt(place)
        if item is None:
            return
        t = self._context.texts
        self._list.setCurrentItem(item)
        at = self.edit.selected
        menu = QMenu(self)
        menu.aboutToHide.connect(menu.deleteLater)
        here = menu.addAction(t("run_edit.here"), lambda: self._set_resume(at))
        here.setEnabled(not isinstance(self.edit.steps[at], LoopStep))
        menu.addSeparator()
        menu.addAction(t("step.copy"), self._duplicate)
        menu.addAction(t("delete"), self._remove)
        menu.popup(self._list.viewport().mapToGlobal(place))

    # Showing

    def _show(self) -> None:
        self._refresh()
        self._show_form()

    def _show_form(self) -> None:
        now = self.edit
        step = now.steps[now.selected] if now.steps else None
        self._form.show_step(step, now.selected, len(now.steps), self._cell)
        self._kind.setEnabled(step is not None)
        if step is not None:
            self._kind.setCurrentIndex(KINDS.index(step_kind(step)))

    def _refresh(self) -> None:
        context, t, now = self._context, self._context.texts, self.edit
        limits = self._cell.limits
        issues = validate(Program(now.steps, self._capacity_ah), limits, context.hardware)
        broken = {item.step_index for item in issues if item.step_index is not None}
        self._list.show_steps(now.steps, broken, now.selected)
        self._resume.clear()
        for number, step in enumerate(now.steps):
            self._resume.addItem(f"{number + 1}.  {step_name(step, t)}   {step_detail(step, t)}")
            self._resume.model().item(number).setEnabled(not isinstance(step, LoopStep))
        self._resume.setCurrentIndex(now.resume_at)
        lines = [issue(item, limits, context.hardware, t) for item in issues[:MAX_SHOWN_ISSUES]]
        if now.steps and isinstance(now.steps[now.resume_at], LoopStep):
            lines.append(t("run_edit.not_a_loop"))
        self._problems.setText("\n".join(lines))
        self._problems.setVisible(bool(lines))
        self._note.setText("" if lines else t(self._what_happens()))
        self._undo.setEnabled(bool(self._past))
        for ok in (self._apply, self._go):
            ok.setEnabled(not lines)

    def _what_happens(self) -> str:
        now, at = self.edit, self._first.resume_at
        same = now.came_from[now.resume_at] == at
        if same and type(now.steps[now.resume_at]) is type(self._first.steps[at]):
            return "run_edit.goes_on"
        return "run_edit.starts"

    def _accept(self, resume_now: bool) -> None:
        take_typed_number()
        if self._go.isEnabled():
            self.resume_now = resume_now
            self.accept()

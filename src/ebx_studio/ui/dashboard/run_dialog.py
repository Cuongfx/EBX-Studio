"""Set a program and a kind of cell for one or more channels, or start them."""

from dataclasses import replace

from PySide6.QtWidgets import QCheckBox, QDialog, QGridLayout, QVBoxLayout, QWidget

from ebx_studio.core.cell_profile import CellProfile
from ebx_studio.core.expand import expand
from ebx_studio.core.preview import preview
from ebx_studio.core.program import ChargeStep, DischargeStep, LoopStep
from ebx_studio.core.validation import validate
from ebx_studio.storage.assignments import Assignment
from ebx_studio.ui.cell_types import add_cell, limits_text
from ebx_studio.ui.channel_actions import ChannelActions, Key
from ebx_studio.ui.context import Context
from ebx_studio.ui.dashboard.name_field import NameField
from ebx_studio.ui.dashboard.program_choices import Offer, offers
from ebx_studio.ui.describe import duration, issue
from ebx_studio.ui.live_store import RunInfo
from ebx_studio.ui.program.library_dialog import LibraryDialog
from ebx_studio.ui.program.template_dialog import TemplateDialog
from ebx_studio.ui.widgets import Choice, button, label, row, tell


class RunDialog(QDialog):
    """``keys`` are ticked at first; all channels of their testers are offered."""

    def __init__(
        self,
        context: Context,
        actions: ChannelActions,
        parent: QWidget,
        keys: list[Key],
    ) -> None:
        super().__init__(parent)
        self._context = context
        self._actions = actions
        self._first = keys[0]
        t = context.texts
        self.setWindowTitle(t("run.title"))
        self.setMinimumWidth(600)
        existing = context.assignments.get(*keys[0])
        self._offers = offers(context, existing)
        self._made: list[Offer] = []  # from a template, in this dialog
        self._program = Choice()
        self._program.addItems([offer.label for offer in self._offers])
        self._cell = Choice()
        self._fill_cells(existing.cell_name if existing else "")
        self._name = NameField(context)
        self._summary = label("", "muted", wrap=True)
        self._problem = label("", "problem", wrap=True)
        self._assign = button(t("run.assign"), self._save, tip=t("tip.assign"))
        self._start = button(t("run.start"), self._begin, "primary", t("tip.run_start"))
        self._boxes: dict[Key, QCheckBox] = {}

        form = QGridLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(10)
        form.setColumnStretch(1, 1)
        form.addWidget(label(t("run.program")), 0, 0)
        form.addWidget(self._program, 0, 1)
        form.addWidget(button(t("program.template") + "…", self._from_template), 0, 2)
        manage = button(t("library.manage"), self._manage, tip=t("tip.program.open"))
        form.addWidget(manage, 0, 3)
        form.addWidget(label(t("run.cell")), 1, 0)
        form.addWidget(self._cell, 1, 1, 1, 2)
        form.addWidget(button(t("cell.add"), self._add_cell, tip=t("tip.cell.add")), 1, 3)
        for place, tester in enumerate(dict.fromkeys(tester for tester, _ in keys), 2):
            channels = QGridLayout()
            for number in range(8):
                box = QCheckBox(t("channel", n=number + 1))
                box.setEnabled(actions.idle(tester, number))
                box.setChecked((tester, number) in keys and box.isEnabled())
                box.toggled.connect(self._refresh)
                self._boxes[tester, number] = box
                channels.addWidget(box, number // 4, number % 4)
            form.addWidget(label(tester), place, 0)
            form.addLayout(channels, place, 1, 1, 3)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(14)
        layout.addWidget(label(t("run.title"), "title"))
        layout.addLayout(form)
        layout.addWidget(label(t("name.label"), "section"))
        layout.addWidget(self._name)
        layout.addWidget(self._summary)
        layout.addWidget(self._problem)
        layout.addStretch()
        layout.addLayout(row(None, button(t("cancel"), self.reject), self._assign, self._start))
        self._program.currentIndexChanged.connect(self._refresh)
        self._cell.currentIndexChanged.connect(self._refresh)
        self._refresh()

    def _fill_cells(self, choose: str) -> None:
        """Nothing is chosen for the user: the kind of cell decides the protection."""
        self._cell.blockSignals(True)
        self._cell.clear()
        self._cell.addItem(self._context.texts("run.pick_cell"))
        self._cell.addItems([cell.name for cell in self._context.settings.current.cells])
        self._cell.setCurrentIndex(max(0, self._cell.findText(choose)))
        self._cell.blockSignals(False)

    def _chosen_cell(self) -> CellProfile | None:
        index = self._cell.currentIndex() - 1
        return self._context.settings.current.cells[index] if index >= 0 else None

    def _add_cell(self) -> None:
        if cell := add_cell(self._context, self):
            self._fill_cells(cell.name)
            self._refresh()

    def _manage(self) -> None:
        """The list may be shorter afterwards, or have other names."""
        shown = self._selected()
        before = shown.name if shown else ""
        dialog = LibraryDialog(self._context, self._actions, self, choose="use")
        name = dialog.chosen if dialog.exec() else before
        existing = self._context.assignments.get(*self._first)
        self._offers = [*offers(self._context, existing), *self._made]
        names = [offer.name for offer in self._offers]
        self._program.blockSignals(True)
        self._program.clear()
        self._program.addItems([offer.label for offer in self._offers])
        if name in names:
            self._program.setCurrentIndex(names.index(name))
        self._program.blockSignals(False)
        self._refresh()

    def _from_template(self) -> None:
        cell = self._chosen_cell()
        if cell is None:
            tell(self, self._context.texts, self._context.texts("run.cell_first"))
            return
        dialog = TemplateDialog(cell, self._context.texts, self)
        if dialog.exec():
            made = Offer(dialog.name, dialog.name, dialog.program, cell.name)
            self._made.append(made)
            self._offers.append(made)
            self._program.addItem(dialog.name)
            self._program.setCurrentIndex(len(self._offers) - 1)

    def _selected(self) -> RunInfo | None:
        cell = self._chosen_cell()
        if self._program.currentIndex() < 0 or cell is None:
            return None
        offer = self._offers[self._program.currentIndex()]
        # A C-rate refers to the cell that is really in the channel.
        return RunInfo(
            offer.name, replace(offer.program, cell_capacity_ah=cell.capacity_ah), cell.limits
        )

    def _checked(self) -> list[Key]:
        return [key for key, box in self._boxes.items() if box.isChecked()]

    def _refresh(self) -> None:
        t = self._context.texts
        info = self._selected()
        self._summary.clear()
        self._problem.clear()
        self._assign.setEnabled(False)
        self._start.setEnabled(False)
        if info is None:
            missing = "run.no_program" if self._program.currentIndex() < 0 else "run.cell_first"
            self._problem.setText(t(missing))
            return
        hardware = self._context.hardware
        issues = validate(info.program, info.limits, hardware)
        if issues:
            lines = [issue(item, info.limits, hardware, t) for item in issues[:5]]
            self._problem.setText("\n".join(lines))
            return
        self._summary.setText(self._describe(info))
        checked = self._checked()
        self._name.set_default(info.name)
        self._name.set_channels(checked)
        waiting = [key for key in checked if not self._actions.can_start(*key)]
        if waiting:
            names = ", ".join(t("channel", n=number + 1) for _, number in waiting)
            self._problem.setText(t("run.not_ready", channels=names))
        self._assign.setEnabled(bool(checked))
        self._start.setEnabled(bool(checked) and not waiting)

    def _describe(self, info: RunInfo) -> str:
        t, program = self._context.texts, info.program
        active = [s for s in expand(program).steps if isinstance(s, ChargeStep | DischargeStep)]
        expected = preview(program, program.cell_capacity_ah)
        time = duration(expected.duration_s)
        summary = t(
            "run.summary",
            steps=len(program.steps),
            time=time if expected.complete else f"> {time}",
            current=max((program.command_for(s).current_a for s in active), default=0.0),
        )
        lines = [summary, limits_text(info.limits, t)]
        cell, offer = self._chosen_cell(), self._offers[self._program.currentIndex()]
        if offer.cell_name and offer.cell_name != cell.name:
            lines.append(t("run.other_cell", name=offer.cell_name))
        if cell.not_for_cycling and any(isinstance(s, LoopStep) for s in program.steps):
            lines.append(t("run.not_for_cycling"))
        return "\n".join(lines)

    def _save(self) -> list[Assignment]:
        info, cell_name = self._selected(), self._cell.currentText()
        items = [
            Assignment(tester, channel, info.name, info.program, info.limits, cell_name)
            for tester, channel in self._checked()
        ]
        self._actions.assign(items)
        self.accept()
        return items

    def _begin(self) -> None:
        if not self._name.settle():
            return
        name, replaces = self._name.text, self._name.replace
        for item in self._save():
            self._actions.start(item, name, replaces)

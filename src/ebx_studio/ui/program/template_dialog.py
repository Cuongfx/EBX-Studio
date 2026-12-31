"""Fill in a ready-made test and turn it into a program."""

from dataclasses import replace

from PySide6.QtWidgets import QDialog, QScrollArea, QStackedWidget, QVBoxLayout, QWidget

from ebx_studio.core.cell_profile import CellProfile
from ebx_studio.core.program import Program
from ebx_studio.core.program_edit import sample_all
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.program.block_forms import HppcForm, OcvForm, ProfileForm
from ebx_studio.ui.program.simple_forms import CapacityForm, RateForm
from ebx_studio.ui.program.tf_form import TfForm
from ebx_studio.ui.widgets import Choice, SampleBox, button, label, row

FORMS = (OcvForm, HppcForm, ProfileForm, TfForm, CapacityForm, RateForm)


class TemplateDialog(QDialog):
    def __init__(self, cell: CellProfile, t: Texts, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle(t("template.title"))
        self.resize(780, 760)
        self.name = ""
        self.program = Program(())
        self._kind = Choice()
        self._stack = QStackedWidget()
        self._problem = label("", "problem", wrap=True)
        self._sampling = SampleBox(None)
        self._sampling.setToolTip(t("step.sample.help"))
        for form in FORMS:
            self._kind.addItem(t(f"template.{form.key}"))
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(form(cell, t))
            self._stack.addWidget(scroll)
        self._kind.currentIndexChanged.connect(self._stack.setCurrentIndex)
        self._kind.currentIndexChanged.connect(self._problem.clear)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        layout.addWidget(label(t("template.title"), "title"))
        layout.addLayout(row(self._kind, label(cell.name, "muted"), None))
        layout.addWidget(self._stack, 1)
        layout.addLayout(
            row(label(t("step.sample")), self._sampling, label(t("template.sample"), "muted"), None)
        )
        layout.addWidget(self._problem)
        layout.addLayout(
            row(
                None,
                button(t("cancel"), self.reject),
                button(t("template.create"), self._create, "primary"),
            )
        )

    def choose(self, key: str) -> None:
        self._kind.setCurrentIndex([form.key for form in FORMS].index(key))

    def _create(self) -> None:
        try:
            form = self._stack.currentWidget().widget()
            program = form.build()
        except ValueError as error:
            self._problem.setText(str(error))
            return
        steps = sample_all(program.steps, self._sampling.every_s)
        self.program = replace(program, steps=steps)
        self.name = form.program_name
        self.accept()

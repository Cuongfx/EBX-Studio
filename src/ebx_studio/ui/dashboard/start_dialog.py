"""Confirm a start: what runs, which version of it, and the name to save under."""

from PySide6.QtWidgets import QCheckBox, QDialog, QVBoxLayout, QWidget

from ebx_studio.core.validation import validate
from ebx_studio.storage.assignments import Assignment
from ebx_studio.ui.cell_types import limits_text
from ebx_studio.ui.context import Context
from ebx_studio.ui.dashboard.name_field import NameField
from ebx_studio.ui.dashboard.program_choices import newer_version
from ebx_studio.ui.widgets import button, label, row


class StartDialog(QDialog):
    def __init__(self, context: Context, items: list[Assignment], parent: QWidget) -> None:
        super().__init__(parent)
        self._context = context
        self._items = items
        self._newer = [newer_version(context, item) for item in items]
        t = context.texts
        self.setWindowTitle(t("start"))
        self.setMinimumWidth(520)
        self._version = QCheckBox(t("start.newer"))
        self._about = label("", wrap=True)
        self._name = NameField(context)
        self._name.set_default(items[0].name)
        self._name.set_channels([(item.tester, item.channel) for item in items])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        one = f"{items[0].tester}, {t('channel', n=items[0].channel + 1)}"
        many = t("start_many.ask", n=len(items))
        title = t("start.ask", channel=one) if len(items) == 1 else many
        layout.addWidget(label(title, "title"))
        layout.addWidget(self._about)
        if any(self._newer):
            layout.addWidget(label(t("start.edited"), "problem", wrap=True))
            layout.addWidget(self._version)
            usable = not any(
                validate(item.program, item.limits, context.hardware)
                for item in self._newer
                if item
            )
            self._version.setChecked(usable)
            self._version.setEnabled(usable)
            if not usable:
                layout.addWidget(label(t("start.newer_invalid"), "problem", wrap=True))
        layout.addWidget(label(t("name.label"), "section"))
        layout.addWidget(self._name)
        layout.addStretch()
        start = button(t("start"), self._accept, "primary")
        start.setDefault(True)
        layout.addLayout(row(None, button(t("cancel"), self.reject), start))
        self._version.toggled.connect(self._describe)
        self._describe()
        self._name.setFocus()

    @property
    def items(self) -> list[Assignment]:
        if not self._version.isChecked():
            return self._items
        return [new or old for new, old in zip(self._newer, self._items, strict=True)]

    @property
    def name(self) -> str:
        return self._name.text

    @property
    def replace(self) -> bool:
        return self._name.replace

    def _accept(self) -> None:
        if self._name.settle():
            self.accept()

    def _describe(self) -> None:
        t, items = self._context.texts, self.items
        if len(items) > 1:
            lines = [
                f"{item.tester}, {t('channel', n=item.channel + 1)}: "
                + t("start.program", name=item.name, steps=len(item.program.steps))
                for item in items
            ]
        else:
            (item,) = items
            lines = [
                t("start.program", name=item.name, steps=len(item.program.steps)),
                f"{t('run.cell')}: {item.cell_name}",
                limits_text(item.limits, t),
            ]
        self._about.setText("\n".join(lines))

"""Choose the step a running program should jump to."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from ebx_studio.core.program import LoopStep, Program
from ebx_studio.ui.describe import step_detail, step_name
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.widgets import button, label, row


class GotoDialog(QDialog):
    def __init__(self, program: Program, current: int, t: Texts, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle(t("goto"))
        self.resize(480, 460)
        self.target: int | None = None
        self._program = program
        now = program.position(current).step - program.latest_start
        self._list = QListWidget()
        for index, step in enumerate(program.latest):
            text = f"{index + 1}.  {step_name(step, t)}   {step_detail(step, t)}"
            item = QListWidgetItem(f"{text}   ◀" if index == now else text)
            if isinstance(step, LoopStep):  # not something to run by itself
                item.setFlags(Qt.ItemFlag.NoItemFlags)
            self._list.addItem(item)
        self._jump = button(t("goto.do"), self._choose, "primary")
        self._jump.setEnabled(False)
        self._list.currentRowChanged.connect(lambda index: self._jump.setEnabled(index >= 0))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        layout.addWidget(label(t("goto.help"), "muted", wrap=True))
        layout.addWidget(self._list)
        layout.addLayout(row(None, button(t("cancel"), self.reject), self._jump))

    def _choose(self) -> None:
        self.target = self._program.first_index(
            self._program.latest_start + self._list.currentRow()
        )
        self.accept()

"""Name a tester and choose its port."""

from PySide6.QtWidgets import QDialog, QFormLayout, QLineEdit, QVBoxLayout, QWidget

from ebx_studio.device.discovery import list_serial_ports
from ebx_studio.storage.settings import SavedTester
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.widgets import Choice, button, label, row


class TesterDialog(QDialog):
    """An existing tester keeps its name, because saved runs refer to it."""

    def __init__(
        self,
        t: Texts,
        others: list[SavedTester],
        existing: SavedTester | None,
        parent: QWidget,
    ) -> None:
        super().__init__(parent)
        self._t = t
        self._others = others
        self.tester: SavedTester | None = None
        self.setWindowTitle(t("add_tester"))
        self.setMinimumWidth(480)
        self._name = QLineEdit(existing.name if existing else f"EBC-X {len(others) + 1}")
        self._name.setEnabled(existing is None)
        self._port = Choice()
        for port in list_serial_ports():
            self._port.addItem(f"{port.name}  ·  {port.description}", port.name)
        if existing:
            self._port.setCurrentIndex(max(0, self._port.findData(existing.port)))
        self._problem = label("", "problem", wrap=True)
        if not self._port.count():
            self._problem.setText(t("tester.no_ports"))
        form = QFormLayout()
        form.setSpacing(10)
        form.addRow(t("name"), self._name)
        form.addRow(t("tester.port"), self._port)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        layout.addLayout(form)
        layout.addWidget(label(t("tester.warning"), "muted", wrap=True))
        layout.addWidget(self._problem)
        layout.addLayout(
            row(None, button(t("cancel"), self.reject), button(t("save"), self._accept, "primary"))
        )

    def _accept(self) -> None:
        name, port = self._name.text().strip(), self._port.currentData()
        if port is None:
            self._problem.setText(self._t("tester.no_ports"))
        elif not name or any(other.name == name for other in self._others):
            self._problem.setText(self._t("tester.name_taken"))
        elif any(other.port == port for other in self._others):
            self._problem.setText(self._t("tester.port_taken"))
        else:
            self.tester = SavedTester(name, port)
            self.accept()

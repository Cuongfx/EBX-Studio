"""Describe a kind of cell and how it is protected."""

from PySide6.QtWidgets import QDialog, QFormLayout, QLineEdit, QVBoxLayout, QWidget

from ebx_studio.core.cell_profile import CellProfile
from ebx_studio.core.protection import ChannelLimits
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.widgets import Choice, NumberBox, button, label, row


class CellDialog(QDialog):
    """Without a cell it starts empty, so that no number of another kind of cell
    is taken over unseen; one can be chosen to start from."""

    def __init__(
        self,
        t: Texts,
        cell: CellProfile | None,
        others: tuple[CellProfile, ...],
        parent: QWidget,
    ) -> None:
        super().__init__(parent)
        self._t = t
        self._others = others
        self.cell = cell
        self.setWindowTitle(t("cell.title"))
        self.setMinimumWidth(500)
        self._name = QLineEdit()
        self._name.setPlaceholderText(t("cell.name_hint"))
        self._capacity = NumberBox(0, "Ah", 3)
        self._charge_v = NumberBox(0, "V", 3)
        self._discharge_v = NumberBox(0, "V", 3)
        self._cutoff = NumberBox(0, "A", 3)
        self._max_v = NumberBox(0, "V", 3)
        self._min_v = NumberBox(0, "V", 3)
        self._charge_a = NumberBox(0, "A", 3)
        self._discharge_a = NumberBox(0, "A", 3)
        self._problem = label("", "problem", wrap=True)
        form = QFormLayout()
        form.setSpacing(10)
        if cell is None:
            self._from = Choice()
            self._from.addItems([t("cell.from_nothing"), *(other.name for other in others)])
            self._from.activated.connect(self._copy)
            form.addRow(t("cell.from"), self._from)
        form.addRow(t("name"), self._name)
        for key, box in (
            ("cell.capacity", self._capacity),
            ("cell.charge_v", self._charge_v),
            ("cell.discharge_v", self._discharge_v),
            ("cell.cutoff_a", self._cutoff),
        ):
            form.addRow(t(key), box)
        form.addRow(label(t("cell.protection"), "section"))
        for key, box in (
            ("cell.max_v", self._max_v),
            ("cell.min_v", self._min_v),
            ("cell.max_charge_a", self._charge_a),
            ("cell.max_discharge_a", self._discharge_a),
        ):
            form.addRow(t(key), box)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        layout.addWidget(label(t("cell.title"), "title"))
        layout.addLayout(form)
        layout.addWidget(self._problem)
        layout.addLayout(
            row(None, button(t("cancel"), self.reject), button(t("save"), self._accept, "primary"))
        )
        if cell is not None:
            self._name.setText(cell.name)
            self._fill(cell)

    def _copy(self, index: int) -> None:
        if index > 0:
            self._fill(self._others[index - 1])

    def _fill(self, cell: CellProfile) -> None:
        for box, value in (
            (self._capacity, cell.capacity_ah),
            (self._charge_v, cell.charge_voltage_v),
            (self._discharge_v, cell.discharge_voltage_v),
            (self._cutoff, cell.charge_cutoff_a),
            (self._max_v, cell.limits.max_voltage_v),
            (self._min_v, cell.limits.min_voltage_v),
            (self._charge_a, cell.limits.charge_a),
            (self._discharge_a, cell.limits.discharge_a),
        ):
            box.setValue(value)

    def _accept(self) -> None:
        # The note is about the currents of the datasheet, not about others.
        same = self.cell is not None and (
            self.cell.limits.charge_a,
            self.cell.limits.discharge_a,
        ) == (self._charge_a.value(), self._discharge_a.value())
        cell = CellProfile(
            self._name.text().strip(),
            self._capacity.value(),
            self._charge_v.value(),
            self._discharge_v.value(),
            ChannelLimits(
                self._min_v.value(),
                self._max_v.value(),
                self._discharge_a.value(),
                self._charge_a.value(),
            ),
            self._cutoff.value(),
            not_for_cycling=same and self.cell.not_for_cycling,
        )
        if problem := self._problem_with(cell):
            self._problem.setText(self._t(problem))
        else:
            self.cell = cell
            self.accept()

    def _problem_with(self, cell: CellProfile) -> str:
        limits = cell.limits
        if not cell.name:
            return "cell.name_needed"
        if cell.name in (other.name for other in self._others):
            return "cell.name_taken"
        amounts = (cell.capacity_ah, cell.charge_cutoff_a, limits.charge_a, limits.discharge_a)
        if min(amounts) <= 0:
            return "cell.zero"
        if cell.charge_cutoff_a >= limits.charge_a:
            return "cell.cutoff_high"
        ordered = (
            0
            < limits.min_voltage_v
            <= cell.discharge_voltage_v
            < cell.charge_voltage_v
            <= limits.max_voltage_v
        )
        return "" if ordered else "cell.bad_voltages"

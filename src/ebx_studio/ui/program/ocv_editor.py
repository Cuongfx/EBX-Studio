"""Edit an OCV step: every value of every phase inside it."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QFormLayout, QVBoxLayout, QWidget

from ebx_studio.core.blocks import OcvStep
from ebx_studio.core.c_rate import Amps, CRate
from ebx_studio.core.cell_profile import CellProfile
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.widgets import CurrentBox, DurationBox, NumberBox, label


def new_ocv(cell: CellProfile) -> OcvStep:
    return OcvStep(
        prepare_current=CRate(0.5),
        prepare_voltage_v=cell.charge_voltage_v,
        prepare_cutoff=Amps(cell.charge_cutoff_a),
        discharge_current=CRate(0.05),
        min_voltage_v=cell.discharge_voltage_v,
        charge_current=CRate(0.05),
        charge_voltage_v=cell.charge_voltage_v,
        charge_cutoff=CRate(0.02),
    )


class OcvEditor(QWidget):
    changed = Signal(object)

    def __init__(self, t: Texts, step: OcvStep) -> None:
        super().__init__()
        self._t = t
        self._sampling = step.sample_every_s
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._section("o.prepare")
        self._prepare = self._add("step.current", CurrentBox(step.prepare_current))
        self._prepare_v = self._add("step.ceiling", NumberBox(step.prepare_voltage_v, "V", 3))
        self._prepare_cutoff = self._add("step.cutoff_current", CurrentBox(step.prepare_cutoff))
        self._rest_prepare = self._add("o.rest", DurationBox(step.rest_after_prepare_s))
        self._section("o.discharge")
        self._discharge = self._add("step.current", CurrentBox(step.discharge_current))
        self._min = self._add("step.cutoff_voltage", NumberBox(step.min_voltage_v, "V", 3))
        self._rest_discharge = self._add("o.rest", DurationBox(step.rest_after_discharge_s))
        self._with_charge = QCheckBox(t("t.include_charge"))
        self._with_charge.setChecked(step.include_charge)
        self._with_charge.toggled.connect(self._edited)
        self._section("o.charge")
        self._form.addRow(self._with_charge)
        self._charge = self._add("step.current", CurrentBox(step.charge_current))
        self._charge_v = self._add("step.ceiling", NumberBox(step.charge_voltage_v, "V", 3))
        self._charge_cutoff = self._add("step.cutoff_current", CurrentBox(step.charge_cutoff))
        self._rest_charge = self._add("o.rest", DurationBox(step.rest_after_charge_s))
        self._show_charge()

    @property
    def step(self) -> OcvStep:
        return OcvStep(
            prepare_current=self._prepare.setting,
            prepare_voltage_v=self._prepare_v.value(),
            prepare_cutoff=self._prepare_cutoff.setting,
            discharge_current=self._discharge.setting,
            min_voltage_v=self._min.value(),
            charge_current=self._charge.setting,
            charge_voltage_v=self._charge_v.value(),
            charge_cutoff=self._charge_cutoff.setting,
            rest_after_prepare_s=self._rest_prepare.seconds,
            rest_after_discharge_s=self._rest_discharge.seconds,
            rest_after_charge_s=self._rest_charge.seconds,
            include_charge=self._with_charge.isChecked(),
            sample_every_s=self._sampling,
        )

    def _section(self, text: str) -> None:
        self._layout.addWidget(label(self._t(text), "section"))
        self._form = QFormLayout()
        self._form.setSpacing(8)
        self._layout.addLayout(self._form)

    def _add[W: QWidget](self, text: str, box: W) -> W:
        signal = box.valueChanged if isinstance(box, NumberBox) else box.changed
        signal.connect(self._edited)
        self._form.addRow(self._t(text), box)
        return box

    def _show_charge(self) -> None:
        for box in (self._charge, self._charge_v, self._charge_cutoff, self._rest_charge):
            box.setEnabled(self._with_charge.isChecked())

    def _edited(self, *_: object) -> None:
        self._show_charge()
        self.changed.emit(self.step)

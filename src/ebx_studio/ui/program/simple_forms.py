"""Template forms for capacity and rate tests."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFormLayout, QLineEdit, QVBoxLayout, QWidget

from ebx_studio.core.c_rate import Amps, CRate, CurrentSetting
from ebx_studio.core.cell_profile import CellProfile
from ebx_studio.core.program import Program
from ebx_studio.templates import capacity
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.widgets import CurrentBox, DurationBox, NumberBox, label


class TemplateForm(QWidget):
    """``build`` raises ValueError with a message for the user."""

    key: str

    def __init__(self, cell: CellProfile, t: Texts) -> None:
        super().__init__()
        self._t = t
        self._cell = cell
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.addWidget(label(t(f"template.{self.key}.help"), "muted", wrap=True))
        self._form = QFormLayout()
        self._form.setSpacing(10)
        self._layout.addLayout(self._form)
        self._layout.setAlignment(Qt.AlignmentFlag.AlignTop)

    @property
    def program_name(self) -> str:
        return self._t(f"template.{self.key}")

    def build(self) -> Program:
        raise NotImplementedError

    def _current(self, text: str, value: CurrentSetting) -> CurrentBox:
        return self._add(text, CurrentBox(value))

    def _duration(self, text: str, seconds: float) -> DurationBox:
        return self._add(text, DurationBox(seconds))

    def _volts(self, text: str, value: float) -> NumberBox:
        return self._add(text, NumberBox(value, "V", 3))

    def _add[W: QWidget](self, text: str, widget: W) -> W:
        self._form.addRow(self._t(text), widget)
        return widget


class CapacityForm(TemplateForm):
    key = "capacity"

    def __init__(self, cell: CellProfile, t: Texts) -> None:
        super().__init__(cell, t)
        self._charge = self._current("t.charge_current", CRate(0.5))
        self._cutoff = self._current("t.cutoff", Amps(cell.charge_cutoff_a))
        self._discharge = self._current("t.discharge_current", CRate(0.5))
        self._max = self._volts("t.max_v", cell.charge_voltage_v)
        self._min = self._volts("t.min_v", cell.discharge_voltage_v)
        self._rest = self._duration("t.rest", 1800)
        self._cycles = self._add("t.cycles", NumberBox(1, decimals=0, low=1, high=100_000))

    def build(self) -> Program:
        return capacity.cycling(
            self._charge.setting,
            self._cutoff.setting,
            self._discharge.setting,
            self._max.value(),
            self._min.value(),
            self._rest.seconds,
            int(self._cycles.value()),
            self._cell.capacity_ah,
        )


class RateForm(TemplateForm):
    key = "rate"

    def __init__(self, cell: CellProfile, t: Texts) -> None:
        super().__init__(cell, t)
        self._charge = self._current("t.charge_current", CRate(0.5))
        self._cutoff = self._current("t.cutoff", Amps(cell.charge_cutoff_a))
        self._rates = self._add("t.rates", QLineEdit("0.2 0.5 1 2"))
        self._max = self._volts("t.max_v", cell.charge_voltage_v)
        self._min = self._volts("t.min_v", cell.discharge_voltage_v)
        self._rest = self._duration("t.rest", 1800)

    def build(self) -> Program:
        text = self._rates.text().strip()
        try:
            parts = (part.strip(",;").replace(",", ".") for part in text.split())
            rates = tuple(CRate(float(part)) for part in parts)
        except ValueError:
            rates = ()
        if not rates:
            raise ValueError(self._t("t.rates.bad", text=text))
        return capacity.rate_test(
            self._charge.setting,
            self._cutoff.setting,
            rates,
            self._max.value(),
            self._min.value(),
            self._rest.seconds,
            self._cell.capacity_ah,
        )

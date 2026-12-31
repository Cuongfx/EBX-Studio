"""Form for the ageing test of a .tf file: fast charges that follow a profile."""

from ebx_studio.core.cell_profile import CellProfile
from ebx_studio.templates.tf_parts import AgeingSettings
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.program.simple_forms import TemplateForm
from ebx_studio.ui.widgets import NumberBox, label


class AgeingForm(TemplateForm):
    key = "ageing"

    def __init__(self, cell: CellProfile, t: Texts, s: AgeingSettings) -> None:
        super().__init__(cell, t)
        self._profile = s.profile
        values = s.profile.values
        current = f"{min(values):.2f}–{max(values):.2f} A"
        self._add("a.profile", label(f"{t('w.profile', n=len(values))}, {current}"))
        self._max = self._volts("t.max_v", s.max_voltage_v)
        self._cutoff = self._current("t.cutoff", s.charge_cutoff)
        self._rest_charge = self._duration("t.rest_charge", s.rest_after_charge_s)
        self._discharge = self._current("t.discharge_current", s.discharge_current)
        self._min = self._volts("t.min_v", s.min_voltage_v)
        self._rest_discharge = self._duration("t.rest_discharge", s.rest_after_discharge_s)
        self._cycles = self._add("t.cycles", NumberBox(s.cycles, decimals=0, low=1, high=100_000))

    @property
    def step(self) -> AgeingSettings:
        return AgeingSettings(
            profile=self._profile,
            max_voltage_v=self._max.value(),
            charge_cutoff=self._cutoff.setting,
            rest_after_charge_s=self._rest_charge.seconds,
            discharge_current=self._discharge.setting,
            min_voltage_v=self._min.value(),
            rest_after_discharge_s=self._rest_discharge.seconds,
            cycles=int(self._cycles.value()),
        )

"""Template forms that make a Pulse, OCV or HPPC step."""

from pathlib import Path

from ebx_studio.core.c_rate import Amps, CRate
from ebx_studio.core.cell_profile import CellProfile
from ebx_studio.core.program import ChargeStep, Program, RestStep
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.program.hppc_table import HppcTable, new_hppc
from ebx_studio.ui.program.ocv_editor import OcvEditor, new_ocv
from ebx_studio.ui.program.pulse_editor import PulseEditor, new_pulse
from ebx_studio.ui.program.simple_forms import TemplateForm


class OcvForm(TemplateForm):
    key = "ocv"

    def __init__(self, cell: CellProfile, t: Texts) -> None:
        super().__init__(cell, t)
        self._editor = OcvEditor(t, new_ocv(cell))
        self._layout.addWidget(self._editor)

    def build(self) -> Program:
        return Program((self._editor.step,), self._cell.capacity_ah)


class HppcForm(TemplateForm):
    key = "hppc"

    def __init__(self, cell: CellProfile, t: Texts) -> None:
        super().__init__(cell, t)
        self._prepare = self._current("t.prepare_current", CRate(0.5))
        self._cutoff = self._current("t.prepare_cutoff", Amps(cell.charge_cutoff_a))
        self._max = self._volts("t.max_v", cell.charge_voltage_v)
        self._rest_prepare = self._duration("t.rest_prepare", 3600)
        self._table = HppcTable(cell, t, new_hppc(cell))
        self._layout.addWidget(self._table)

    def build(self) -> Program:
        steps = (
            ChargeStep(self._prepare.setting, self._max.value(), self._cutoff.setting),
            RestStep(self._rest_prepare.seconds),
            self._table.step,
        )
        return Program(steps, self._cell.capacity_ah)


class ProfileForm(TemplateForm):
    key = "profile"

    def __init__(self, cell: CellProfile, t: Texts) -> None:
        super().__init__(cell, t)
        self._editor = PulseEditor(t, cell, new_pulse(cell))
        self._layout.addWidget(self._editor)

    @property
    def program_name(self) -> str:
        return self._editor.step.name

    def load(self, path: Path) -> None:
        self._editor.load(path)

    def build(self) -> Program:
        step = self._editor.step
        if step.profile is None:
            raise ValueError(self._t("p.need_file"))
        if not step.complete:
            raise ValueError(self._t("p.need_meaning"))
        return Program((step,), self._cell.capacity_ah)

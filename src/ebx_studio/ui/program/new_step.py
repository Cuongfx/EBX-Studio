"""A step of each kind with values that suit the cell."""

from ebx_studio.core.c_rate import Amps, CRate
from ebx_studio.core.cell_profile import CellProfile
from ebx_studio.core.program import ChargeStep, DischargeStep, LoopStep, RestStep, Step
from ebx_studio.ui.program.hppc_table import new_hppc
from ebx_studio.ui.program.ocv_editor import new_ocv
from ebx_studio.ui.program.pulse_editor import new_pulse

KINDS = ("charge", "discharge", "rest", "loop", "pulse", "ocv", "hppc")


def new_step(kind: str, cell: CellProfile) -> Step:
    match kind:
        case "charge":
            return ChargeStep(CRate(0.5), cell.charge_voltage_v, Amps(cell.charge_cutoff_a))
        case "discharge":
            return DischargeStep(CRate(0.5), cell.discharge_voltage_v)
        case "rest":
            return RestStep(600)
        case "pulse":
            return new_pulse(cell)
        case "ocv":
            return new_ocv(cell)
        case "hppc":
            return new_hppc(cell)
        case _:
            return LoopStep(0, 2)

"""What the user knows about a kind of cell."""

from dataclasses import dataclass

from ebx_studio.core.program import ChargeStep, DischargeStep, Program
from ebx_studio.core.protection import ChannelLimits


@dataclass(frozen=True)
class CellProfile:
    name: str
    capacity_ah: float
    charge_voltage_v: float
    discharge_voltage_v: float
    limits: ChannelLimits
    charge_cutoff_a: float
    not_for_cycling: bool = False  # says the datasheet about its highest currents


def find_cell(
    cells: tuple[CellProfile, ...], name: str, capacity_ah: float | None
) -> CellProfile | None:
    """The one of that name. Programs saved before the name was kept only have
    a capacity to go by."""
    if name:
        return next((cell for cell in cells if cell.name == name), None)
    return next((cell for cell in cells if cell.capacity_ah == capacity_ah), None)


def cell_of_run(
    cells: tuple[CellProfile, ...], program: Program, limits: ChannelLimits
) -> CellProfile:
    """The type a run was started with. If it was changed or deleted since, one made from what
    the run itself uses."""
    capacity_ah = program.cell_capacity_ah or 0.0
    for cell in cells:
        if cell.limits == limits and cell.capacity_ah == capacity_ah:
            return cell
    charges = [step for step in program.steps if isinstance(step, ChargeStep)]
    discharges = [step for step in program.steps if isinstance(step, DischargeStep)]
    cutoffs = [program.command_for(step).cutoff_a for step in charges if step.constant_voltage]
    return CellProfile(
        "",
        capacity_ah,
        max((step.ceiling_v for step in charges), default=limits.max_voltage_v),
        min((step.cutoff_v for step in discharges), default=limits.min_voltage_v),
        limits,
        min(cutoffs, default=round(0.02 * limits.charge_a, 3)),
    )

"""Cell types read from the datasheets in ``Bat_Spec``; see docs/CELL_SPECS.md."""

from ebx_studio.core.cell_profile import CellProfile
from ebx_studio.core.protection import ChannelLimits

# Chosen by us, not by the makers; the same margins as for the Haidi cell.
ABOVE_FULL_V = 0.05
BELOW_EMPTY_V = 0.10
TESTER_MAX_A = 10.0  # of the only model so far


def _cell(
    name: str,
    capacity_ah: float,
    charge_a: float,
    discharge_a: float,
    cutoff_a: float,
    full_v: float = 4.20,
    empty_v: float = 2.50,
    not_for_cycling: bool = False,
) -> CellProfile:
    """Currents are the highest continuous ones in the datasheet."""
    return CellProfile(
        name=name,
        capacity_ah=capacity_ah,
        charge_voltage_v=full_v,
        discharge_voltage_v=empty_v,
        limits=ChannelLimits(
            min_voltage_v=round(empty_v - BELOW_EMPTY_V, 3),
            max_voltage_v=round(full_v + ABOVE_FULL_V, 3),
            max_current_a=min(discharge_a, TESTER_MAX_A),
            max_charge_a=min(charge_a, TESTER_MAX_A),
        ),
        charge_cutoff_a=cutoff_a,
        not_for_cycling=not_for_cycling,
    )


HAIDI = _cell("Haidi HDCF26700 LFP 4.0 Ah", 4.0, 12, 12, 0.08, 3.65, 2.0, not_for_cycling=True)

CATALOG = (
    HAIDI,
    _cell("BAK N18650CP 3.25 Ah", 3.25, 3.25, 9.75, 0.032, not_for_cycling=True),
    _cell("BAK N21700CGP 4.0 Ah", 4.0, 6, 40, 0.1),
    _cell("BAK N21700CH-58E 5.75 Ah", 5.75, 5.75, 11.5, 0.058, not_for_cycling=True),
    _cell("EVE INR21700/58E 5.6 Ah", 5.6, 5.6, 16.8, 0.112, not_for_cycling=True),
    _cell("Lishen LR1865HC 3.5 Ah", 3.5, 3.5, 10.5, 0.07, not_for_cycling=True),
    _cell("Panasonic NCR18650GA 3.35 Ah", 3.35, 1.675, 8, 0.067),
    _cell("Samsung CC5493F101 5.33 Ah", 5.33, 5.33, 10.66, 0.107, not_for_cycling=True),
    _cell("Samsung INR18650-30Q 3.0 Ah", 3.0, 4, 15, 0.15),
    _cell("Samsung INR18650-35E 3.4 Ah", 3.4, 2, 8, 0.068, not_for_cycling=True),
    _cell("Samsung INR21700-40T 4.0 Ah", 4.0, 6, 35, 0.2),
    _cell("Tenpower ICR18650-22ME 2.2 Ah", 2.2, 2.2, 15, 0.044, empty_v=2.75),
    _cell("Tenpower INR18650-35HE 3.4 Ah", 3.4, 3.4, 10, 0.068, not_for_cycling=True),
    _cell("Tenpower INR21700-40TG 4.0 Ah", 4.0, 6, 35, 0.1),
)
CATALOG_VERSION = 1  # raise it when cells are added


def with_new_cells(cells: tuple[CellProfile, ...]) -> tuple[CellProfile, ...]:
    """Never changes a cell the user already has."""
    names = {cell.name for cell in cells}
    return (*cells, *(cell for cell in CATALOG if cell.name not in names))

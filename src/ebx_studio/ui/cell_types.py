"""Show, add and save the kinds of cell; used where one is chosen."""

from dataclasses import replace

from PySide6.QtWidgets import QWidget

from ebx_studio.core.cell_profile import CellProfile
from ebx_studio.core.protection import ChannelLimits
from ebx_studio.ui.context import Context
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.settings.cell_dialog import CellDialog


def save_cells(context: Context, cells: tuple[CellProfile, ...]) -> None:
    store = context.settings
    store.save(replace(store.current, cells=cells))


def add_cell(context: Context, parent: QWidget) -> CellProfile | None:
    """The user describes and names it. None if they gave up."""
    cells = context.settings.current.cells
    dialog = CellDialog(context.texts, None, cells, parent)
    if not dialog.exec():
        return None
    save_cells(context, (*cells, dialog.cell))
    return dialog.cell


def limits_text(limits: ChannelLimits, t: Texts) -> str:
    return t(
        "run.limits",
        low=limits.min_voltage_v,
        high=limits.max_voltage_v,
        charge=limits.charge_a,
        discharge=limits.discharge_a,
    )

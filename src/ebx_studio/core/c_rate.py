"""Currents given in amps or as a multiple of the cell capacity."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Amps:
    value: float


@dataclass(frozen=True)
class CRate:
    value: float


type CurrentSetting = Amps | CRate


def to_amps(setting: CurrentSetting, cell_capacity_ah: float | None) -> float:
    if isinstance(setting, Amps):
        return setting.value
    if cell_capacity_ah is None:
        raise ValueError("a C-rate needs the cell capacity")
    return setting.value * cell_capacity_ah

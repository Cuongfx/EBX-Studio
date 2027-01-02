"""What can be drawn upwards."""

from enum import Enum

import numpy as np

from ebx_studio.analysis.pieces import Piece
from ebx_studio.ui.theme import Palette


class Quantity(Enum):
    VOLTAGE = "voltage"
    CURRENT = "current"
    CAPACITY = "net_capacity"
    ENERGY = "net_energy"
    POWER = "power"


UNITS = {
    Quantity.VOLTAGE: "V",
    Quantity.CURRENT: "A",
    Quantity.CAPACITY: "Ah",
    Quantity.ENERGY: "Wh",
    Quantity.POWER: "W",
}


def color_of(quantity: Quantity, palette: Palette) -> str:
    return {
        Quantity.VOLTAGE: palette.voltage,
        Quantity.CURRENT: palette.current,
        Quantity.CAPACITY: palette.series[2],
        Quantity.ENERGY: palette.series[6],
        Quantity.POWER: palette.series[3],
    }[quantity]


def values(piece: Piece, quantity: Quantity) -> np.ndarray:
    """Ah and Wh are charged minus discharged, from 0 where the line begins."""
    curve, part = piece.curve, slice(piece.first, piece.last + 1)
    match quantity:
        case Quantity.VOLTAGE:
            return curve.samples.voltage_v[part]
        case Quantity.CURRENT:
            return curve.samples.current_a[part]
        case Quantity.POWER:
            return curve.samples.voltage_v[part] * curve.samples.current_a[part]
        case Quantity.CAPACITY:
            net = curve.charged_ah[part] - curve.discharged_ah[part]
        case Quantity.ENERGY:
            net = curve.charged_wh[part] - curve.discharged_wh[part]
    return net - net[0]


def written(value: float, quantity: Quantity) -> str:
    sign = "" if quantity is Quantity.VOLTAGE else "+"
    return f"{value:{sign}.3f} {UNITS[quantity]}"

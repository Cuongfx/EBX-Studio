"""One colour for each kind of step. The name always stands beside it, since
seven colours cannot all be told apart by everyone."""

from PySide6.QtGui import QColor, QIcon, QPixmap

from ebx_studio.core.blocks import HppcStep, OcvStep, PulseStep
from ebx_studio.core.program import ChargeStep, DischargeStep, LoopStep, RestStep, Step
from ebx_studio.ui.theme import Palette

_KEYS = {
    ChargeStep: "charge",
    DischargeStep: "discharge",
    RestStep: "rest",
    LoopStep: "loop",
    PulseStep: "pulse",
    OcvStep: "ocv",
    HppcStep: "hppc",
}


def step_kind(step: Step) -> str:
    return _KEYS[type(step)]


def step_color(step: Step, palette: Palette) -> str:
    return getattr(palette, step_kind(step))


def tint(color: str, strength: float = 0.13) -> QColor:
    """The colour as a light wash over whatever is behind it."""
    result = QColor(color)
    result.setAlphaF(strength)
    return result


def add_button_style(kind: str, palette: Palette) -> str:
    """Pastel: a pale fill without a hard border; it deepens under the mouse."""
    color = getattr(palette, kind)

    def wash(strength: float) -> str:
        return tint(color, strength).name(QColor.NameFormat.HexArgb)

    return (
        f"QPushButton {{ color: {color}; background: {wash(0.12)};"
        f" border: 1px solid {wash(0.18)}; font-weight: 600; }}"
        f"QPushButton:hover {{ background: {wash(0.22)}; border-color: {wash(0.35)}; }}"
        f"QPushButton:focus {{ border-color: {color}; }}"
        f"QPushButton:pressed {{ background: {wash(0.32)}; }}"
    )


def swatch(step: Step, palette: Palette) -> QIcon:
    pixmap = QPixmap(12, 12)
    pixmap.fill(QColor(step_color(step, palette)))
    return QIcon(pixmap)

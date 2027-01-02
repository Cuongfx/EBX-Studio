"""Colours and the style sheet, light and dark."""

from dataclasses import dataclass
from pathlib import Path

ASSETS = Path(__file__).parent / "assets"

NUMBER_FONT = "Bahnschrift"  # DIN-like, reads like an instrument
TEXT_FONT = "Segoe UI"


@dataclass(frozen=True)
class Palette:
    window: str
    surface: str
    sunken: str
    line: str
    ink: str
    muted: str
    action: str
    action_ink: str
    # Series and states come from a colour-blind-checked set.
    voltage: str
    current: str
    series: tuple[str, ...]  # runs that are compared; the order keeps neighbours apart
    # Channel states, chosen by the user; each also has a symbol and a word.
    ready: str
    charge: str
    discharge: str
    # Kinds of step; charge and discharge are as above.
    rest: str
    loop: str
    pulse: str
    ocv: str
    hppc: str
    alert: str  # a fault: a filled badge, so that it is not taken for a discharge
    alert_ink: str
    danger: str  # stop buttons and error messages
    arrow: str  # an image, since a style sheet cannot colour the built-in one


LIGHT = Palette(
    window="#eef1f4",
    surface="#ffffff",
    sunken="#f5f7f9",
    line="#d8dee4",
    ink="#17202a",
    muted="#5b6875",
    action="#1b64be",
    action_ink="#ffffff",
    voltage="#257de0",
    current="#f47230",
    series=(
        *("#257de0", "#f47230", "#00b894", "#f2a600"),
        *("#ee7fac", "#008a17", "#6a4ce2", "#ec4647"),
    ),
    ready="#1b64be",
    charge="#008a17",
    discharge="#c92f35",
    rest="#946200",
    loop="#7a45d6",
    pulse="#b5179e",
    ocv="#1b64be",
    hppc="#00798a",
    alert="#f2a600",
    alert_ink="#17202a",
    danger="#c92f35",
    arrow="arrow-light.svg",
)
DARK = Palette(
    window="#11161b",
    surface="#1a2128",
    sunken="#141a20",
    line="#2f3a44",
    ink="#e9eef2",
    muted="#9aa7b3",
    action="#338ced",
    action_ink="#0b1117",
    voltage="#338ced",
    current="#e76624",
    series=(
        *("#338ced", "#e76624", "#00a888", "#d28e05"),
        *("#e24d8b", "#0aac23", "#9887ef", "#eb6263"),
    ),
    ready="#338ced",
    charge="#0aac23",
    discharge="#eb6263",
    rest="#e0a21b",
    loop="#a98bf5",
    pulse="#f07cc4",
    ocv="#4a9bf5",
    hppc="#2cc0c6",
    alert="#f2a600",
    alert_ink="#17202a",
    danger="#eb6263",
    arrow="arrow-dark.svg",
)


def style_sheet(p: Palette) -> str:
    return f"""
* {{ font-family: "{TEXT_FONT}"; font-size: 13px; color: {p.ink}; }}
QMainWindow, QDialog, #page {{ background: {p.window}; }}
QToolTip {{ background: {p.surface}; border: 1px solid {p.line}; padding: 4px; }}
#rail {{ background: {p.surface}; border-right: 1px solid {p.line}; }}
#brand {{ font-family: "{NUMBER_FONT}"; font-size: 19px; }}
#rail #nav {{ text-align: left; border: none; background: transparent;
    border-radius: 6px; padding: 9px 12px; color: {p.muted}; }}
#rail #nav:hover {{ background: {p.sunken}; }}
#rail #nav:checked {{ background: {p.sunken}; color: {p.ink}; font-weight: 600; }}
#title {{ font-size: 20px; font-weight: 600; }}
#section {{ font-size: 14px; font-weight: 600; }}
#muted {{ color: {p.muted}; }}
#problem {{ color: {p.danger}; }}
#panel, #card {{ background: {p.surface}; border: 1px solid {p.line}; border-radius: 8px; }}
#card:hover {{ border-color: {p.muted}; }}
#card[state="fault"] {{ border: 2px solid {p.alert}; }}
#card[selected="true"] {{ border: 2px solid {p.action}; background: {p.sunken}; }}
#banner {{ background: {p.surface}; border: 1px solid {p.alert}; border-radius: 8px; }}
#number {{ font-family: "{NUMBER_FONT}"; font-size: 30px; }}
#cardNumber {{ font-family: "{NUMBER_FONT}"; font-size: 25px; }}
QPushButton {{ background: {p.surface}; border: 1px solid {p.line}; border-radius: 6px;
    padding: 6px 14px; }}
QPushButton:hover {{ border-color: {p.muted}; }}
QPushButton:focus {{ border: 1px solid {p.action}; }}
QPushButton:disabled {{ color: {p.muted}; background: {p.sunken}; }}
QPushButton#primary {{ background: {p.action}; color: {p.action_ink}; border-color: {p.action};
    font-weight: 600; }}
QPushButton#primary:disabled {{ background: {p.sunken}; color: {p.muted};
    border-color: {p.line}; }}
QPushButton#tool {{ padding: 6px 10px; }}
QPushButton#tool:checked {{ background: {p.action}; color: {p.action_ink};
    border-color: {p.action}; }}
QPushButton#danger {{ color: {p.danger}; border-color: {p.danger}; font-weight: 600; }}
QLineEdit, QComboBox, QDoubleSpinBox, QSpinBox {{ background: {p.surface};
    border: 1px solid {p.line}; border-radius: 6px; padding: 5px 8px; min-height: 18px;
    selection-background-color: {p.action}; selection-color: {p.action_ink}; }}
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus {{
    border-color: {p.action}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ image: url({(ASSETS / p.arrow).as_posix()}); width: 12px; }}
QComboBox QAbstractItemView {{ background: {p.surface}; border: 1px solid {p.line};
    selection-background-color: {p.action}; selection-color: {p.action_ink}; }}
QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid {p.muted};
  border-radius: 3px; background: {p.surface}; }}
QCheckBox::indicator:checked {{ background: {p.action}; border-color: {p.action};
  image: url({(ASSETS / "check.svg").as_posix()}); }}
QCheckBox::indicator:disabled {{ border-color: {p.line}; background: {p.sunken}; }}
QCheckBox:disabled {{ color: {p.muted}; }}
QMenu {{ background: {p.surface}; border: 1px solid {p.line}; padding: 5px; }}
QMenu::item {{ padding: 7px 28px 7px 14px; border-radius: 4px; }}
QMenu::item:selected {{ background: {p.action}; color: {p.action_ink}; }}
QMenu::item:disabled {{ color: {p.muted}; background: transparent; }}
QMenu::separator {{ height: 1px; background: {p.line}; margin: 5px 8px; }}
QListWidget, QTableWidget, QTreeWidget {{ background: {p.surface}; border: 1px solid {p.line};
    border-radius: 8px; gridline-color: {p.line}; outline: none;
    alternate-background-color: {p.sunken}; }}
QListWidget::item {{ padding: 8px 10px; border-bottom: 1px solid {p.line}; }}
QListWidget::item:disabled {{ color: {p.muted}; }}
QTreeWidget::item {{ padding: 5px 2px; }}
QTreeWidget::indicator {{ width: 13px; height: 13px; border: 1px solid {p.muted};
  border-radius: 3px; background: {p.surface}; }}
QTreeWidget::indicator:checked {{ background: {p.action}; border-color: {p.action};
  image: url({(ASSETS / "check.svg").as_posix()}); }}
QListWidget::item:selected, QTableWidget::item:selected, QTreeWidget::item:selected {{
    background: {p.sunken}; color: {p.ink}; }}
QListWidget::item:selected {{ border-left: 3px solid {p.action}; }}
QTableWidget::item {{ padding: 4px 8px; }}
QHeaderView::section {{ background: {p.sunken}; color: {p.muted}; border: none;
    border-bottom: 1px solid {p.line}; padding: 6px 8px; }}
QTableCornerButton::section {{ background: {p.sunken}; border: none; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: {p.line}; border-radius: 5px; min-height: 30px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {p.line}; border-radius: 5px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QSplitter::handle {{ background: transparent; }}
QStatusBar {{ background: {p.surface}; border-top: 1px solid {p.line}; }}
"""

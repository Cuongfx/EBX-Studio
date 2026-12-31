"""Small building blocks shared by all screens."""

from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QValidator, QWheelEvent
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QMessageBox,
    QPushButton,
    QWidget,
)

from ebx_studio.app.worker import POLL_PERIOD_S
from ebx_studio.core.c_rate import Amps, CRate, CurrentSetting
from ebx_studio.ui.i18n.texts import Texts


def label(text: str = "", style: str = "", wrap: bool = False) -> QLabel:
    """``style`` is an object name known to the style sheet."""
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setObjectName(style)
    widget.setWordWrap(wrap)
    return widget


def button(
    text: str, on_click: Callable[[], object], style: str = "", tip: str = ""
) -> QPushButton:
    widget = QPushButton(text)
    widget.setToolTip(tip)
    widget.setObjectName(style)
    widget.clicked.connect(lambda: on_click())
    return widget


def panel(layout: QLayout) -> QFrame:
    frame = QFrame()
    frame.setObjectName("panel")
    layout.setContentsMargins(16, 14, 16, 14)
    frame.setLayout(layout)
    return frame


def row(*items: QWidget | None) -> QHBoxLayout:
    """None is a stretch."""
    layout = QHBoxLayout()
    layout.setSpacing(8)
    for item in items:
        if item is None:
            layout.addStretch()
        else:
            layout.addWidget(item)
    return layout


def clear(layout: QLayout) -> None:
    while item := layout.takeAt(0):
        if widget := item.widget():
            widget.hide()
            widget.deleteLater()
        elif inner := item.layout():
            clear(inner)


def ask(
    parent: QWidget,
    t: Texts,
    text: str,
    yes: str,
    title: str = "EBX Studio",
    careful: bool = False,
    no: str = "",
) -> bool:
    """``careful`` is for what cannot be undone: Enter then means no."""
    box = QMessageBox(QMessageBox.Icon.Question, title, text, parent=parent)
    accept = box.addButton(yes, QMessageBox.ButtonRole.AcceptRole)
    cancel = box.addButton(no or t("cancel"), QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(cancel if careful else accept)
    box.exec()
    return box.clickedButton() is accept


def ask_to_save(parent: QWidget, t: Texts, text: str) -> bool | None:
    """True to save first, False to go on without, None to stay."""
    box = QMessageBox(QMessageBox.Icon.Question, "EBX Studio", text, parent=parent)
    save = box.addButton(t("save"), QMessageBox.ButtonRole.AcceptRole)
    leave = box.addButton(t("dont_save"), QMessageBox.ButtonRole.DestructiveRole)
    box.addButton(t("cancel"), QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(save)
    box.exec()
    return {save: True, leave: False}.get(box.clickedButton())


def tell(parent: QWidget | None, t: Texts, text: str, warning: bool = False) -> None:
    icon = QMessageBox.Icon.Warning if warning else QMessageBox.Icon.Information
    box = QMessageBox(icon, "EBX Studio", text, parent=parent)
    box.addButton(t("ok"), QMessageBox.ButtonRole.AcceptRole)
    box.exec()


class Choice(QComboBox):
    """The wheel scrolls the page, never the value."""

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        event.ignore()


class NumberBox(QDoubleSpinBox):
    """A comma is read as a decimal point; Qt would skip it and make 0,5 into 5."""

    def __init__(
        self, value: float, unit: str = "", decimals: int = 2, low: float = 0, high: float = 1e6
    ) -> None:
        super().__init__()
        self.setDecimals(decimals)
        self.setRange(low, high)
        self.setSuffix(f" {unit}" if unit else "")
        self.setSingleStep(1 if decimals == 0 else 0.1)
        self.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.setKeyboardTracking(False)
        self.setMinimumWidth(84)
        self.setValue(value)

    def validate(self, text: str, position: int) -> object:
        if "," in text and self.decimals() == 0:
            return QValidator.State.Invalid, text, position
        return super().validate(text.replace(",", "."), position)

    def valueFromText(self, text: str) -> float:  # noqa: N802
        return super().valueFromText(text.replace(",", "."))

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        event.ignore()


def take_typed_number() -> None:
    """A number counts once its box is left. A shortcut does not leave the box, so
    call this first; otherwise the old number would be used while the new one shows."""
    widget = QApplication.focusWidget()
    if widget is not None and isinstance(widget.parent(), NumberBox):
        widget = widget.parent()
    if isinstance(widget, NumberBox):
        widget.interpretText()


class SampleBox(NumberBox):
    """How often to save a reading. At the fastest, None: every reading is saved."""

    def __init__(self, every_s: float | None) -> None:
        super().__init__(every_s or POLL_PERIOD_S, "s", 1, low=POLL_PERIOD_S, high=86_400)
        self.setSingleStep(POLL_PERIOD_S)

    @property
    def every_s(self) -> float | None:
        return self.value() if self.value() > POLL_PERIOD_S else None


class _ValueWithUnit(QWidget):
    changed = Signal()

    def __init__(self, value: float, decimals: int, units: list[str], unit: int) -> None:
        super().__init__()
        self.number = NumberBox(value, decimals=decimals)
        self.unit = Choice()
        self.unit.addItems(units)
        self.unit.setCurrentIndex(unit)
        self.unit.setFixedWidth(68)
        layout = row(self.number, self.unit)
        layout.setContentsMargins(0, 0, 0, 0)
        self.setLayout(layout)
        self.number.valueChanged.connect(self.changed)
        self.unit.currentIndexChanged.connect(self.changed)


class CurrentBox(_ValueWithUnit):
    """A current in amperes or as a C-rate."""

    _KINDS = (Amps, CRate)

    def __init__(self, setting: CurrentSetting) -> None:
        super().__init__(setting.value, 3, ["A", "C"], self._KINDS.index(type(setting)))

    @property
    def setting(self) -> CurrentSetting:
        return self._KINDS[self.unit.currentIndex()](self.number.value())


class DurationBox(_ValueWithUnit):
    _SECONDS = (1, 60, 3600)

    def __init__(self, seconds: float) -> None:
        # The largest unit that shows the time without rounding it.
        unit = 0
        if seconds:
            unit = max(i for i, s in enumerate(self._SECONDS) if i == 0 or seconds % s == 0)
        super().__init__(seconds / self._SECONDS[unit], 2, ["s", "min", "h"], unit)

    @property
    def seconds(self) -> float:
        return self.number.value() * self._SECONDS[self.unit.currentIndex()]

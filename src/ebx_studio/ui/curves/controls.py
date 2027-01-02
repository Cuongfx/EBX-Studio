"""The two rows of buttons and choices above the charts."""

from PySide6.QtCore import Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QButtonGroup, QCheckBox, QPushButton, QVBoxLayout, QWidget

from ebx_studio.analysis.pieces import Axis, Show
from ebx_studio.ui.curves.quantities import UNITS, Quantity
from ebx_studio.ui.curves.selection import Compare, CycleKey, cycle_name
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.widgets import Choice, button, row


def _nothing() -> None:
    """The window connects the buttons."""


class Controls(QWidget):
    chosen = Signal()  # another run, comparison, axis, kind of step or cycle
    quantities_changed = Signal()

    def __init__(self, t: Texts, parent: QWidget) -> None:
        super().__init__(parent)
        self._t = t
        self.box = self._tool("curves.box", checkable=True)
        self.pan = self._tool("curves.pan", checkable=True)
        self.box.setChecked(True)
        tools = QButtonGroup(self)
        tools.addButton(self.box)
        tools.addButton(self.pan)
        self.markers = self._tool("curves.markers", checkable=True)
        self.back = button("↶", _nothing, "tool", t("curves.back"))
        self.forward = button("↷", _nothing, "tool", t("curves.forward"))
        self.all = button(t("chart.all"), _nothing, "tool")
        self.live = self._tool("curves.live", checkable=True)
        self.picture = self._tool("curves.save_picture")
        self.points = self._tool("curves.save_csv")
        for keys, widget in (
            (QKeySequence.StandardKey.Undo, self.back),
            (QKeySequence.StandardKey.Redo, self.forward),
        ):
            QShortcut(QKeySequence(keys), parent).activated.connect(widget.click)

        self.run = Choice()
        self.run.setMinimumWidth(240)
        self.compare = self._choice("curves.compare", Compare)
        self.axis = self._choice("curves.axis", Axis)
        self.steps = self._choice("curves.show", Show)
        self.cycle = Choice()
        self._cycles: list[CycleKey] = []
        self.show_cycles([])
        for choice in (self.run, self.compare, self.axis, self.steps, self.cycle):
            choice.currentIndexChanged.connect(self.chosen)
        self._boxes = {q: QCheckBox(f"{self._short(q)} ({UNITS[q]})") for q in Quantity}
        for quantity, box in self._boxes.items():
            box.setToolTip(t(quantity.value))
            box.setChecked(quantity in (Quantity.VOLTAGE, Quantity.CURRENT))
            box.toggled.connect(self._quantity_toggled)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(
            row(self.box, self.pan, self.markers, self.back, self.forward, self.all, self.live,
                None, self.picture, self.points)
        )  # fmt: skip
        layout.addLayout(
            row(self.run, self.compare, self.axis, self.steps, self.cycle, None,
                *self._boxes.values())
        )  # fmt: skip

    @property
    def quantities(self) -> tuple[Quantity, ...]:
        return tuple(q for q, box in self._boxes.items() if box.isChecked())

    def show_cycles(self, cycles: list[CycleKey]) -> None:
        """Called again as a test goes on; the choice stays."""
        if cycles == self._cycles and self.cycle.count():
            return
        chosen, self._cycles = self.cycle.currentData(), cycles
        self.cycle.blockSignals(True)
        self.cycle.clear()
        self.cycle.addItem(self._t("curves.all_cycles"), None)
        for cycle in cycles:
            self.cycle.addItem(cycle_name(cycle, self._t), cycle)
        self.cycle.setCurrentIndex(cycles.index(chosen) + 1 if chosen in cycles else 0)
        self.cycle.blockSignals(False)

    def _short(self, quantity: Quantity) -> str:
        names = {Quantity.CAPACITY: "capacity", Quantity.ENERGY: "energy"}
        return self._t(names.get(quantity, quantity.value))

    def _quantity_toggled(self) -> None:
        """One is always left."""
        if self.quantities:
            self.quantities_changed.emit()
        else:
            self.sender().setChecked(True)

    def _tool(self, key: str, checkable: bool = False) -> QPushButton:
        widget = button(self._t(key), _nothing, "tool", self._t(f"{key}.tip"))
        widget.setCheckable(checkable)
        return widget

    def _choice(self, key: str, kinds: type) -> Choice:
        choice = Choice()
        for kind in kinds:
            choice.addItem(self._t(f"{key}.{kind.value}"), kind)
        return choice

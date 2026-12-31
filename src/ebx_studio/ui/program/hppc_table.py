"""The HPPC table: every pulse and every SOC step is a row of its own."""

from collections.abc import Callable
from dataclasses import replace

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ebx_studio.core.blocks import HppcStep, Level, Pulse, SocStep
from ebx_studio.core.c_rate import Amps, CRate
from ebx_studio.core.cell_profile import CellProfile
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.widgets import Choice, CurrentBox, NumberBox, button, label, row

_COLUMNS = ("t.level", "t.kind", "t.i", "t.v", "t.pulse_time", "t.pulse_rest")


# Starting values taken from the user's sample file, except the current.
_LEVELS = 10
_PULSE_S = 10
_PULSE_REST_S = 360
_SOC_S = 360
_SOC_REST_S = 3600


def new_hppc(cell: CellProfile) -> HppcStep:
    low, high = cell.discharge_voltage_v, cell.charge_voltage_v
    most_a = cell.limits.charge_a
    charge = CRate(1) if cell.capacity_ah <= most_a else Amps(most_a)
    pulses = (
        Pulse(False, CRate(1), low, _PULSE_S, _PULSE_REST_S),
        Pulse(True, charge, high, _PULSE_S, _PULSE_REST_S),
    )
    return HppcStep((Level(pulses, SocStep(CRate(1), low, _SOC_S, _SOC_REST_S)),) * _LEVELS)


class HppcTable(QWidget):
    changed = Signal(object)

    def __init__(self, cell: CellProfile, t: Texts, step: HppcStep) -> None:
        super().__init__()
        self._cell = cell
        self._t = t
        self._sampling = step.sample_every_s
        # The rows of each level: its pulses, then the step that lowers the SOC.
        self._levels: list[list[Pulse | SocStep]] = [
            [*level.pulses, level.soc_step] for level in step.levels
        ]
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._count = NumberBox(len(step.levels), decimals=0, low=1, high=100)
        self._count.valueChanged.connect(self._resize)
        self._layout.addLayout(row(label(t("t.levels")), self._count, None))

        self._table = QTableWidget(0, len(_COLUMNS))
        self._table.setHorizontalHeaderLabels([t(text) for text in _COLUMNS])
        self._table.verticalHeader().hide()
        self._table.verticalHeader().setDefaultSectionSize(40)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setTabKeyNavigation(False)  # Tab goes from box to box, not cell to cell
        self._table.setMinimumHeight(200)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        header.resizeSection(2, 172)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        header.resizeSection(1, 116)
        self._table.setMinimumWidth(610)
        self._layout.addWidget(self._table)
        self._layout.addLayout(
            row(
                button(t("t.add_pulse"), self._add_pulse),
                button(t("t.remove_pulse"), self._remove_pulse),
                button(t("t.copy_first"), self._copy_first),
                None,
            )
        )
        self._rebuild()

    @property
    def step(self) -> HppcStep:
        levels = tuple(Level(tuple(rows[:-1]), rows[-1]) for rows in self._levels)
        return HppcStep(levels, self._sampling)

    def _edited(self) -> None:
        self.changed.emit(self.step)

    def _places(self) -> list[tuple[int, int]]:
        """Level and position within it, for each table row."""
        return [(n, p) for n, rows in enumerate(self._levels) for p in range(len(rows))]

    def _rebuild(self, selected: tuple[int, int] | None = None) -> None:
        places = self._places()
        self._table.setRowCount(0)
        self._table.setRowCount(len(places))
        for number, (level, position) in enumerate(places):
            self._fill_row(number, level, position)
        if selected in places:
            self._table.selectRow(places.index(selected))

    def _fill_row(self, number: int, level: int, position: int) -> None:
        item = self._levels[level][position]

        def update(**values: object) -> None:
            self._levels[level][position] = replace(self._levels[level][position], **values)
            self._edited()

        self._table.setItem(number, 0, QTableWidgetItem(str(level + 1) if position == 0 else ""))
        current = CurrentBox(item.current)
        current.changed.connect(lambda: update(current=current.setting))
        volts = NumberBox(item.voltage_limit_v, "", 3)
        volts.valueChanged.connect(lambda value: update(voltage_limit_v=value))
        length = NumberBox(item.duration_s, "", 1)
        length.valueChanged.connect(lambda value: update(duration_s=value))
        rest = NumberBox(item.rest_after_s, "", 1)
        rest.valueChanged.connect(lambda value: update(rest_after_s=value))
        if isinstance(item, Pulse):

            def set_kind(charging: bool) -> None:
                update(charging=charging)
                cell = self._cell
                volts.setValue(cell.charge_voltage_v if charging else cell.discharge_voltage_v)

            self._table.setCellWidget(number, 1, self._kind_choice(item.charging, set_kind))
        else:
            self._table.setItem(number, 1, QTableWidgetItem(self._t("t.soc_step")))
        for column, widget in enumerate((current, volts, length, rest), 2):
            self._table.setCellWidget(number, column, widget)

    def _kind_choice(self, charging: bool, on_pick: Callable[[bool], None]) -> Choice:
        kind = Choice()
        kind.addItems([self._t("step.discharge"), self._t("step.charge")])
        kind.setCurrentIndex(int(charging))
        kind.activated.connect(lambda chosen: on_pick(bool(chosen)))
        return kind

    def _selected(self) -> tuple[int, int]:
        """Without a selection, the last pulse of the first level."""
        number = self._table.currentRow()
        return self._places()[number] if number >= 0 else (0, len(self._levels[0]) - 2)

    def _add_pulse(self) -> None:
        """Copies the selected pulse; on an SOC step, the pulse before it."""
        level, position = self._selected()
        rows = self._levels[level]
        source = min(position, len(rows) - 2)
        rows.insert(source + 1, rows[source])
        self._rebuild((level, source + 1))
        self._edited()

    def _remove_pulse(self) -> None:
        level, position = self._selected()
        rows = self._levels[level]
        if isinstance(rows[position], Pulse) and len(rows) > 2:  # every level needs a pulse
            del rows[position]
            self._rebuild((level, max(0, position - 1)))
            self._edited()

    def _copy_first(self) -> None:
        self._levels = [list(self._levels[0]) for _ in self._levels]
        self._rebuild()
        self._edited()

    def _resize(self, count: float) -> None:
        wanted = int(count)
        del self._levels[wanted:]
        while len(self._levels) < wanted:
            self._levels.append(list(self._levels[-1]))
        self._rebuild()
        self._edited()

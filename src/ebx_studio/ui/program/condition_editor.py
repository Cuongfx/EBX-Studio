"""Edit the conditions that end a step early, as readable sentences."""

from dataclasses import replace

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

from ebx_studio.core.conditions import Comparison, Criterion, EndCondition, Quantity
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.widgets import Choice, NumberBox, button, clear, label, row

_SIGNS = {Comparison.AT_LEAST: "≥", Comparison.AT_MOST: "≤"}
_NEW = Criterion(Quantity.ELAPSED_S, Comparison.AT_LEAST, 60)


class GotoChoice(Choice):
    """Where to continue: the next step, a later one, or the end."""

    picked = Signal(object)

    def __init__(self, t: Texts, index: int, step_count: int, goto: int | None) -> None:
        super().__init__()
        self.addItem(t("step.next"), None)
        for target in range(index + 2, step_count):
            self.addItem(t("step.goto", n=target + 1), target)
        self.addItem(t("step.end"), step_count)
        if goto is not None and goto != index + 1:
            self.setCurrentIndex(max(0, self.findData(goto)))
        self.activated.connect(lambda _: self.picked.emit(self.currentData()))


class ConditionEditor(QWidget):
    changed = Signal(object)

    def __init__(self, t: Texts) -> None:
        super().__init__()
        self._t = t
        self._conditions: list[EndCondition] = []
        self._index = 0
        self._step_count = 0
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(8)

    def show_conditions(
        self, conditions: tuple[EndCondition, ...], index: int, step_count: int
    ) -> None:
        self._conditions = list(conditions)
        self._index, self._step_count = index, step_count
        self._rebuild()

    def _rebuild(self) -> None:
        clear(self._layout)
        for number, condition in enumerate(self._conditions):
            for place in range(len(condition.criteria)):
                self._layout.addLayout(self._criterion_row(number, place))
            goto = GotoChoice(self._t, self._index, self._step_count, condition.goto)
            goto.picked.connect(lambda target, number=number: self._set_goto(number, target))
            more = button(f"+ {self._t('step.and')}", lambda number=number: self._add(number))
            self._layout.addLayout(row(label("→", "muted"), goto, more, None))
        self._layout.addLayout(row(button(self._t("step.add_condition"), self._new), None))

    def _criterion_row(self, number: int, place: int) -> object:
        criterion = self._conditions[number].criteria[place]
        quantity = Choice()
        for item in Quantity:
            quantity.addItem(self._t(f"q.{item.value}"), item)
        quantity.setCurrentIndex(quantity.findData(criterion.quantity))
        sign = Choice()
        for item, text in _SIGNS.items():
            sign.addItem(text, item)
        sign.setCurrentIndex(sign.findData(criterion.comparison))
        sign.setFixedWidth(56)
        value = NumberBox(criterion.value, decimals=3)

        def read() -> None:
            updated = Criterion(quantity.currentData(), sign.currentData(), value.value())
            self._replace(number, place, updated)

        quantity.activated.connect(lambda _: read())
        sign.activated.connect(lambda _: read())
        value.valueChanged.connect(lambda _: read())
        word = label(self._t("step.when" if place == 0 else "step.and"))
        word.setFixedWidth(34)
        remove = button("✕", lambda: self._remove(number, place))
        remove.setFixedWidth(44)
        remove.setToolTip(self._t("delete"))
        return row(word, quantity, sign, value, remove)

    def _replace(self, number: int, place: int, criterion: Criterion) -> None:
        condition = self._conditions[number]
        criteria = (*condition.criteria[:place], criterion, *condition.criteria[place + 1 :])
        self._conditions[number] = replace(condition, criteria=criteria)
        self._announce()

    def _set_goto(self, number: int, goto: int | None) -> None:
        self._conditions[number] = replace(self._conditions[number], goto=goto)
        self._announce()

    def _add(self, number: int) -> None:
        condition = self._conditions[number]
        self._conditions[number] = replace(condition, criteria=(*condition.criteria, _NEW))
        self._rebuild()
        self._announce()

    def _new(self) -> None:
        self._conditions.append(EndCondition((_NEW,)))
        self._rebuild()
        self._announce()

    def _remove(self, number: int, place: int) -> None:
        condition = self._conditions[number]
        criteria = (*condition.criteria[:place], *condition.criteria[place + 1 :])
        if criteria:
            self._conditions[number] = replace(condition, criteria=criteria)
        else:
            del self._conditions[number]
        self._rebuild()
        self._announce()

    def _announce(self) -> None:
        self.changed.emit(tuple(self._conditions))

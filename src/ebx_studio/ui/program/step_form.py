"""Edit one step."""

from collections.abc import Callable
from dataclasses import replace

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFormLayout, QScrollArea, QVBoxLayout, QWidget

from ebx_studio.core.blocks import Block, HppcStep, OcvStep, PulseStep
from ebx_studio.core.cell_profile import CellProfile
from ebx_studio.core.program import ActiveStep, ChargeStep, LoopStep, RestStep, Step
from ebx_studio.ui.describe import step_name
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.program.condition_editor import ConditionEditor, GotoChoice
from ebx_studio.ui.program.hppc_table import HppcTable
from ebx_studio.ui.program.ocv_editor import OcvEditor
from ebx_studio.ui.program.pulse_editor import PulseEditor
from ebx_studio.ui.widgets import (
    Choice,
    CurrentBox,
    DurationBox,
    NumberBox,
    SampleBox,
    button,
    label,
    row,
)


class StepForm(QScrollArea):
    changed = Signal(object)
    sample_all_requested = Signal(object)  # seconds, or None for every reading

    def __init__(self, t: Texts) -> None:
        super().__init__()
        self._t = t
        self._step: Step | None = None
        self.setWidgetResizable(True)

    def show_step(self, step: Step | None, index: int, step_count: int, cell: CellProfile) -> None:
        self._step = step
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 8, 0)
        layout.setSpacing(12)
        if step is None:
            layout.addWidget(label(self._t("step.pick"), "muted"))
        else:
            layout.addWidget(label(f"{index + 1}. {step_name(step, self._t)}", "section"))
            form = QFormLayout()
            form.setSpacing(10)
            layout.addLayout(form)
            match step:
                case RestStep():
                    self._add_rest(form, step)
                    self._add_sampling(form, step)
                case LoopStep():
                    self._add_loop(form, step, index)
                case OcvStep() | HppcStep() | PulseStep():
                    self._add_sampling(form, step)
                    layout.addWidget(self._editor(step, cell), int(isinstance(step, HppcStep)))
                case _:
                    self._add_active(form, step, index, step_count)
                    self._add_sampling(form, step)
                    layout.addWidget(label(self._t("step.end_when"), "section"))
                    conditions = ConditionEditor(self._t)
                    conditions.show_conditions(step.end_when, index, step_count)
                    conditions.changed.connect(lambda items: self._update(end_when=items))
                    layout.addWidget(conditions)
        if not isinstance(step, HppcStep):  # its table takes all the room there is
            layout.addStretch()
        self.setWidget(content)

    def _add_rest(self, form: QFormLayout, step: RestStep) -> None:
        box = DurationBox(step.duration_s)
        self._add(form, "step.duration", box, lambda: {"duration_s": box.seconds})

    def _editor(self, step: Block, cell: CellProfile) -> QWidget:
        match step:
            case OcvStep():
                editor = OcvEditor(self._t, step)
            case HppcStep():
                editor = HppcTable(cell, self._t, step)
            case PulseStep():
                editor = PulseEditor(self._t, cell, step)
        editor.changed.connect(self._block_changed)
        return editor

    def _block_changed(self, step: Block) -> None:
        # The editor does not see changes of the sampling time.
        self._step = replace(step, sample_every_s=self._step.sample_every_s)
        self.changed.emit(self._step)

    def _add_sampling(self, form: QFormLayout, step: ActiveStep | RestStep | Block) -> None:
        box = SampleBox(step.sample_every_s)
        box.setToolTip(self._t("step.sample.help"))
        box.valueChanged.connect(lambda _: self._update(sample_every_s=box.every_s))
        everywhere = button(
            self._t("step.sample.all"), lambda: self.sample_all_requested.emit(box.every_s)
        )
        form.addRow(self._t("step.sample"), row(box, everywhere, None))

    def _add_loop(self, form: QFormLayout, step: LoopStep, index: int) -> None:
        back = Choice()
        back.addItems([str(number + 1) for number in range(index)])
        back.setCurrentIndex(step.back_to)
        back.activated.connect(lambda chosen: self._update(back_to=chosen))
        form.addRow(self._t("step.back_to"), back)
        count = NumberBox(step.count, decimals=0, low=1, high=100_000)
        count.valueChanged.connect(lambda value: self._update(count=int(value)))
        form.addRow(self._t("step.count"), count)

    def _add_active(self, form: QFormLayout, step: ActiveStep, index: int, count: int) -> None:
        current = CurrentBox(step.current)
        self._add(form, "step.current", current, lambda: {"current": current.setting})
        if isinstance(step, ChargeStep):
            mode = Choice()
            mode.addItems([self._t("mode.cc_cv"), self._t("mode.cc")])
            mode.setCurrentIndex(0 if step.constant_voltage else 1)
            form.insertRow(0, self._t("step.mode"), mode)
            ceiling = NumberBox(step.ceiling_v, "V", 3)
            ceiling.valueChanged.connect(lambda value: self._update(ceiling_v=value))
            form.addRow(self._t("step.ceiling"), ceiling)
            cutoff = CurrentBox(step.cutoff)
            self._add(form, "step.cutoff_current", cutoff, lambda: {"cutoff": cutoff.setting})
            form.setRowVisible(cutoff, step.constant_voltage)

            def set_mode(chosen: int) -> None:
                self._update(constant_voltage=chosen == 0)
                form.setRowVisible(cutoff, chosen == 0)

            mode.currentIndexChanged.connect(set_mode)
        else:
            voltage = NumberBox(step.cutoff_v, "V", 3)
            voltage.valueChanged.connect(lambda value: self._update(cutoff_v=value))
            form.addRow(self._t("step.cutoff_voltage"), voltage)
        goto = GotoChoice(self._t, index, count, step.goto_at_cutoff)
        goto.picked.connect(lambda target: self._update(goto_at_cutoff=target))
        form.addRow(self._t("step.at_cutoff"), goto)
        longest = DurationBox(step.limits.max_duration_s or 0)
        longest.setToolTip(self._t("step.zero_off"))

        def limits() -> dict[str, object]:
            return {"limits": replace(step.limits, max_duration_s=longest.seconds or None)}

        self._add(form, "step.max_time", longest, limits)
        form.addRow("", label(self._t("step.zero_off"), "muted"))

    def _add(
        self,
        form: QFormLayout,
        text: str,
        box: CurrentBox | DurationBox,
        read: Callable[[], dict[str, object]],
    ) -> None:
        box.changed.connect(lambda: self._update(**read()))
        form.addRow(self._t(text), box)

    def _update(self, **values: object) -> None:
        self._step = replace(self._step, **values)
        self.changed.emit(self._step)

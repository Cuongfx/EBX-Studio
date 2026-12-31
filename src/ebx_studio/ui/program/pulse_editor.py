"""Edit a Pulse step: a current that follows a .txt or .csv file."""

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFileDialog, QFormLayout, QVBoxLayout, QWidget

from ebx_studio.core.block_steps import MOST_CHARGE_RATIO
from ebx_studio.core.blocks import PulseStep
from ebx_studio.core.c_rate import Amps
from ebx_studio.core.cell_profile import CellProfile
from ebx_studio.core.profile import average
from ebx_studio.device.profiles import EBC_X0510A
from ebx_studio.importers.profile_file import ProfileFileError, read_profile
from ebx_studio.ui.describe import current, duration
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.widgets import Choice, CurrentBox, NumberBox, button, label

SEGMENT_S = 10
SHORTEST_SEGMENT_S = 5  # changing the current already takes about 2 s
CHANGE_S = 1.9  # measured on the tester


def new_pulse(cell: CellProfile) -> PulseStep:
    return PulseStep(
        name="",
        profile=None,
        in_c=None,
        positive_is_charge=None,
        max_current_a=min(cell.limits.discharge_a, EBC_X0510A.max_current_a),
        max_voltage_v=cell.charge_voltage_v,
        min_voltage_v=cell.discharge_voltage_v,
        segment_s=SEGMENT_S,
        cv_cutoff=Amps(cell.charge_cutoff_a),
    )


class PulseEditor(QWidget):
    changed = Signal(object)

    def __init__(self, t: Texts, cell: CellProfile, step: PulseStep) -> None:
        super().__init__()
        self._t = t
        self.step = step
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._form = QFormLayout()
        self._form.setSpacing(10)
        layout.addLayout(self._form)
        self._file = self._add("p.file", button(step.name or t("p.choose"), self._choose))
        # No default: the file does not say, and a wrong guess would be harmful.
        self._unit = self._choice(
            "p.unit", (("A", False), (f"C  (× {cell.capacity_ah:g} Ah)", True)), "in_c"
        )
        self._sign = self._choice(
            "p.positive",
            ((t("step.discharge"), False), (t("step.charge"), True)),
            "positive_is_charge",
        )
        self._number("w.max_current", "max_current_a", "A", low=0.1, high=EBC_X0510A.max_current_a)
        self._max = self._number("p.max_v", "max_voltage_v", "V", 3)
        self._min = self._number("p.min_v", "min_voltage_v", "V", 3)
        self._number("p.segment", "segment_s", "s", 1, low=SHORTEST_SEGMENT_S, high=86_400)
        self._repeats = self._number("p.repeats", "repeats", "", 0, low=1, high=100_000)
        self._mode = Choice()
        self._mode.addItems([t("mode.cc_cv"), t("mode.cc")])
        self._mode.setCurrentIndex(1 if step.cv_cutoff is None else 0)
        self._cutoff = CurrentBox(step.cv_cutoff or Amps(cell.charge_cutoff_a))
        above = self._form.getWidgetPosition(self._max)[0]
        self._form.insertRow(above, t("step.mode"), self._mode)
        self._form.insertRow(above + 2, t("step.cutoff_current"), self._cutoff)
        self._mode.currentIndexChanged.connect(self._set_cv)
        self._cutoff.changed.connect(self._set_cv)
        self._summary = label("", wrap=True)
        layout.addWidget(self._summary)
        self._show()

    def load(self, path: Path) -> None:
        """Another file may have another unit or sign, so these are asked again."""
        problem, profile = "", None
        try:
            profile = read_profile(path)
        except ProfileFileError as error:
            problem = self._t(f"p.problem.{error.problem.value}", line=error.line)
        except OSError as error:
            problem = f"{self._t('error')}: {error}"
        self._file.setText(path.name)
        for choice in (self._unit, self._sign):
            choice.setCurrentIndex(-1)
        self._update(name=path.stem, profile=profile, in_c=None, positive_is_charge=None)
        if problem:
            self._summary.setText(problem)

    def _number(
        self, text: str, field: str, unit: str, decimals: int = 2, low: float = 0, high: float = 1e6
    ) -> NumberBox:
        box = NumberBox(getattr(self.step, field), unit, decimals, low, high)
        whole = decimals == 0
        box.valueChanged.connect(
            lambda value: self._update(**{field: int(value) if whole else value})
        )
        return self._add(text, box)

    def _choice(self, text: str, options: tuple[tuple[str, bool], ...], field: str) -> Choice:
        choice = Choice()
        for name, value in options:
            choice.addItem(name, value)
        choice.setPlaceholderText(self._t("p.pick"))
        value = getattr(self.step, field)
        choice.setCurrentIndex(-1 if value is None else int(value))
        choice.currentIndexChanged.connect(
            lambda _: self._update(**{field: choice.currentData()}) if choice.count() else None
        )
        return self._add(text, choice)

    def _add[W: QWidget](self, text: str, widget: W) -> W:
        self._form.addRow(self._t(text), widget)
        return widget

    def _set_cv(self, *_: object) -> None:
        holds = self._mode.currentIndex() == 0
        self._update(cv_cutoff=self._cutoff.setting if holds else None)

    def _choose(self) -> None:
        name, _ = QFileDialog.getOpenFileName(
            self, self._t("p.choose"), str(Path.home()), "TXT, CSV (*.txt *.csv)"
        )
        if name:
            self.load(Path(name))

    def _update(self, **values: object) -> None:
        self.step = replace(self.step, **values)
        self._show()
        self.changed.emit(self.step)

    def _show(self) -> None:
        step, profile = self.step, self.step.profile
        # Which way it goes is known only when everything has been chosen.
        ways = step.directions or {True, False}
        only_charge = ways == {True}
        for box, shown in (
            (self._mode, only_charge),
            (self._max, True in ways),
            (self._cutoff, step.holds_voltage),
            (self._min, False in ways),
            (self._repeats, not step.holds_voltage),
        ):
            self._form.setRowVisible(box, shown)
        if profile is None:
            self._summary.setText(self._t("p.need_file"))
            return
        segments = average(profile, self.step.segment_s)
        lines = [
            self._t(
                "p.summary",
                points=len(profile.values),
                time=duration(profile.duration_s),
                low=min(profile.values),
                high=max(profile.values),
                segments=len(segments),
                real=duration(profile.duration_s + len(segments) * CHANGE_S),
            )
        ]
        if step.holds_voltage:
            held, volts = current(step.cv_cutoff), step.max_voltage_v
            lines.append(self._t("p.until_full", v=volts, i=held, ratio=MOST_CHARGE_RATIO))
        self._summary.setText("\n".join(lines))

"""Template form for a .tf file."""

from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QListWidget, QWidget

from ebx_studio.core.blocks import HppcStep, OcvStep
from ebx_studio.core.cell_profile import CellProfile
from ebx_studio.core.program import Program
from ebx_studio.device.profiles import EBC_X0510A
from ebx_studio.exporters.tf_file import tf_bytes
from ebx_studio.importers.tf_file import Command, Kind, TfFileError, read_header, read_tf
from ebx_studio.templates.tf_parts import (
    Part,
    Parts,
    limit_currents,
    recognise,
    to_commands,
    to_program,
)
from ebx_studio.templates.tf_program import CannotConvertError, TfSettings, build
from ebx_studio.ui.describe import duration
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.program.ageing_form import AgeingForm
from ebx_studio.ui.program.hppc_table import HppcTable
from ebx_studio.ui.program.ocv_editor import OcvEditor
from ebx_studio.ui.program.pulse_editor import SEGMENT_S, SHORTEST_SEGMENT_S
from ebx_studio.ui.program.simple_forms import TemplateForm
from ebx_studio.ui.widgets import Choice, NumberBox, button, label, row


class TfForm(TemplateForm):
    """OCV, HPPC and ageing are shown in forms like the app's own. In a file with
    anything else, only a range of commands can be chosen."""

    key = "tf"

    def __init__(self, cell: CellProfile, t: Texts) -> None:
        super().__init__(cell, t)
        self._commands: tuple[Command, ...] = ()
        self._header = b""
        self._panels: list[OcvEditor | HppcTable | AgeingForm] = []
        self._file = self._add("p.file", button(t("w.choose"), self._choose))
        most = min(cell.limits.discharge_a, EBC_X0510A.max_current_a)
        self._most = self._add("w.max_current", NumberBox(most, "A", low=0.1, high=most))
        self._segment = self._add(
            "p.segment", NumberBox(SEGMENT_S, "s", 1, low=SHORTEST_SEGMENT_S, high=86_400)
        )
        self._what = self._add("w.what", Choice())
        self._what.currentIndexChanged.connect(self._show)
        self._repeats = self._add("w.repeats", NumberBox(1, decimals=0, low=1, high=100_000))
        self._first = self._add("w.first", NumberBox(1, decimals=0, low=1, high=1))
        self._last = self._add("w.last", NumberBox(1, decimals=0, low=1, high=1))
        self._save = button(t("w.save"), self._save_as)
        self._layout.addLayout(row(self._save, None))
        self._note = label("", wrap=True)
        self._layout.addWidget(self._note)
        self._list = QListWidget()
        self._list.setMinimumHeight(230)
        self._layout.addWidget(self._list)
        for box in (self._most, self._repeats):
            box.valueChanged.connect(self._show)
        self._show()

    @property
    def program_name(self) -> str:
        name = Path(self._file.text()).stem
        if self._part_index() is not None:
            return f"{name} {self._what.currentText()}"
        first, last = self._range()
        whole = first == 1 and last == len(self._all_commands())
        return name if whole else f"{name} {first}-{last}"

    def load(self, path: Path) -> None:
        self._commands = ()
        self._file.setText(path.name)
        problem = ""
        try:
            self._commands = read_tf(path)
            self._header = read_header(path)
        except TfFileError as error:
            key = "w.bad_command" if error.command else "w.bad_file"
            problem = self._t(key, n=error.command)
        except OSError as error:
            problem = f"{self._t('error')}: {error}"
        lowered = limit_currents(self._commands, self._most.maximum())
        parts = recognise(lowered)
        self._note.setText(problem or self._read_note(parts, lowered != self._commands))
        self._show_parts(parts)
        count = max(1, len(self._commands))
        for box, value in ((self._first, 1), (self._last, count)):
            box.setRange(1, count)
            box.setValue(value)
        self._show()

    def build(self) -> Program:
        if not self._commands:
            raise ValueError(self._t("p.need_file"))
        first, last = self._range()
        if first > last:
            raise ValueError(self._t("w.bad_range"))
        commands = self._all_commands()
        settings = TfSettings(
            self._most.value(),
            self._segment.value(),
            first,
            last,
            Path(self._file.text()).stem,
            self._cell.discharge_voltage_v,
        )
        if self._panels and self._what.currentIndex() <= len(self._panels):
            return to_program(self._parts(), settings, self._cell.capacity_ah, self._part_index())
        try:
            return build(commands, settings, self._cell.capacity_ah)
        except CannotConvertError as error:
            command = commands[error.command - 1]
            if command.kind is Kind.CYCLE:
                text = self._t("w.cycle_outside", n=error.command, target=command.back_to)
            else:
                text = self._t("w.bad_command", n=error.command)
            raise ValueError(text) from None

    def save(self, path: Path) -> None:
        """The whole file as it is set now, with the highest current applied."""
        commands = limit_currents(self._all_commands(), self._most.value())
        path.write_bytes(tf_bytes(commands, self._header))

    def _save_as(self) -> None:
        name = f"{Path(self._file.text()).stem}_max{self._most.value():g}A.tf"
        suggested = str(Path.home() / "Documents" / name)
        chosen, _ = QFileDialog.getSaveFileName(self, self._t("w.save"), suggested, "TF (*.tf)")
        if not chosen:
            return
        try:
            self.save(Path(chosen))
        except OSError as error:
            self._note.setText(f"{self._t('error')}: {error}")
        else:
            self._note.setText(self._t("w.saved", path=chosen))

    def _choose(self) -> None:
        name, _ = QFileDialog.getOpenFileName(
            self, self._t("w.choose"), str(Path.home() / "Downloads"), "TF (*.tf)"
        )
        if name:
            self.load(Path(name))

    # The parts of the file

    def _show_parts(self, parts: Parts | None) -> None:
        for panel in self._panels:
            self._layout.removeWidget(panel)
            panel.deleteLater()
        self._panels = [self._panel(part) for part in parts.parts] if parts else []
        for place, panel in enumerate(self._panels):
            self._layout.insertWidget(self._layout.indexOf(self._list) + place, panel)
        names = [f"{n}. {self._part_name(p)}" for n, p in enumerate(self._panels, 1)]
        self._what.blockSignals(True)
        self._what.clear()
        self._what.addItems([self._t("w.whole"), *names, self._t("w.range")])
        self._what.setCurrentIndex(0)
        self._what.blockSignals(False)
        self._repeats.setValue(parts.repeats if parts else 1)

    def _panel(self, part: Part) -> OcvEditor | HppcTable | AgeingForm:
        if isinstance(part, OcvStep):
            return OcvEditor(self._t, part)
        if isinstance(part, HppcStep):
            return HppcTable(self._cell, self._t, part)
        return AgeingForm(self._cell, self._t, part)

    def _part_name(self, panel: QWidget) -> str:
        keys = {OcvEditor: "ocv", HppcTable: "hppc", AgeingForm: "ageing"}
        return self._t(f"w.part.{keys[type(panel)]}")

    def _parts(self) -> Parts:
        return Parts(tuple(panel.step for panel in self._panels), int(self._repeats.value()))

    def _part_index(self) -> int | None:
        index = self._what.currentIndex() - 1
        return index if 0 <= index < len(self._panels) else None

    def _all_commands(self) -> tuple[Command, ...]:
        if not self._panels:
            return self._commands
        return to_commands(self._parts(), self._cell.capacity_ah)

    def _range(self) -> tuple[int, int]:
        """Of commands, unless one of the parts is chosen."""
        if self._what.currentIndex() <= len(self._panels):
            return 1, len(self._all_commands())
        return int(self._first.value()), int(self._last.value())

    def _read_note(self, parts: Parts | None, lowered: bool) -> str:
        notes = [self._t("w.read", n=len(self._commands))]
        if parts is None:
            notes.append(self._t("w.not_recognised"))
        elif lowered:
            notes.append(self._t("w.lowered", a=self._most.maximum()))
        return " ".join(notes)

    def _show(self) -> None:
        part, loaded = self._part_index(), bool(self._commands)
        whole = self._what.currentIndex() == 0
        self._form.setRowVisible(self._what, loaded)
        self._form.setRowVisible(self._repeats, loaded and whole and bool(self._panels))
        for box in (self._first, self._last):
            self._form.setRowVisible(box, loaded and part is None and not whole)
        for number, panel in enumerate(self._panels):
            panel.setVisible(number == part)
        self._list.setVisible(loaded and part is None)
        self._save.setEnabled(loaded)
        commands = self._all_commands()
        self._last.setMaximum(max(1, len(commands)))
        self._first.setMaximum(max(1, len(commands)))
        self._list.clear()
        for number, command in enumerate(commands, 1):
            self._list.addItem(f"{number}.  {self._describe(command)}")

    def _describe(self, command: Command) -> str:
        t = self._t
        if command.kind is Kind.CYCLE:
            return t("w.cycle", n=command.back_to, count=command.count)
        if command.kind is Kind.REST:
            return f"{t('step.rest')} {duration(command.until_s)}"
        if command.kind is Kind.CHARGE_CV:
            return t("w.cv", v=command.hold_v, a=command.until_a)
        until = [f"{command.until_v:g} V"]
        if command.until_s is not None:
            until.append(duration(command.until_s))
        if command.kind is Kind.PROFILE:
            values = command.profile.values
            peak, name = max(values), t("w.profile", n=len(values))
            current = f"{min(values):.2f}–{peak:.2f} A"
        else:
            charging = command.kind is Kind.CHARGE_CC
            name = t("step.charge" if charging else "step.discharge")
            peak = command.current_a
            current = f"{peak:g} A"
        if peak > self._most.value():
            current += f" → {t('w.at_most', a=self._most.value())}"
        return f"{name} {current}, {t('w.until')} {', '.join(until)}"

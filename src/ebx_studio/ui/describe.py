"""Turn steps, times and issues into short text."""

from ebx_studio.core.blocks import HppcStep, OcvStep, PulseStep
from ebx_studio.core.c_rate import Amps, CurrentSetting
from ebx_studio.core.conditions import Quantity
from ebx_studio.core.cursor import ProgramCursor
from ebx_studio.core.cycles import cycles
from ebx_studio.core.models import HardwareLimits
from ebx_studio.core.program import ChargeStep, DischargeStep, LoopStep, Program, RestStep, Step
from ebx_studio.core.protection import ChannelLimits
from ebx_studio.core.run_types import Checkpoint
from ebx_studio.core.validation import Issue
from ebx_studio.ui.i18n.texts import Texts


def duration(seconds: float) -> str:
    """12.5 s, 6 min, 1 h 30 min, 3 d 4 h."""
    if seconds < 60:
        return f"{seconds:g} s"
    minutes = round(seconds / 60, 1)
    if minutes < 60:
        return f"{minutes:g} min"
    hours, rest = divmod(round(seconds / 60), 60)
    if hours < 48:
        return f"{hours} h {rest} min" if rest else f"{hours} h"
    days, hours = divmod(hours, 24)
    return f"{days} d {hours} h" if hours else f"{days} d"


def clock(seconds: float) -> str:
    whole = int(seconds)
    return f"{whole // 3600}:{whole // 60 % 60:02d}:{whole % 60:02d}"


def amps(current_a: float | None) -> str:
    """Charge is positive, discharge negative, and zero has no sign."""
    rounded = round(current_a or 0.0, 2)
    return f"{rounded:+.2f} A" if rounded else "0.00 A"


def current(setting: CurrentSetting) -> str:
    return f"{setting.value:g} {'A' if isinstance(setting, Amps) else 'C'}"


def step_name(step: Step, t: Texts) -> str:
    match step:
        case ChargeStep():
            return t("step.charge")
        case DischargeStep():
            return t("step.discharge")
        case RestStep():
            return t("step.rest")
        case LoopStep():
            return t("step.loop")
        case PulseStep():
            return t("step.pulse")
        case OcvStep():
            return t("step.ocv")
        case HppcStep():
            return t("step.hppc")


def progress(program: Program, index: int, t: Texts) -> str:
    """Which of the listed steps runs, and how far a block has come."""
    listed = min(program.position(index).step, len(program.listed) - 1)
    text = t("step_of", n=program.number(listed), total=program.version_length(listed))
    part = part_text(program, index)
    return f"{text} · {part}" if part else text


def running_step(program: Program, index: int, t: Texts) -> str:
    """The name of the listed step that runs, and what it does."""
    step = program.listed[min(program.position(index).step, len(program.listed) - 1)]
    return f"{step_name(step, t)}: {step_detail(step, t)}"


def next_index(program: Program, checkpoint: Checkpoint) -> int:
    """The step a paused run goes on with; one past the last is the end."""
    if checkpoint.step_ended is None:
        return checkpoint.step_index
    cursor = ProgramCursor.at(program, checkpoint.step_index, checkpoint.completed_passes)
    cursor.advance(checkpoint.goto)
    return cursor.index


def cycle_text(program: Program, index: int, passes: dict[int, int]) -> str:
    """3/50, or 2/10 · 3/50 for a loop inside another one."""
    return " · ".join(f"{c.number}/{c.count}" for c in cycles(program, index, passes))


def part_text(program: Program, index: int) -> str:
    """57/144, or CV at the end of a Pulse; nothing for a simple step."""
    if in_pulse_cv(program, index):
        return "CV"
    at = program.position(index)
    if at.parts == 1:
        return ""
    block = program.listed[at.step]
    after = isinstance(block, PulseStep) and block.holds_voltage  # the CV is no segment
    return f"{at.part}/{at.parts - after}"


def in_pulse_cv(program: Program, index: int) -> bool:
    at = program.position(index)
    if at.step >= len(program.listed) or not isinstance(program.listed[at.step], PulseStep):
        return False
    return program.listed[at.step].holds_voltage and at.part == at.parts


def step_detail(step: Step, t: Texts) -> str:
    text = _what_it_does(step, t)
    if isinstance(step, LoopStep) or step.sample_every_s is None:
        return text
    return f"{text}, {t('detail.sample', time=duration(step.sample_every_s))}"


def _what_it_does(step: Step, t: Texts) -> str:
    match step:
        case RestStep():
            return duration(step.duration_s)
        case LoopStep():
            return t("detail.loop", n=step.back_to + 1, count=step.count)
        case PulseStep():
            return _pulse(step, t)
        case OcvStep():
            slow = [f"{t('step.discharge')} {current(step.discharge_current)}"]
            if step.include_charge:
                slow.append(f"{t('step.charge')} {current(step.charge_current)}")
            return f"{', '.join(slow)}, {step.min_voltage_v:.2f}–{step.charge_voltage_v:.2f} V"
        case HppcStep():
            return t(
                "detail.hppc",
                levels=len(step.levels),
                pulses=sum(len(level.pulses) for level in step.levels),
            )
        case ChargeStep() if not step.constant_voltage:
            text = t("detail.charge_cc", i=current(step.current), v=step.ceiling_v)
        case ChargeStep():
            text = t(
                "detail.charge", i=current(step.current), v=step.ceiling_v, c=current(step.cutoff)
            )
        case DischargeStep():
            text = t("detail.discharge", i=current(step.current), v=step.cutoff_v)
    return ", ".join([text, *_conditions(step, t)])


def _pulse(step: PulseStep, t: Texts) -> str:
    if not step.complete:
        return t("issue.pulse_incomplete")
    sizes = [abs(value) for value in step.profile.values]
    unit, scale = "C", 1.0
    if not step.in_c:
        unit, scale = "A", min(1.0, step.max_current_a / max(max(sizes), 1e-9))
    signs = step.directions
    ways = [t("step.charge")] if True in signs else []
    ways += [t("step.discharge")] if False in signs else []
    low, high = min(sizes) * scale, max(sizes) * scale
    limits = [f"{step.max_voltage_v:g} V"] if True in signs else []
    limits += [f"{step.min_voltage_v:g} V"] if False in signs else []
    if step.holds_voltage:
        limits = [f"CV {step.max_voltage_v:g} V → {current(step.cv_cutoff)}"]
    text = f"{step.name}: {'/'.join(ways)} {low:.2f}–{high:.2f} {unit}, {' / '.join(limits)}"
    return text if step.repeats == 1 or step.holds_voltage else f"{text}, × {step.repeats}"


def _conditions(step: ChargeStep | DischargeStep, t: Texts) -> list[str]:
    if not step.end_when:
        return []
    criteria = [c for condition in step.end_when for c in condition.criteria]
    if len(criteria) == 1 and criteria[0].quantity is Quantity.ELAPSED_S:
        return [t("detail.time", time=duration(criteria[0].value))]
    return [t("detail.more")]


def issue(item: Issue, limits: ChannelLimits, hardware: HardwareLimits, t: Texts) -> str:
    text = t(
        f"issue.{item.code.value}",
        charge=min(limits.charge_a, hardware.max_current_a),
        discharge=min(limits.discharge_a, hardware.max_current_a),
        low=limits.min_voltage_v,
        high=min(limits.max_voltage_v, hardware.max_voltage_v),
    )
    return text if item.step_index is None else t("issue.at", n=item.step_index + 1, text=text)

"""The simple steps a block stands for. Jumps count from the block's first step,
and one past its last step means the step after the block."""

from math import ceil

from ebx_studio.core.blocks import Block, HppcStep, OcvStep, Pulse, PulseStep
from ebx_studio.core.c_rate import Amps, CRate, to_amps
from ebx_studio.core.conditions import Comparison, Criterion, EndCondition, Quantity
from ebx_studio.core.profile import average
from ebx_studio.core.program import (
    CC_CUTOFF_RATIO,
    SMALLEST_CUTOFF_A,
    ChargeStep,
    DischargeStep,
    LoopStep,
    NeverFullStep,
    RestStep,
    Step,
)
from ebx_studio.core.program_edit import sample_all

SMALLEST_CURRENT_A = 0.02  # below this the tester cannot charge: it is a rest
# A healthy cell is full long before this many times its capacity.
MOST_CHARGE_RATIO = 1.5


def block_steps(block: Block, capacity_ah: float | None) -> tuple[Step, ...]:
    """ValueError if a C-rate cannot be worked out without the capacity."""
    match block:
        case OcvStep():
            return _ocv(block)
        case HppcStep():
            return _hppc(block)
        case PulseStep():
            return _pulse_profile(block, capacity_ah)


def after(seconds: float) -> EndCondition:
    return EndCondition((Criterion(Quantity.ELAPSED_S, Comparison.AT_LEAST, seconds),))


def _ocv(s: OcvStep) -> tuple[Step, ...]:
    """A charge curve starts from an empty cell, so the discharge always runs."""
    every_s = s.sample_every_s
    steps: list[Step] = [
        ChargeStep(
            s.prepare_current, s.prepare_voltage_v, s.prepare_cutoff, sample_every_s=every_s
        ),
        RestStep(s.rest_after_prepare_s, every_s),
        DischargeStep(s.discharge_current, s.min_voltage_v, sample_every_s=every_s),
        RestStep(s.rest_after_discharge_s, every_s),
    ]
    if s.include_charge:
        steps += [
            ChargeStep(
                s.charge_current, s.charge_voltage_v, s.charge_cutoff, sample_every_s=every_s
            ),
            RestStep(s.rest_after_charge_s, every_s),
        ]
    return tuple(steps)


def _hppc(block: HppcStep) -> tuple[Step, ...]:
    every_s = block.sample_every_s
    end = sum(2 * len(level.pulses) + 2 for level in block.levels)
    steps: list[Step] = []
    for level in block.levels:
        for pulse in level.pulses:
            steps += [_pulse(pulse, every_s), RestStep(pulse.rest_after_s, every_s)]
        lower = level.soc_step
        steps += [
            DischargeStep(
                lower.current,
                lower.voltage_limit_v,
                (after(lower.duration_s),),
                # An empty cell has no further states of charge to visit.
                goto_at_cutoff=end,
                sample_every_s=every_s,
            ),
            RestStep(lower.rest_after_s, every_s),
        ]
    return tuple(steps)


def _pulse(pulse: Pulse, every_s: float | None) -> Step:
    """Ends by time, or before that at its voltage limit in either direction."""
    limit_v, end = pulse.voltage_limit_v, after(pulse.duration_s)
    if not pulse.charging:
        return DischargeStep(pulse.current, limit_v, (end,), sample_every_s=every_s)
    return ChargeStep(
        pulse.current,
        limit_v,
        pulse.current,
        (end,),
        sample_every_s=every_s,
        constant_voltage=False,
    )


def _pulse_profile(block: PulseStep, capacity_ah: float | None) -> tuple[Step, ...]:
    """The tester cannot change current while running, so the profile becomes
    constant segments with a short stop between them. An empty cell ends it. The
    charge voltage ends it only if it does nothing but charge."""
    in_amps = to_amps(CRate(1), capacity_ah) if block.in_c else 1.0
    peak_a = max(map(abs, block.profile.values)) * in_amps
    scale = in_amps * min(1.0, block.max_current_a / peak_a) if peak_a else 0.0
    segments = average(block.profile, block.segment_s)
    holds = block.holds_voltage
    loops = holds or block.repeats > 1
    # With CV: the segments, the loop, the fault, then the hold.
    full = len(segments) + (2 if holds else loops)
    only_charge = block.directions == {True}
    steps: list[Step] = []
    for segment in segments:
        size = Amps(round(abs(segment.value) * scale, 3))
        length = round(segment.duration_s, 3)
        if size.value < SMALLEST_CURRENT_A:
            steps.append(RestStep(length))
        elif (segment.value > 0) == block.positive_is_charge:
            steps.append(
                ChargeStep(
                    size,
                    block.max_voltage_v,
                    Amps(max(SMALLEST_CUTOFF_A, round(size.value * CC_CUTOFF_RATIO, 3))),
                    (after(length),),
                    goto_at_cutoff=full if only_charge else None,
                    constant_voltage=not only_charge,
                )
            )
        else:
            steps.append(
                DischargeStep(size, block.min_voltage_v, (after(length),), goto_at_cutoff=full)
            )
    if holds:
        steps += _until_full(block, steps, capacity_ah)
    elif loops:
        steps.append(LoopStep(0, block.repeats))
    return sample_all(tuple(steps), block.sample_every_s)


def _until_full(
    block: PulseStep, segments: list[Step], capacity_ah: float | None
) -> tuple[Step, ...]:
    """The loop back to the start, the fault if it never gets full, and the CV."""
    most_ah = MOST_CHARGE_RATIO * to_amps(CRate(1), capacity_ah)
    charges = [step for step in segments if isinstance(step, ChargeStep)]
    pass_ah = sum(s.current.value * s.end_when[0].criteria[0].value / 3600 for s in charges)
    passes = ceil(most_ah / pass_ah) if pass_ah else 1
    current = max((step.current for step in charges), key=lambda c: c.value, default=Amps(0))
    return (
        LoopStep(0, passes),
        NeverFullStep(round(passes * pass_ah, 2)),
        ChargeStep(current, block.max_voltage_v, block.cv_cutoff),
    )

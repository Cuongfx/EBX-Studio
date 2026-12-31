"""Find mistakes in a program before it runs."""

import math
from dataclasses import dataclass
from enum import Enum

from ebx_studio.core.block_steps import block_steps
from ebx_studio.core.blocks import Block, PulseStep
from ebx_studio.core.models import ChargeCommand, HardwareLimits
from ebx_studio.core.program import (
    ChargeStep,
    DischargeStep,
    LoopStep,
    NeverFullStep,
    Program,
    RestStep,
)
from ebx_studio.core.protection import ChannelLimits


class IssueCode(Enum):
    EMPTY_PROGRAM = "empty_program"
    CAPACITY_NEEDED = "capacity_needed"
    CURRENT_OUT_OF_RANGE = "current_out_of_range"
    VOLTAGE_OUT_OF_RANGE = "voltage_out_of_range"
    CUTOFF_CURRENT_INVALID = "cutoff_current_invalid"
    DURATION_INVALID = "duration_invalid"
    LOOP_INVALID = "loop_invalid"
    GOTO_NOT_FORWARD = "goto_not_forward"
    CONDITION_INVALID = "condition_invalid"
    STEP_LIMIT_INVALID = "step_limit_invalid"
    LIMITS_INVALID = "limits_invalid"
    SAMPLING_INVALID = "sampling_invalid"
    PULSE_INCOMPLETE = "pulse_incomplete"


@dataclass(frozen=True)
class Issue:
    code: IssueCode
    step_index: int | None = None


class InvalidProgramError(Exception):
    def __init__(self, issues: list[Issue]) -> None:
        super().__init__(", ".join(f"{i.code.value}@{i.step_index}" for i in issues))
        self.issues = issues


def validate(program: Program, limits: ChannelLimits, hardware: HardwareLimits) -> list[Issue]:
    issues = []
    currents = _positive(limits.charge_a) and _positive(limits.discharge_a)
    if not (0 < limits.min_voltage_v < limits.max_voltage_v and currents):
        issues.append(Issue(IssueCode.LIMITS_INVALID))
    if not any(not isinstance(step, LoopStep) for step in program.steps):
        issues.append(Issue(IssueCode.EMPTY_PROGRAM))
    for index, step in enumerate(program.steps):
        match step:
            case RestStep():
                codes = [] if _positive(step.duration_s) else [IssueCode.DURATION_INVALID]
            case LoopStep():
                valid = 0 <= step.back_to < index and step.count >= 1
                codes = [] if valid else [IssueCode.LOOP_INVALID]
            case NeverFullStep():
                codes = []
            case ChargeStep() | DischargeStep():
                codes = _active_step(program, step, limits, hardware)
                codes += _conditions(step, index, len(program.steps))
            case _:
                codes = _block(program, step, limits, hardware)
        every_s = None if isinstance(step, LoopStep | NeverFullStep) else step.sample_every_s
        if every_s is not None and not _positive(every_s):
            codes.append(IssueCode.SAMPLING_INVALID)
        issues += [Issue(code, index) for code in codes]
    return issues


def _block(
    program: Program, block: Block, limits: ChannelLimits, hardware: HardwareLimits
) -> list[IssueCode]:
    """What is wrong with any of its steps, each kind once."""
    if isinstance(block, PulseStep) and not block.complete:
        return [IssueCode.PULSE_INCOMPLETE]
    try:
        steps = block_steps(block, program.cell_capacity_ah)
    except ValueError:
        return [IssueCode.CAPACITY_NEEDED]
    inner = validate(Program(steps, program.cell_capacity_ah), limits, hardware)
    codes = dict.fromkeys(item.code for item in inner)
    return [c for c in codes if c not in (IssueCode.LIMITS_INVALID, IssueCode.SAMPLING_INVALID)]


def _active_step(
    program: Program,
    step: ChargeStep | DischargeStep,
    limits: ChannelLimits,
    hardware: HardwareLimits,
) -> list[IssueCode]:
    codes = []
    bounds = (step.limits.max_duration_s, step.limits.max_capacity_ah)
    if not all(bound is None or _positive(bound) for bound in bounds):
        codes.append(IssueCode.STEP_LIMIT_INVALID)
    try:
        command = program.command_for(step)
    except ValueError:
        return [*codes, IssueCode.CAPACITY_NEEDED]
    max_a = min(limits.current_a(command.mode), hardware.max_current_a)
    if not hardware.min_current_a <= command.current_a <= max_a:
        codes.append(IssueCode.CURRENT_OUT_OF_RANGE)
    voltage_v = command.ceiling_v if isinstance(command, ChargeCommand) else command.cutoff_v
    max_v = min(limits.max_voltage_v, hardware.max_voltage_v)
    if not limits.min_voltage_v <= voltage_v <= max_v:
        codes.append(IssueCode.VOLTAGE_OUT_OF_RANGE)
    if isinstance(command, ChargeCommand) and not (
        hardware.min_current_a <= command.cutoff_a < command.current_a
    ):
        codes.append(IssueCode.CUTOFF_CURRENT_INVALID)
    return codes


def _conditions(step: ChargeStep | DischargeStep, index: int, count: int) -> list[IssueCode]:
    codes = []
    for condition in step.end_when:
        if not condition.criteria or not all(_positive(t.value) for t in condition.criteria):
            codes.append(IssueCode.CONDITION_INVALID)
    # Only forward, so that every program ends; loops are for repeating.
    targets = [step.goto_at_cutoff, *(condition.goto for condition in step.end_when)]
    if any(target is not None and not index < target <= count for target in targets):
        codes.append(IssueCode.GOTO_NOT_FORWARD)
    return codes


def _positive(value: float) -> bool:
    return math.isfinite(value) and value > 0

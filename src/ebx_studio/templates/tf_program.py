"""Turn the commands of a .tf file into a program for this tester."""

from dataclasses import dataclass, replace

from ebx_studio.core.block_steps import after
from ebx_studio.core.blocks import PulseStep
from ebx_studio.core.c_rate import Amps
from ebx_studio.core.conditions import EndCondition
from ebx_studio.core.program import ChargeStep, DischargeStep, LoopStep, Program, RestStep, Step
from ebx_studio.importers.tf_file import Command, Kind

SMALLEST_CUTOFF_A = 0.05


class CannotConvertError(Exception):
    def __init__(self, command: int) -> None:
        super().__init__(f"command {command} cannot be converted")
        self.command = command


@dataclass(frozen=True)
class TfSettings:
    max_current_a: float
    segment_s: float
    first: int  # command numbers, both included
    last: int
    name: str = ""  # of the file, for its profile
    min_voltage_v: float = 2.0  # the file has none for a profile


def build(commands: tuple[Command, ...], s: TfSettings, capacity_ah: float) -> Program:
    """Currents above the maximum are lowered to it; a profile is scaled as a
    whole so that its peak fits and its shape stays."""
    steps: list[Step] = []
    starts: dict[int, int] = {}  # command number -> index of its first step
    number = s.first
    while number <= s.last:
        command = commands[number - 1]
        starts[number] = len(steps)
        following = commands[number] if number < s.last else None
        match command.kind:
            case Kind.REST:
                steps.append(RestStep(command.until_s))
            case Kind.DISCHARGE_CC:
                current = Amps(min(command.current_a, s.max_current_a))
                steps.append(DischargeStep(current, command.until_v, _after(command.until_s)))
            case Kind.CHARGE_CC if following and following.kind is Kind.CHARGE_CV:
                if command.until_s is not None or following.until_s is not None:
                    raise CannotConvertError(number)
                current = Amps(min(command.current_a, s.max_current_a))
                steps.append(ChargeStep(current, command.until_v, Amps(following.until_a)))
                number += 1  # both in one step
            case Kind.CHARGE_CC:
                current = min(command.current_a, s.max_current_a)
                steps.append(
                    ChargeStep(
                        Amps(current),
                        command.until_v,
                        _cutoff(current),
                        _after(command.until_s),
                        constant_voltage=False,
                    )
                )
            case Kind.CHARGE_CV:
                # The file gives no current here; the voltage limit soon takes over.
                steps.append(
                    ChargeStep(
                        Amps(s.max_current_a),
                        command.hold_v,
                        Amps(command.until_a),
                        _after(command.until_s),
                    )
                )
            case Kind.PROFILE:
                pulse = _pulse(command, s, number)
                if following and following.kind is Kind.CHARGE_CV and following.until_s is None:
                    pulse = replace(pulse, cv_cutoff=Amps(following.until_a))
                    number += 1  # both in one step
                steps.append(pulse)
            case Kind.CYCLE:
                if command.back_to not in starts:
                    raise CannotConvertError(number)
                steps.append(LoopStep(starts[command.back_to], command.count))
        number += 1
    return Program(tuple(steps), capacity_ah)


def _pulse(command: Command, s: TfSettings, number: int) -> PulseStep:
    values = command.profile.values
    if command.until_s is not None or min(values) <= 0:
        raise CannotConvertError(number)  # only charging has been seen
    return PulseStep(
        name=s.name,
        profile=command.profile,
        in_c=False,
        positive_is_charge=True,
        max_current_a=s.max_current_a,
        max_voltage_v=command.until_v,
        min_voltage_v=s.min_voltage_v,
        segment_s=s.segment_s,
    )


def _cutoff(current_a: float) -> Amps:
    return Amps(round(max(SMALLEST_CUTOFF_A, current_a * 0.05), 3))


def _after(seconds: float | None) -> tuple[EndCondition, ...]:
    return () if seconds is None else (after(seconds),)

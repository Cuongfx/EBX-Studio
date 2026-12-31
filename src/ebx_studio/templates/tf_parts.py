"""Recognise the OCV, HPPC and ageing tests in a list of .tf commands, and
write them back as commands after they were changed."""

from collections.abc import Callable
from dataclasses import dataclass, replace

from ebx_studio.core.blocks import HppcStep, Level, OcvStep, Pulse, SocStep
from ebx_studio.core.c_rate import Amps, CurrentSetting, to_amps
from ebx_studio.core.profile import CurrentProfile
from ebx_studio.core.program import LoopStep, Program, Step
from ebx_studio.core.program_edit import remap
from ebx_studio.importers.tf_file import Command, Kind
from ebx_studio.templates.tf_program import TfSettings, build

# The file holds the voltage this far below the one that ends the charge.
_HELD_BELOW_V = 0.001

_CC, _CV, _REST, _DISCHARGE = Kind.CHARGE_CC, Kind.CHARGE_CV, Kind.REST, Kind.DISCHARGE_CC
_OCV = [_CC, _CV, _REST, _DISCHARGE, _REST, _CC, _CV, _REST]
_AGEING = [Kind.PROFILE, _CV, _REST, _DISCHARGE, _REST, Kind.CYCLE]


@dataclass(frozen=True)
class AgeingSettings:
    """Fast charges that follow a profile, each with a full discharge."""

    profile: CurrentProfile
    max_voltage_v: float
    charge_cutoff: CurrentSetting
    rest_after_charge_s: float
    discharge_current: CurrentSetting
    min_voltage_v: float
    rest_after_discharge_s: float
    cycles: int


type Part = OcvStep | HppcStep | AgeingSettings


@dataclass(frozen=True)
class Parts:
    parts: tuple[Part, ...]
    repeats: int  # of everything


def recognise(commands: tuple[Command, ...]) -> Parts | None:
    """None if any command is left over, or would not come back the same."""
    rest, repeats = commands, 1
    if rest and rest[-1].kind is Kind.CYCLE and rest[-1].back_to == 1 and len(rest) > 6:
        rest, repeats = rest[:-1], rest[-1].count
    found: list[Part] = []
    at = 0
    while at < len(rest):
        for read in (_read_ocv, _read_ageing, _read_hppc):
            if result := read(rest[at:], at):
                part, used = result
                found.append(part)
                at += used
                break
        else:
            return None
    parts = Parts(tuple(found), repeats)
    if not found or to_commands(parts, None) != commands:
        return None
    return parts


def to_commands(parts: Parts, capacity_ah: float | None) -> tuple[Command, ...]:
    commands: list[Command] = []
    for part in parts.parts:
        commands += _part_commands(part, len(commands), lambda i: to_amps(i, capacity_ah))
    if parts.repeats > 1:
        commands.append(Command(Kind.CYCLE, back_to=1, count=parts.repeats))
    return tuple(commands)


def to_program(parts: Parts, s: TfSettings, capacity_ah: float, only: int | None = None) -> Program:
    """OCV and HPPC are one step each. ``only`` is the place of a single part;
    the first and last command in the settings are not used."""
    chosen = parts.parts if only is None else (parts.parts[only],)
    steps: list[Step] = []
    for part in chosen:
        if isinstance(part, AgeingSettings):
            commands = tuple(_part_commands(part, 0, lambda i: to_amps(i, capacity_ah)))
            simple = build(commands, replace(s, first=1, last=len(commands)), capacity_ah).steps
            before = len(steps)
            steps += remap(simple, lambda target, before=before: before + target)
        else:
            steps.append(_limit_part(part, s.max_current_a, capacity_ah))
    if only is None and parts.repeats > 1:
        steps.append(LoopStep(0, parts.repeats))
    return Program(tuple(steps), capacity_ah)


def _limit_part(part: OcvStep | HppcStep, max_a: float, capacity_ah: float) -> OcvStep | HppcStep:
    def lower(setting: CurrentSetting) -> CurrentSetting:
        return Amps(max_a) if to_amps(setting, capacity_ah) > max_a else setting

    if isinstance(part, OcvStep):
        return replace(
            part,
            prepare_current=lower(part.prepare_current),
            discharge_current=lower(part.discharge_current),
            charge_current=lower(part.charge_current),
        )
    levels = tuple(
        Level(
            tuple(replace(pulse, current=lower(pulse.current)) for pulse in level.pulses),
            replace(level.soc_step, current=lower(level.soc_step.current)),
        )
        for level in part.levels
    )
    return replace(part, levels=levels)


def limit_currents(commands: tuple[Command, ...], max_a: float) -> tuple[Command, ...]:
    """A profile is scaled as a whole, to keep its shape."""
    return tuple(_limit(command, max_a) for command in commands)


def _limit(command: Command, max_a: float) -> Command:
    if command.current_a is not None:
        return replace(command, current_a=min(command.current_a, max_a))
    if command.profile is None or max(command.profile.values) <= max_a:
        return command
    scale = max_a / max(command.profile.values)
    values = tuple(min(max_a, value * scale) for value in command.profile.values)
    return replace(command, profile=replace(command.profile, values=values))


# Reading. Each returns the part and how many commands it took.


def _kinds(commands: tuple[Command, ...], count: int) -> list[Kind]:
    return [command.kind for command in commands[:count]]


def _read_ocv(c: tuple[Command, ...], at: int) -> tuple[OcvStep, int] | None:
    count = next((n for n in (8, 5) if _kinds(c, n) == _OCV[:n]), 0)
    if not count or any(command.until_s for command in (c[0], c[1], c[3])):
        return None
    both = count == 8
    settings = OcvStep(
        prepare_current=Amps(c[0].current_a),
        prepare_cutoff=Amps(c[1].until_a),
        discharge_current=Amps(c[3].current_a),
        charge_current=Amps((c[5] if both else c[3]).current_a),
        charge_cutoff=Amps((c[6] if both else c[1]).until_a),
        prepare_voltage_v=c[0].until_v,
        charge_voltage_v=(c[5] if both else c[0]).until_v,
        min_voltage_v=c[3].until_v,
        rest_after_prepare_s=c[2].until_s,
        rest_after_discharge_s=c[4].until_s,
        rest_after_charge_s=(c[7] if both else c[4]).until_s,
        include_charge=both,
    )
    return settings, count


def _read_ageing(c: tuple[Command, ...], at: int) -> tuple[AgeingSettings, int] | None:
    if _kinds(c, 6) != _AGEING or c[5].back_to != at + 1:
        return None
    settings = AgeingSettings(
        profile=c[0].profile,
        max_voltage_v=c[0].until_v,
        charge_cutoff=Amps(c[1].until_a),
        rest_after_charge_s=c[2].until_s,
        discharge_current=Amps(c[3].current_a),
        min_voltage_v=c[3].until_v,
        rest_after_discharge_s=c[4].until_s,
        cycles=c[5].count,
    )
    return settings, 6


def _read_hppc(c: tuple[Command, ...], at: int) -> tuple[HppcStep, int] | None:
    pairs = []
    for step, rest in zip(c[::2], c[1::2], strict=False):
        if step.kind not in (_CC, _DISCHARGE) or not step.until_s or rest.kind is not _REST:
            break
        pairs.append((step, rest.until_s))
    if not pairs:
        return None
    # The long discharges lower the state of charge; the short steps are pulses.
    longest = max(step.until_s for step, _ in pairs)
    levels, pulses = [], []
    for step, rest_s in pairs:
        amps, charging = Amps(step.current_a), step.kind is _CC
        if step.until_s < longest:
            pulses.append(Pulse(charging, amps, step.until_v, step.until_s, rest_s))
        elif charging or not pulses:
            return None
        else:
            lower = SocStep(amps, step.until_v, step.until_s, rest_s)
            levels.append(Level(tuple(pulses), lower))
            pulses = []
    return None if pulses else (HppcStep(tuple(levels)), 2 * len(pairs))


# Writing


def _part_commands(
    part: Part, before: int, amps: Callable[[CurrentSetting], float]
) -> list[Command]:
    def charge(current: CurrentSetting, voltage_v: float, cutoff: CurrentSetting) -> list[Command]:
        first = Command(_CC, current_a=amps(current), until_v=voltage_v)
        return [first, hold(voltage_v, cutoff)]

    def hold(voltage_v: float, cutoff: CurrentSetting) -> Command:
        return Command(_CV, hold_v=round(voltage_v - _HELD_BELOW_V, 4), until_a=amps(cutoff))

    def discharge(current: CurrentSetting, voltage_v: float) -> Command:
        return Command(_DISCHARGE, current_a=amps(current), until_v=voltage_v)

    def rest(seconds: float) -> Command:
        return Command(_REST, until_s=seconds)

    if isinstance(part, OcvStep):
        commands = [
            *charge(part.prepare_current, part.prepare_voltage_v, part.prepare_cutoff),
            rest(part.rest_after_prepare_s),
            discharge(part.discharge_current, part.min_voltage_v),
            rest(part.rest_after_discharge_s),
        ]
        if part.include_charge:
            commands += charge(part.charge_current, part.charge_voltage_v, part.charge_cutoff)
            commands.append(rest(part.rest_after_charge_s))
        return commands
    if isinstance(part, AgeingSettings):
        commands = [
            Command(Kind.PROFILE, until_v=part.max_voltage_v, profile=part.profile),
            hold(part.max_voltage_v, part.charge_cutoff),
            rest(part.rest_after_charge_s),
            discharge(part.discharge_current, part.min_voltage_v),
            rest(part.rest_after_discharge_s),
        ]
        if part.cycles > 1:
            commands.append(Command(Kind.CYCLE, back_to=before + 1, count=part.cycles))
        return commands
    commands = []
    for level in part.levels:
        for step in (*level.pulses, level.soc_step):
            charging = isinstance(step, Pulse) and step.charging
            timed = Command(
                _CC if charging else _DISCHARGE,
                current_a=amps(step.current),
                until_s=step.duration_s,
                until_v=step.voltage_limit_v,
            )
            commands += [timed, rest(step.rest_after_s)]
    return commands

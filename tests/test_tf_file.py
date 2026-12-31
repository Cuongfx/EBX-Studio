"""A made-up file with the layout of docs/TF_FORMAT.md."""

import struct

import pytest

from ebx_studio.core.blocks import HppcStep, OcvStep, PulseStep
from ebx_studio.core.c_rate import Amps
from ebx_studio.core.expand import expand
from ebx_studio.core.program import ChargeStep, DischargeStep, LoopStep, RestStep
from ebx_studio.core.validation import validate
from ebx_studio.device.profiles import EBC_X0510A
from ebx_studio.exporters.tf_file import tf_bytes
from ebx_studio.importers.tf_file import Kind, TfFileError, read_header, read_tf
from ebx_studio.storage.settings import DEFAULT_CELL
from ebx_studio.templates.tf_parts import (
    Parts,
    limit_currents,
    recognise,
    to_commands,
    to_program,
)
from ebx_studio.templates.tf_program import CannotConvertError, TfSettings, build

NONE = 0x7FAFAFAF
HOT = (12, 15, 1, 60.0, NONE)


def block(kind, unit, value, *ends):
    data = struct.pack("<HHfI", kind, unit, value, len(ends))
    return data + b"".join(struct.pack("<HHIdI", *end) for end in ends) + bytes(8)


def rest(seconds):
    return block(11, 0x0502, 0, (1, 1, 1, seconds * 1000, NONE))


def cycle(back_to, count):
    return struct.pack("<HHII", 10, 0x0502, back_to, count) + bytes(12)


def profile(values):
    rows = b"".join(struct.pack("<HHfI", 0, 2, v, 1000 * n) for n, v in enumerate(values, 1))
    return (
        block(12, 2, -1, (8, 5, 1, 3.65, NONE), (12, 15, 1, 60, 7))
        + struct.pack("<II", 10, len(values))
        + rows
    )


COMMANDS = (
    block(1, 2, 2.15, (3, 5, 1, 3.65, NONE), (12, 15, 1, 60, 3)),
    block(4, 5, 3.649, (2, 2, 2, 0.215, NONE), HOT),
    rest(3600),
    block(2, 2, 12, (1, 1, 1, 10_000, NONE), (3, 5, 2, 2.0, NONE), HOT),
    profile([10.0, 20.0] * 20),
    block(4, 5, 3.649, (2, 2, 2, 0.215, NONE)),
    rest(60),
    cycle(5, 50),
    cycle(1, 10),
)


@pytest.fixture
def make(tmp_path):
    def write(*commands, tail=b""):
        path = tmp_path / "a.tf"
        head = b"BettaTestFile".ljust(1145, b"\0") + struct.pack("<II", len(commands), 1)
        path.write_bytes(head + b"".join(commands) + tail)
        return path

    return write


def test_reads_every_command(make):
    commands = read_tf(make(*COMMANDS))
    assert [c.kind.value for c in commands] == [1, 4, 11, 2, 12, 4, 11, 10, 10]
    assert commands[3].current_a == 12 and commands[3].until_s == 10 and commands[3].until_v == 2
    assert commands[4].profile.duration_s == 40
    assert (commands[7].back_to, commands[7].count) == (5, 50)
    assert commands[2].kind is Kind.REST and commands[2].until_s == 3600


def test_converts_within_the_testers_limits(make):
    commands = read_tf(make(*COMMANDS))
    program = build(commands, TfSettings(10, 10, 1, 9), 4.0)
    assert [type(s) for s in program.steps] == [
        ChargeStep,  # charge and hold in one
        RestStep,
        DischargeStep,
        PulseStep,  # with the hold
        RestStep,
        LoopStep,
        LoopStep,
    ]
    assert program.steps[0].cutoff.value == 0.215
    assert program.steps[2].current.value == 10  # was 12
    # 10 and 20 A scaled by a half and averaged
    flat = expand(program).steps
    assert [s.current.value for s in flat[3:7]] == [7.5] * 4
    assert flat[3].goto_at_cutoff == 9 and flat[9].cutoff == Amps(0.215)  # full: hold
    assert program.steps[5:] == (LoopStep(3, 50), LoopStep(0, 10))
    assert not validate(program, DEFAULT_CELL.limits, EBC_X0510A.hardware_limits)


def test_a_part_of_the_file(make):
    commands = read_tf(make(*COMMANDS))
    program = build(commands, TfSettings(10, 10, 5, 8), 4.0)
    assert program.steps[-1] == LoopStep(0, 50) and len(program.steps) == 3
    with pytest.raises(CannotConvertError) as problem:
        build(commands, TfSettings(10, 10, 5, 9), 4.0)
    assert problem.value.command == 9


@pytest.mark.parametrize(
    "bad",
    [
        block(3, 2, 5.0, HOT),  # a kind of command never seen
        block(2, 2, 5.0, HOT),  # nothing ends it
        block(2, 2, 5.0, (3, 5, 2, 2.0, 4)),  # a jump
        block(2, 2, 5.0, (9, 5, 2, 2.0, NONE)),  # an unknown quantity
        block(1, 2, 5.0, (3, 5, 2, 2.0, NONE)),  # a charge until the voltage falls
        block(1, 2, float("nan"), (3, 5, 1, 3.6, NONE)),
        cycle(2, 5),  # to itself
    ],
)
def test_what_is_not_known_is_refused(make, bad):
    with pytest.raises(TfFileError) as problem:
        read_tf(make(rest(5), bad))
    assert problem.value.command == 2


def test_other_and_damaged_files_are_refused(make, tmp_path):
    good = make(*COMMANDS).read_bytes()
    for data in (b"", b"hello", good[:-5], good[:1300], good + b"x"):
        path = tmp_path / "b.tf"
        path.write_bytes(data)
        with pytest.raises(TfFileError):
            read_tf(path)


def pulse(kind, amps, volts, seconds):
    comparison = 1 if kind == 1 else 2
    return block(kind, 2, amps, (1, 1, 1, seconds * 1000, NONE), (3, 5, comparison, volts, NONE))


FULL_CHARGE = (
    block(1, 2, 2.0, (3, 5, 1, 3.65, NONE)),
    block(4, 5, 3.649, (2, 2, 2, 0.2, NONE)),
    rest(60),
)
LEVEL = (pulse(2, 12, 2.0, 10), rest(20), pulse(1, 4, 3.65, 10), rest(20))
LOWER = (pulse(2, 4, 2.0, 360), rest(60))
SAMPLE = (  # OCV 1-8, HPPC of two levels 9-20, ageing 21-26, repeat all
    *FULL_CHARGE,
    block(2, 2, 0.2, (3, 5, 2, 2.0, NONE)),
    rest(60),
    *FULL_CHARGE,
    *(*LEVEL, *LOWER) * 2,
    profile([10.0, 20.0] * 20),
    block(4, 5, 3.649, (2, 2, 2, 0.2, NONE)),
    rest(60),
    block(2, 2, 12, (3, 5, 2, 2.0, NONE)),
    rest(60),
    cycle(21, 50),
    cycle(1, 10),
)


def test_the_parts_are_recognised_and_come_back_the_same(make):
    commands = read_tf(make(*SAMPLE))
    parts = recognise(commands)
    ocv, hppc, ageing = parts.parts
    levels = hppc.levels
    assert ocv.discharge_current == Amps(0.2) and ocv.include_charge
    assert len(levels) == 2 and [p.charging for p in levels[0].pulses] == [False, True]
    assert ageing.cycles == 50 and parts.repeats == 10
    assert to_commands(parts, None) == commands
    program = to_program(parts, TfSettings(10, 10, 1, 1), 4.0)
    kinds = [OcvStep, HppcStep, PulseStep, RestStep, DischargeStep, RestStep]
    assert [type(s) for s in program.steps] == [*kinds, LoopStep, LoopStep]
    assert program.steps[-2:] == (LoopStep(2, 50), LoopStep(0, 10))
    assert program.steps[1].levels[0].pulses[0].current == Amps(10)  # was 12
    assert not validate(program, DEFAULT_CELL.limits, EBC_X0510A.hardware_limits)
    ageing_only = to_program(parts, TfSettings(10, 10, 1, 1), 4.0, 2)
    assert ageing_only.steps == (*program.steps[2:6], LoopStep(0, 50))


@pytest.mark.parametrize("extra", [(rest(5),), (pulse(2, 1, 2.0, 5), rest(5))])
def test_a_file_with_anything_else_is_not_forced_into_forms(make, extra):
    assert recognise(read_tf(make(*SAMPLE[:8], *extra, *SAMPLE[20:25]))) is None


def test_a_written_file_reads_back(make, tmp_path):
    source = make(*SAMPLE)
    commands = limit_currents(read_tf(source), 10)
    assert commands[8].current_a == 10 and commands[10].current_a == 4
    assert commands[20].profile.values == (5, 10) * 20
    written = tmp_path / "b.tf"
    written.write_bytes(tf_bytes(commands, read_header(source)))
    assert read_tf(written) == commands
    assert read_header(written) == read_header(source)


def test_a_level_added_in_the_form_moves_the_loop_of_the_next_part(make):
    parts = recognise(read_tf(make(*SAMPLE)))
    ocv, hppc, ageing = parts.parts
    longer = HppcStep((*hppc.levels, hppc.levels[0]))
    commands = to_commands(Parts((ocv, longer, ageing), 10), None)
    assert commands[-2].back_to == 27 and commands[26].kind is Kind.PROFILE

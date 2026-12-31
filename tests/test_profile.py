import pytest
from loop_bench import LoopBench

from ebx_studio.core.block_steps import block_steps
from ebx_studio.core.blocks import PulseStep
from ebx_studio.core.c_rate import Amps
from ebx_studio.core.expand import expand
from ebx_studio.core.faults import FaultCode
from ebx_studio.core.profile import CurrentProfile, ProfileSegment, average
from ebx_studio.core.program import ChargeStep, DischargeStep, LoopStep, Program, RestStep
from ebx_studio.core.protection import ChannelLimits
from ebx_studio.core.run_types import EndReason, Phase
from ebx_studio.core.validation import IssueCode, validate
from ebx_studio.device.profiles import EBC_X0510A
from ebx_studio.importers.profile_file import ProfileFileError, ProfileProblem, read_profile

LIMITS = ChannelLimits(1.9, 3.7, 10)
HARDWARE = EBC_X0510A.hardware_limits


def profile(values, step=1.0):
    return CurrentProfile(tuple(i * step for i in range(len(values))), tuple(values))


def pulse(source, **changes):
    values = {"in_c": False, "positive_is_charge": False, "max_current_a": 10.0}
    values |= {"max_voltage_v": 3.65, "min_voltage_v": 2.0} | changes
    return PulseStep("p", source, **values)


def test_averaging_keeps_the_charge():
    source = profile([float(i % 7) for i in range(1215)])
    segments = average(source, 10)
    assert len(segments) == 122 and segments[-1].duration_s == pytest.approx(5)
    assert sum(s.duration_s for s in segments) == pytest.approx(1215)
    assert sum(s.duration_s * s.value for s in segments) == pytest.approx(sum(source.values))
    assert segments[0].value == pytest.approx(sum(source.values[:10]) / 10)


def test_uneven_times_and_a_short_remainder():
    source = CurrentProfile((0, 4, 5, 12), (2, 6, 1, 3))  # lasts until 19
    assert average(source, 9) == [
        ProfileSegment(9, pytest.approx((8 + 6 + 4) / 9)),
        ProfileSegment(10, pytest.approx((3 + 21) / 10)),
    ]
    assert average(source, 100) == [ProfileSegment(19, pytest.approx((8 + 6 + 7 + 21) / 19))]


@pytest.mark.parametrize(
    "data",
    [
        b"0\t1.5\n1\t-2\n",
        b"0,1.5\r\n1,-2\r\n\r\n",
        b"\xef\xbb\xbftime;current\n0;1,5\n1;-2\n",
        b"0  1.5\n1  -2",
        "s\tA\n0\t1.5\n1\t-2\n".encode("utf-16"),
    ],
)
def test_file_formats(tmp_path, data):
    file = tmp_path / "profile.csv"
    file.write_bytes(data)
    assert read_profile(file) == CurrentProfile((0, 1), (1.5, -2))


@pytest.mark.parametrize(
    ("data", "problem", "line"),
    [
        (b"0\t1\t2\n1\t1\t2\n", ProfileProblem.COLUMNS, 1),
        (b"0\t1\n1\tabc\n", ProfileProblem.NUMBER, 2),
        (b"0\t1\n1\tnan\n", ProfileProblem.NUMBER, 2),
        (b"a\tb\nc\td\n0\t1\n", ProfileProblem.NUMBER, 2),
        (b"0\t1\n0\t2\n", ProfileProblem.TIME_ORDER, 2),
        (b"0\t1\n", ProfileProblem.TOO_SHORT, 0),
        (b"\xff\x00\x81\x81", ProfileProblem.NOT_TEXT, 0),
    ],
)
def test_bad_files_are_refused_with_the_line(tmp_path, data, problem, line):
    file = tmp_path / "profile.txt"
    file.write_bytes(data)
    with pytest.raises(ProfileFileError) as error:
        read_profile(file)
    assert (error.value.problem, error.value.line) == (problem, line)


def test_sign_unit_and_zero():
    source = profile([0.5, -0.25, 0.001], 10)
    discharge, charge, rest = block_steps(pulse(source, in_c=True), 4.0)
    assert isinstance(discharge, DischargeStep) and discharge.current == Amps(2)
    assert isinstance(charge, ChargeStep) and charge.current == Amps(1)
    assert charge.goto_at_cutoff is None  # a full cell does not end a mixed profile
    assert rest == RestStep(10)
    flipped = block_steps(pulse(source, in_c=True, positive_is_charge=True), 4.0)
    assert isinstance(flipped[0], ChargeStep) and isinstance(flipped[1], DischargeStep)


def test_a_high_peak_scales_the_whole_profile():
    steps = block_steps(pulse(profile([20.0, 10.0], 10)), None)
    assert [s.current.value for s in steps] == [10, 5]


def test_what_is_still_missing_is_an_issue_of_the_step():
    def codes(step, capacity_ah=4.0):
        found = validate(Program((RestStep(1), step), capacity_ah), LIMITS, HARDWARE)
        return [(item.code, item.step_index) for item in found]

    source = profile([1.0] * 20)
    for missing in ({"in_c": None}, {"positive_is_charge": None}):
        assert codes(pulse(source, **missing)) == [(IssueCode.PULSE_INCOMPLETE, 1)]
    assert codes(pulse(None)) == [(IssueCode.PULSE_INCOMPLETE, 1)]
    assert codes(pulse(source, in_c=True), None) == [(IssueCode.CAPACITY_NEEDED, 1)]
    assert codes(pulse(source, min_voltage_v=1.0)) == [(IssueCode.VOLTAGE_OUT_OF_RANGE, 1)]
    assert codes(pulse(source)) == []


def test_a_profile_runs_and_delivers_its_charge():
    source = profile([2.0] * 10 + [4.0] * 10 + [1.0] * 10)
    program = expand(Program((pulse(source, repeats=2),), 4.0))
    assert program.steps[-1] == LoopStep(0, 2)
    bench = LoopBench()
    bench.start(program, limits=LIMITS)
    assert bench.run_until_end().phase is Phase.FINISHED and not bench.faults
    assert [r.step_index for r in bench.results] == [0, 1, 2, 0, 1, 2]
    delivered = sum(r.progress.capacity_ah for r in bench.results)
    assert delivered == pytest.approx(2 * 70 / 3600, rel=0.12)


def test_an_empty_cell_goes_on_to_the_next_step():
    bench = LoopBench()
    steps = (pulse(profile([4.0] * 4, 1800), repeats=5, segment_s=1800), RestStep(5))
    bench.start(expand(Program(steps, 4.0)), limits=LIMITS)
    assert bench.run_until_end().phase is Phase.FINISHED and not bench.faults
    assert len(bench.results) <= 5 and bench.results[-2].reason is EndReason.CUTOFF
    assert bench.results[-1].step_index == 5  # after 4 segments and the loop


def test_a_full_cell_ends_a_profile_that_only_charges():
    bench = LoopBench()
    source = profile([8.0] * 20, 600)
    steps = (pulse(source, positive_is_charge=True, segment_s=600), RestStep(5))
    bench.start(expand(Program(steps, 4.0)), limits=LIMITS)
    assert bench.run_until_end().phase is Phase.FINISHED and not bench.faults
    assert bench.results[-1].step_index == 20 and len(bench.results) < 10


def full_charge(values, **changes):
    cv = {"positive_is_charge": True, "cv_cutoff": Amps(0.2)}
    return expand(Program((pulse(profile(values), **cv | changes), RestStep(5)), 4.0))


def test_a_pulse_repeats_until_the_voltage_then_holds_it():
    program = full_charge([8.0, 6.0] * 300)  # 1.2 Ah in one pass
    bench = LoopBench()
    bench.cells[0].soc = 0.3
    bench.start(program, limits=LIMITS)
    assert bench.run_until_end().phase is Phase.FINISHED and not bench.faults
    steps = [r.step_index for r in bench.results]
    segments, hold = steps[:-2], steps[-2]
    assert segments.count(0) == 2  # once more from the start
    assert max(segments) == 59 and hold == 62
    assert bench.results[-3].reason is EndReason.CUTOFF
    held = bench.results[-2].progress
    assert held.voltage_v == pytest.approx(3.65, abs=0.02)
    assert held.current_abs_a == pytest.approx(0.2, abs=0.05)
    assert bench.cells[0].soc > 0.97
    assert steps[-1] == 63  # the rest


def test_a_cell_that_never_gets_full_is_a_fault():
    program = full_charge([8.0] * 600, segment_s=600)
    assert program.steps[1].count == 5  # 6 Ah in passes of 1.33
    leaky = LoopBench()
    leaky.cells[0].capacity_ah = 100.0
    leaky.cells[0].soc = 0.3
    leaky.start(program, limits=LIMITS)
    assert leaky.run_until_end().phase is Phase.FAULT
    assert leaky.faults[0] is FaultCode.NEVER_FULL
    assert len(leaky.results) == 5 and leaky.cells[0].soc < 0.4


def test_cv_is_only_for_a_profile_that_only_charges():
    for changes in ({"positive_is_charge": False}, {"source": [2.0, -1.0] * 10}):
        source = profile(changes.pop("source", [2.0] * 20))
        steps = block_steps(pulse(source, **{"positive_is_charge": True} | changes), 4.0)
        same = pulse(source, **{"positive_is_charge": True, "cv_cutoff": Amps(0.1)} | changes)
        assert block_steps(same, 4.0) == steps


def test_a_cc_charge_ends_at_its_voltage():
    ends = {}
    for constant_voltage in (True, False):
        bench = LoopBench()
        step = ChargeStep(Amps(4), 3.6, Amps(0.2), constant_voltage=constant_voltage)
        bench.start(Program((step,), 4.0), limits=LIMITS)
        assert bench.run_until_end().phase is Phase.FINISHED and not bench.faults
        ends[constant_voltage] = bench.results[0]
    assert all(end.reason is EndReason.CUTOFF for end in ends.values())
    assert ends[False].progress.current_abs_a == pytest.approx(4, abs=0.1)
    assert ends[True].progress.current_abs_a < 0.3

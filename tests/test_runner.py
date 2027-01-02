"""Programs run through the loop, the protocol and the simulated tester."""

from dataclasses import replace

import pytest
from loop_bench import LIMITS, LoopBench

from ebx_studio.core.c_rate import Amps, CRate
from ebx_studio.core.conditions import Comparison, Criterion, EndCondition, Quantity
from ebx_studio.core.faults import FaultCode
from ebx_studio.core.program import (
    ChargeStep,
    DischargeStep,
    LoopStep,
    Program,
    RestStep,
    StepLimits,
)
from ebx_studio.core.protection import ChannelLimits
from ebx_studio.core.run_types import EndReason, Phase
from ebx_studio.core.runner import RunnerStateError
from ebx_studio.core.validation import InvalidProgramError


def after(seconds, goto=None):
    return (EndCondition((Criterion(Quantity.ELAPSED_S, Comparison.AT_LEAST, seconds),), goto),)


def discharge(amps=1.0, seconds=None, **more):
    return DischargeStep(Amps(amps), 2.8, after(seconds) if seconds else (), **more)


@pytest.fixture
def bench():
    return LoopBench()


def test_steps_change_current_correctly(bench):
    bench.start(Program((discharge(0.2, 5), discharge(1.0, 5), RestStep(5))))
    status = bench.run_until_end()
    assert status.phase is Phase.FINISHED and not bench.faults
    first, second, rest = bench.results
    assert first.reason is second.reason is EndReason.CONDITION
    assert rest.reason is EndReason.REST_DONE
    in_step_2 = [s.reading.current_a for s in bench.samples() if s.run.step_index == 1]
    assert min(in_step_2) == pytest.approx(-1.0)


def test_full_cycles_with_c_rate(bench):
    program = Program(
        (
            ChargeStep(CRate(1), 3.5, CRate(0.02)),
            RestStep(10),
            DischargeStep(CRate(1), 2.8),
            RestStep(10),
            LoopStep(0, 3),
        ),
        cell_capacity_ah=4.0,
    )
    bench.start(program)
    assert bench.run_until_end().phase is Phase.FINISHED
    assert not bench.faults
    assert [r.step_index for r in bench.results] == [0, 1, 2, 3] * 3
    discharges = [r.progress.capacity_ah for r in bench.results if r.step_index == 2]
    assert discharges[1] == pytest.approx(discharges[2], rel=0.01)
    assert 3.0 < discharges[1] < 4.0


def test_measured_capacity_matches_the_cell(bench):
    before = bench.cells[0].soc
    bench.start(Program((discharge(2.0, 600),)))
    bench.run_until_end()
    passed_ah = (before - bench.cells[0].soc) * 4.0
    assert bench.results[0].progress.capacity_ah == pytest.approx(passed_ah, rel=0.005)


def test_condition_can_jump(bench):
    steps = (DischargeStep(Amps(1), 2.8, after(3, goto=2)), RestStep(1000), RestStep(2))
    bench.start(Program(steps))
    bench.run_until_end(max_s=60)
    assert [r.step_index for r in bench.results] == [0, 2]


def test_step_already_at_its_cutoff_is_passed_over(bench):
    bench.cells[0].soc = 0.02
    bench.start(Program((discharge(), RestStep(2))))
    assert bench.run_until_end().phase is Phase.FINISHED
    assert bench.results[0].reason is EndReason.ALREADY_AT_CUTOFF


def test_pause_keeps_totals_and_turns_the_output_off(bench):
    bench.start(Program((discharge(1.0, 20),)))
    bench.run(12)
    bench.loop.runner(0).pause()
    bench.run(3)
    paused = bench.status()
    assert paused.phase is Phase.PAUSED and bench.true_reading().output_off
    bench.run(100)
    assert bench.status().progress == paused.progress
    bench.loop.runner(0).resume()
    assert bench.run_until_end().phase is Phase.FINISHED
    assert bench.results[0].progress.elapsed_s == pytest.approx(20, abs=1)


def test_user_stop_and_skip(bench):
    bench.start(Program((discharge(), RestStep(1000))))
    bench.run(5)
    bench.loop.runner(0).skip_step()
    bench.run(5)
    assert bench.status().phase is Phase.RESTING
    bench.loop.runner(0).stop()
    bench.run(1)
    assert bench.status().phase is Phase.STOPPED
    with pytest.raises(RunnerStateError):
        bench.loop.runner(0).pause()


def test_stop_right_after_start(bench):
    bench.start(Program((discharge(),)))
    bench.run(0.5)
    bench.loop.runner(0).stop()
    bench.run(4)
    assert bench.status().phase is Phase.STOPPED and bench.true_reading().output_off


@pytest.mark.parametrize(
    ("limits", "step", "code"),
    [
        (LIMITS, discharge(limits=StepLimits(max_duration_s=5)), FaultCode.OVER_TIME),
        (LIMITS, discharge(limits=StepLimits(max_capacity_ah=0.001)), FaultCode.OVER_CAPACITY),
    ],
)
def test_step_limits_fault(bench, limits, step, code):
    bench.start(Program((step,)), limits=limits)
    assert bench.run_until_end().phase is Phase.FAULT
    assert bench.faults == [code]
    assert bench.true_reading().output_off


def test_over_voltage_while_running(bench):
    bench.start(Program((discharge(),)))
    bench.run(3)
    bench.cells[0].soc = 1.1
    bench.run(3)
    assert bench.faults == [FaultCode.OVER_VOLTAGE]
    assert bench.true_reading().output_off


def test_voltage_outside_the_limits_at_rest(bench):
    bench.start(Program((RestStep(100),)), limits=ChannelLimits(3.3, 3.7, 5))
    assert bench.run_until_end().fault.code is FaultCode.UNDER_VOLTAGE
    other = LoopBench()
    other.start(Program((RestStep(100),)), limits=ChannelLimits(2.0, 3.0, 5))
    assert other.run_until_end().fault.code is FaultCode.OVER_VOLTAGE


def test_cell_removed_while_running(bench):
    bench.start(Program((discharge(),)))
    bench.run(5)
    bench.tester._channels[0].cell = None
    bench.run(3)
    assert bench.status().fault.code is FaultCode.CELL_MISSING


def test_empty_slot(bench):
    bench.start(Program((discharge(),)), channel=3)
    assert bench.run_until_end(3).fault.code is FaultCode.CELL_MISSING


def test_tester_stopping_by_itself_too_early(bench):
    bench.start(Program((discharge(),)))
    bench.run(5)
    bench.tester._channels[0].stop(bench.clock.now)
    bench.run(3)
    assert bench.faults == [FaultCode.STOPPED_EARLY]


@pytest.mark.parametrize(
    ("last_a", "last_v", "faults"),
    [(3.70, 3.45, []), (3.95, 3.45, [FaultCode.STOPPED_EARLY])],
)
def test_reading_while_the_output_collapses(bench, last_a, last_v, faults):
    """Seen on the real tester on 2027-01-01: 3.70 A, then 0.14 A at 3.356 V, then off."""
    bench.start(Program((ChargeStep(Amps(4), 3.45, Amps(3.7)),)))
    bench.run(3)
    runner = bench.loop.runner(0)
    assert runner.status.phase is Phase.RUNNING
    now = bench.clock.now
    seen = bench.samples()[-1].reading
    for running, amps, volts in ((True, last_a, last_v), (False, 0.14, 3.356), (False, 0, 3.347)):
        reading = replace(seen, running=running, current_abs_a=amps, voltage_v=volts)
        runner._running(now, reading, None)
    assert [fault.code for fault in runner._new_faults] == faults


def test_wrong_current_is_noticed(bench):
    """The mistake from hardware step 6: an acknowledged start that kept 0.2 A."""
    bench.start(Program((discharge(1.0),)))
    bench.run(4)
    channel = bench.tester._channels[0]
    channel._command = type(channel._command)(0.2, 2.8)
    bench.run(6)
    assert bench.faults == [FaultCode.CURRENT_MISMATCH]
    assert bench.true_reading().output_off


def test_start_that_never_happens(bench, monkeypatch):
    monkeypatch.setattr(bench.tester._channels[0], "start", lambda command, now: None)
    bench.start(Program((discharge(),)))
    assert bench.run_until_end().fault.code is FaultCode.NO_CURRENT


def test_stop_that_does_not_work_is_reported_and_repeated(bench, monkeypatch):
    bench.start(Program((discharge(),)))
    bench.run(5)
    channel = bench.tester._channels[0]
    stops = []
    monkeypatch.setattr(channel, "stop", stops.append)
    bench.loop.runner(0).stop()
    bench.run(20)
    assert bench.status().fault.code is FaultCode.STOP_FAILED
    assert bench.faults == [FaultCode.STOP_FAILED] and len(stops) >= 8
    monkeypatch.undo()
    bench.run(5)
    assert bench.status().phase is Phase.FAULT and bench.true_reading().output_off


def test_invalid_program_never_starts(bench):
    with pytest.raises(InvalidProgramError):
        bench.start(Program((discharge(9),)))
    bench.run(5)
    assert bench.true_reading().output_off


def test_capacity_is_finer_than_the_testers_1_mah(bench):
    before = bench.cells[0].soc
    bench.start(Program((discharge(0.1, 10),)))
    bench.run_until_end()
    passed_ah = (before - bench.cells[0].soc) * 4.0  # includes the turn-off tail
    assert passed_ah < 0.0005
    assert bench.results[0].progress.capacity_ah == pytest.approx(passed_ah, rel=0.05)


def test_jump_to_a_chosen_step(bench):
    bench.start(Program((RestStep(1000), discharge(), RestStep(500))))
    bench.run(5)
    runner = bench.loop.runner(0)
    with pytest.raises(ValueError):
        runner.jump_to(4)
    runner.jump_to(2)
    bench.run(5)
    assert bench.status().step_index == 2 and bench.status().phase is Phase.RESTING
    runner.jump_to(0)  # backwards too
    bench.run(5)
    assert bench.status().step_index == 0
    runner.stop()
    bench.run(3)
    with pytest.raises(RunnerStateError):
        runner.jump_to(1)


def test_a_cutoff_hit_before_any_reading_is_no_fault(bench):
    """Near empty a large pulse reaches its cutoff at once: no reading shows a current."""
    bench.cells[0].resistance_ohm = 0.1
    bench.cells[0].soc = 0.06  # 2.95 V at rest: 1 A stays above 2.8 V, 3 A does not
    bench.start(Program((discharge(1.0, 5), RestStep(2), discharge(3.0, 5), RestStep(2))))
    assert bench.run_until_end().phase is Phase.FINISHED
    assert not bench.faults
    assert bench.results[2].reason is EndReason.CUTOFF


def test_no_current_is_still_a_fault_well_above_the_cutoff(bench):
    bench.start(Program((discharge(1.0, 5), RestStep(5), discharge(3.0, 5))))
    bench.run(9)
    bench.cells[0].resistance_ohm = 10.0  # a clip came off: it stops at once, far from empty
    assert bench.run_until_end().fault.code is FaultCode.NO_CURRENT

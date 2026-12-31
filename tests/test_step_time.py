"""Step time runs from the start command to the stop command."""

import pytest
from loop_bench import LoopBench
from test_runner import after, discharge

from ebx_studio.core.c_rate import Amps
from ebx_studio.core.conditions import (
    Comparison,
    Criterion,
    EndCondition,
    Quantity,
    StepProgress,
    reached_at,
)
from ebx_studio.core.program import DischargeStep, Program, RestStep
from ebx_studio.core.run_types import EndReason, Phase


@pytest.fixture
def bench():
    return LoopBench()


def run_on_time(bench, seconds):
    """Like the worker: polls every 0.5 s, and a stop in between when it is due."""
    end = bench.clock.now + seconds
    while bench.clock.now < end and not bench.loop.runner(0).ended:
        due = bench.loop.due_in_s
        if due is not None and due <= 0.5:
            bench.clock.now += due
            bench.loop.finish_due()
        bench.run(0.5)


def test_current_flows_for_the_time_that_was_set(bench):
    before = bench.cells[0].soc
    bench.start(Program((discharge(2.0, 10.3), RestStep(2))))
    run_on_time(bench, 40)
    result = bench.results[0]
    assert result.reason is EndReason.CONDITION and not bench.faults
    assert result.progress.elapsed_s == pytest.approx(10.3, abs=0.01)
    flowed_s = (before - bench.cells[0].soc) * 4.0 * 3600 / 2.0
    # The simulated output goes off 0.05 s later than it comes on, or a poll later.
    assert flowed_s == pytest.approx(10.3, abs=0.6)


def test_a_pause_is_not_counted_and_the_rest_of_the_time_is_run(bench):
    bench.start(Program((discharge(1.0, 10),)))
    run_on_time(bench, 5)
    bench.loop.runner(0).pause()
    bench.run(30)
    paused = bench.status().progress.elapsed_s
    assert bench.status().phase is Phase.PAUSED and 4 < paused < 6
    bench.loop.runner(0).resume()
    run_on_time(bench, 40)
    assert bench.results[0].progress.elapsed_s == pytest.approx(10, abs=0.01)


def test_a_stop_that_did_not_get_through_keeps_the_time_running(bench):
    bench.start(Program((discharge(1.0, 5),)))
    bench.run(3)
    runner = bench.loop.runner(0)
    before, now = runner.status.progress.elapsed_s, bench.clock.now
    runner.stop()
    runner.sending(runner._ask_stop(now), now)
    runner.stop_not_sent()
    bench.run(1)
    assert runner.status.progress.elapsed_s >= before + 0.5


def test_finishing_on_time_takes_the_jump_of_its_condition(bench):
    steps = (DischargeStep(Amps(1), 2.8, after(3, goto=2)), RestStep(1000), RestStep(2))
    bench.start(Program(steps))
    run_on_time(bench, 60)
    assert [r.step_index for r in bench.results] == [0, 2]


def test_a_time_joined_with_something_else_is_due_only_once_that_holds():
    time_up = Criterion(Quantity.ELAPSED_S, Comparison.AT_LEAST, 10)
    low = Criterion(Quantity.VOLTAGE_V, Comparison.AT_MOST, 3.0)
    early = Criterion(Quantity.ELAPSED_S, Comparison.AT_MOST, 5)
    now = StepProgress(elapsed_s=4, voltage_v=3.2)
    assert reached_at(EndCondition((time_up,)), now) == 10
    assert reached_at(EndCondition((time_up, low)), now) is None
    assert reached_at(EndCondition((time_up, low)), StepProgress(4, voltage_v=2.9)) == 10
    assert reached_at(EndCondition((time_up, early)), now) is None
    assert reached_at(EndCondition((low,)), now) is None

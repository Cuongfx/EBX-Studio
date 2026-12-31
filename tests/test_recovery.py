"""Continue a run from its checkpoint, as after a crash."""

import dataclasses

import pytest
from loop_bench import LIMITS, LoopBench
from test_runner import discharge

from ebx_studio.app.events import OrphanStopped
from ebx_studio.app.tester_loop import TesterLoop
from ebx_studio.core.models import ChannelReading, Mode
from ebx_studio.core.program import LoopStep, Program, RestStep
from ebx_studio.core.recovery import CellCheck, check_cell, unseen_output
from ebx_studio.core.run_types import Phase
from ebx_studio.core.runner import RunnerStateError
from ebx_studio.device.profiles import EBC_X0510A
from ebx_studio.storage import json_codec


@pytest.fixture
def bench():
    return LoopBench()


def crash_and_reopen(bench, program, silence_s):
    """A new loop on the same tester, knowing only the saved checkpoint."""
    saved = json_codec.loads(json_codec.dumps(bench.loop.runner(0).checkpoint))
    bench.clock.now += silence_s
    bench.loop = TesterLoop(bench._open, EBC_X0510A, bench.events.append, bench.clock)
    bench.loop.start_program(0, program, LIMITS, checkpoint=saved)
    bench.run(3)
    return saved


@pytest.mark.parametrize("silence_s", [5, 100])
def test_totals_continue_and_include_the_unseen_part(bench, silence_s):
    program = Program((discharge(1.0, 120),))
    before = bench.cells[0].soc
    bench.start(program)
    bench.run(60)
    crash_and_reopen(bench, program, silence_s)
    status = bench.status()
    assert status.phase is Phase.PAUSED and bench.true_reading().output_off
    passed_ah = (before - bench.cells[0].soc) * 4.0
    assert status.progress.capacity_ah == pytest.approx(passed_ah, abs=0.0015)
    bench.run(60)
    assert bench.status().phase is Phase.PAUSED  # never starts by itself
    bench.loop.runner(0).resume()
    assert bench.run_until_end().phase is Phase.FINISHED
    assert bench.results[-1].progress.elapsed_s == pytest.approx(120, abs=5)


def test_loop_position_survives(bench):
    program = Program((discharge(1, 5), RestStep(5), LoopStep(0, 4)))
    bench.start(program)
    while bench.status().completed_passes != {2: 2} or bench.status().step_index != 1:
        bench.run(0.5)
    done = len(bench.results)
    crash_and_reopen(bench, program, 60)
    bench.loop.runner(0).resume()
    bench.run_until_end()
    assert done == 5 and [r.step_index for r in bench.results[done:]] == [1, 0, 1]


def test_every_moment_of_a_run_can_be_resumed():
    program = Program((discharge(1, 3), RestStep(2), discharge(0.5, 3)))
    for ticks in range(1, 32):
        bench = LoopBench()
        bench.start(program)
        bench.run(ticks / 2)
        if bench.loop.runner(0).ended:
            break
        crash_and_reopen(bench, program, 60)
        bench.loop.runner(0).resume()
        assert bench.run_until_end(max_s=60).phase is Phase.FINISHED
        assert [r.step_index for r in bench.results] == [0, 1, 2], ticks
    assert ticks > 20


def test_resume_waits_for_a_first_reading(bench):
    program = Program((discharge(),))
    bench.start(program)
    bench.run(5)
    saved = bench.loop.runner(0).checkpoint
    fresh = LoopBench()
    fresh.loop.start_program(0, program, LIMITS, checkpoint=saved)
    with pytest.raises(RunnerStateError):
        fresh.loop.runner(0).resume()


def test_output_nobody_watches_is_turned_off(bench):
    bench.start(Program((discharge(),)))
    bench.run(5)
    bench.loop = TesterLoop(bench._open, EBC_X0510A, bench.events.append, bench.clock)
    bench.run(3)
    assert bench.true_reading().output_off
    assert sum(isinstance(e, OrphanStopped) for e in bench.events) == 1


@pytest.fixture
def saved(bench):
    bench.start(Program((discharge(1.0),)))
    bench.run(20)
    return bench.loop.runner(0).checkpoint


def test_implausible_counters_are_ignored(saved):
    def now(ah):
        return ChannelReading(False, 0, 3.2, ah, ah * 3.2)

    assert unseen_output(saved, now(saved.counter_ah + 0.008))[0] == pytest.approx(28.8)
    assert unseen_output(saved, now(0)) == (0, 0, 0)  # tester was power-cycled
    assert unseen_output(saved, now(saved.counter_ah + 1)) == (0, 0, 0)  # other software


def test_cell_check(saved):
    saved = dataclasses.replace(saved, voltage_v=3.1)
    assert check_cell(saved, Mode.DISCHARGE_CC, 3.2) is CellCheck.OK
    assert check_cell(saved, Mode.DISCHARGE_CC, 2.9) is CellCheck.DIFFERENT
    assert check_cell(saved, Mode.CHARGE_CC_CV, 3.2) is CellCheck.DIFFERENT
    assert check_cell(saved, None, 3.3) is CellCheck.DIFFERENT
    assert check_cell(saved, Mode.DISCHARGE_CC, 0.0) is CellCheck.MISSING

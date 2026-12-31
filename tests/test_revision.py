"""Changing the steps of a run while it is paused."""

from dataclasses import replace

import pytest
from loop_bench import LIMITS, LoopBench
from test_runner import after, discharge

from ebx_studio.core.c_rate import Amps
from ebx_studio.core.expand import expand
from ebx_studio.core.program import ChargeStep, LoopStep, Program, RestStep
from ebx_studio.core.revision import revise
from ebx_studio.core.run_types import EndReason, Phase
from ebx_studio.core.runner import ChannelRunner, RunnerStateError
from ebx_studio.core.validation import InvalidProgramError
from ebx_studio.storage import json_codec
from ebx_studio.storage.settings import DEFAULT_CELL
from ebx_studio.ui.program.ocv_editor import new_ocv


def charge(amps=1.0, seconds=None):
    return ChargeStep(Amps(amps), 3.5, Amps(0.05), after(seconds) if seconds else ())


@pytest.fixture
def bench():
    return LoopBench()


def paused(bench, steps, run_s=10):
    bench.start(Program(steps, 4.0))
    bench.run(run_s)
    bench.loop.runner(0).pause()
    bench.run(4)
    assert bench.status().phase is Phase.PAUSED
    return bench.loop.runner(0)


def change(bench, steps, came_from, resume_at):
    runner = bench.loop.runner(0)
    revision = revise(runner.program, steps, came_from)
    program = revision.program
    target = program.first_index(program.latest_start + resume_at)
    bench.loop.change_program(0, revision, target)
    return program


def test_another_current_goes_on_counting(bench):
    runner = paused(bench, (discharge(1.0, 30), RestStep(5)))
    before = runner.status.progress
    assert before.elapsed_s > 5
    change(bench, (discharge(2.0, 30), RestStep(5)), (0, 1), 0)
    assert runner.status.progress == before and runner.status.step_index == 2
    runner.resume()
    bench.run(5)
    assert bench.samples()[-1].reading.current_a == pytest.approx(-2.0)
    assert bench.run_until_end().phase is Phase.FINISHED
    first, _ = bench.results
    assert first.reason is EndReason.CONDITION and first.step_index == 2
    assert first.progress.elapsed_s == pytest.approx(30, abs=1)
    assert not bench.faults


def test_another_kind_starts_from_zero_and_keeps_what_was_done(bench):
    runner = paused(bench, (discharge(1.0, 30), RestStep(5)))
    done = runner.status.progress.capacity_ah
    change(bench, (charge(1.0, 10), RestStep(5)), (0, 1), 0)
    assert not bench.true_reading().running  # nothing flows before resume
    runner.resume()
    bench.run(6)
    assert bench.samples()[-1].reading.current_a == pytest.approx(1.0)
    assert bench.run_until_end().phase is Phase.FINISHED
    left, new, _ = bench.results
    assert (left.step_index, left.reason) == (0, EndReason.CHANGED)
    assert left.progress.capacity_ah == pytest.approx(done)
    assert (new.step_index, new.reason) == (2, EndReason.CONDITION)
    assert new.progress.elapsed_s == pytest.approx(10, abs=1)


def test_steps_can_be_added_in_front_and_the_run_can_go_on_elsewhere(bench):
    runner = paused(bench, (discharge(1.0, 30), RestStep(5)))
    program = change(bench, (RestStep(3), discharge(1.0, 30), RestStep(7)), (None, 0, 1), 2)
    assert program.latest == (RestStep(3), discharge(1.0, 30), RestStep(7))
    assert program.number(4) == 3 and program.version_length(4) == 3
    runner.resume()
    assert bench.run_until_end().phase is Phase.FINISHED
    assert [r.step_index for r in bench.results] == [0, 4]


def test_loops_keep_their_passes_and_find_their_steps(bench):
    steps = (RestStep(3), discharge(1.0, 5), LoopStep(0, 3))
    bench.start(Program(steps, 4.0))
    while len(bench.results) < 3:  # into the second pass
        bench.run(0.5)
    bench.run(4)
    runner = bench.loop.runner(0)
    runner.pause()
    bench.run(4)
    assert runner.status.completed_passes == {2: 1}
    steps = (RestStep(1), RestStep(3), discharge(0.5, 5), LoopStep(1, 3))
    change(bench, steps, (None, 0, 1, 2), 2)
    assert runner.status.completed_passes == {6: 1}
    runner.resume()
    assert bench.run_until_end().phase is Phase.FINISHED
    assert [r.step_index for r in bench.results[3:]] == [5, 4, 5]


def test_edits_of_edits_and_steps_that_change_places():
    running = Program((RestStep(3), discharge(1.0, 5)), 4.0)
    revision = revise(running, (discharge(1.0, 5), RestStep(3)), (1, 0))
    assert revision.moved == {1: 2, 0: 3}
    again = revise(revision.program, (RestStep(4),), (1,))
    assert again.moved == {3: 4} and again.program.revisions == (0, 2, 4)


def test_an_unchanged_block_goes_on_and_an_edited_one_starts_over():
    ocv = new_ocv(DEFAULT_CELL)
    running = expand(Program((RestStep(3), ocv), 4.0))
    slower = replace(ocv, sample_every_s=10.0)
    same = revise(running, (slower,), (1,))
    parts = len(running.steps) - 1
    assert same.moved == {1 + n: len(running.steps) + n for n in range(parts)}
    other = revise(running, (replace(ocv, min_voltage_v=2.5),), (1,))
    assert other.moved == {}


def test_a_second_change_and_a_restart_of_the_app(bench):
    runner = paused(bench, (discharge(1.0, 60),))
    change(bench, (discharge(2.0, 60),), (0,), 0)
    change(bench, (discharge(0.5, 60), RestStep(5)), (0, None), 0)
    bench.run(1)
    program = json_codec.loads(json_codec.dumps(runner.program))
    assert program == runner.program
    restored = ChannelRunner.restored(program, LIMITS, runner.checkpoint)
    assert restored.command.current_a == 0.5
    assert restored.status.progress.elapsed_s == runner.status.progress.elapsed_s


def test_it_is_only_possible_in_a_pause_and_with_valid_steps(bench):
    bench.start(Program((discharge(1.0, 30),), 4.0))
    bench.run(5)
    with pytest.raises(RunnerStateError):
        change(bench, (discharge(2.0, 30),), (0,), 0)
    bench.loop.runner(0).pause()
    bench.run(4)
    with pytest.raises(InvalidProgramError):
        change(bench, (discharge(9.0, 30),), (0,), 0)
    assert bench.loop.runner(0).program.revisions == ()


def test_another_step_can_be_chosen_in_a_pause(bench):
    runner = paused(bench, (discharge(1.0, 30), RestStep(5), charge(1.0, 5)))
    runner.jump_to(2)
    bench.run(5)
    assert runner.status.phase is Phase.PAUSED
    runner.resume()
    assert bench.run_until_end().phase is Phase.FINISHED
    assert [(r.step_index, r.reason) for r in bench.results] == [
        (0, EndReason.SKIPPED),
        (2, EndReason.CONDITION),
    ]

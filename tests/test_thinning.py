from datetime import UTC, datetime, timedelta

import pytest
from loop_bench import LIMITS, LoopBench
from test_runner import discharge

from ebx_studio.app.events import ChannelSampled
from ebx_studio.app.recorder import Recorder
from ebx_studio.app.thinning import SampleThinner
from ebx_studio.core import program_edit
from ebx_studio.core.conditions import StepProgress
from ebx_studio.core.models import ChannelReading
from ebx_studio.core.program import LoopStep, Program, RestStep
from ebx_studio.core.run_types import Phase, RunStatus
from ebx_studio.core.validation import IssueCode, validate
from ebx_studio.device.profiles import EBC_X0510A
from ebx_studio.storage import json_codec


class Saved:
    """Stands in for the database writer and counts what is saved."""

    def __init__(self):
        self.jobs = []

    def post(self, job):
        self.jobs.append(job.args)

    def of(self, name):
        return [arguments for job, arguments in self.jobs if job.__name__ == name]


def record(steps, seconds):
    bench = LoopBench()
    bench.loop.start_program(0, Program(steps), LIMITS, run_id=1)
    bench.run(seconds)
    saved = Saved()
    recorder = Recorder("T", saved)
    for event in bench.events:
        recorder.handle(event)
    return bench, saved


def test_each_step_is_saved_at_its_own_interval():
    steps = (RestStep(60, 10), RestStep(20), RestStep(60, 5))
    bench, saved = record(steps, 150)
    assert bench.status().phase is Phase.FINISHED
    times = {0: [], 1: [], 2: []}
    for _, _, _, status in saved.of("add_sample"):
        if status.phase is Phase.RESTING:
            times[status.step_index].append(status.progress.elapsed_s)
    for index, gap in ((0, 10), (1, 0.5), (2, 5)):
        gaps = [b - a for a, b in zip(times[index], times[index][1:], strict=False)]
        assert gaps[:-1] == pytest.approx([gap] * (len(gaps) - 1), abs=0.01), index
    # The end of a step is saved although no sample was due.
    assert times[0][-1] == pytest.approx(60, abs=0.6)


def test_a_long_interval_never_hides_the_position_for_resuming():
    _, saved = record((discharge(1, 100),), 30)
    every = len(saved.of("save_checkpoint"))
    _, thinned = record(program_edit.sample_all((discharge(1, 100),), 60), 30)
    assert len(thinned.of("save_checkpoint")) == every
    assert len(thinned.of("add_sample")) < 6 < len(saved.of("add_sample"))


def test_uneven_readings_do_not_drift():
    thinner, kept = SampleThinner(), []
    start = datetime(2026, 1, 1, tzinfo=UTC)
    for number in range(400):
        elapsed = number * 0.5 + (0.09 if number % 3 else -0.09)
        status = RunStatus(Phase.RUNNING, 0, {}, StepProgress(elapsed_s=elapsed), None)
        event = ChannelSampled(
            start + timedelta(seconds=elapsed), 0, ChannelReading, 1, status, None, 2.0
        )
        kept += [e.run.progress.elapsed_s for e in thinner.keep(event)]
    assert len(kept) == 100
    assert kept[-1] == pytest.approx(198, abs=0.2)


def test_saved_programs_keep_it_and_old_ones_still_load():
    program = Program(program_edit.sample_all((RestStep(5), discharge(), LoopStep(0, 2)), 30))
    text = json_codec.dumps(program)
    assert json_codec.loads(text) == program
    old = text.replace(', "sample_every_s": 30', "")
    assert "sample_every_s" not in old
    assert json_codec.loads(old).steps[0].sample_every_s is None


def test_sampling_must_be_above_zero():
    issues = validate(Program((RestStep(5, 0),)), LIMITS, EBC_X0510A.hardware_limits)
    assert [issue.code for issue in issues] == [IssueCode.SAMPLING_INVALID]

"""The Ah on a channel card: all that was moved since the start."""

from datetime import datetime

import pytest

from ebx_studio.app.events import ChannelSampled, StepFinished
from ebx_studio.core.conditions import StepProgress
from ebx_studio.core.models import ChannelReading
from ebx_studio.core.run_types import EndReason, Phase, RunStatus, StepResult
from ebx_studio.ui.live_store import LiveStore, Past, Trace

NOW = datetime(2027, 1, 1)


def sampled(run_id: int, phase: Phase, step: int, ah: float) -> ChannelSampled:
    status = RunStatus(phase, step, {}, StepProgress(10.0, ah), None)
    reading = ChannelReading(False, 0.0, 3.3, 0.0, 0.0)
    return ChannelSampled(NOW, 0, reading, run_id, status, None, None)


def ended(step: int, ah: float) -> StepResult:
    return StepResult(step, {}, EndReason.CONDITION, StepProgress(10.0, ah))


def test_charge_and_discharge_add_up_and_the_last_step_counts_once():
    store = LiveStore()
    total = lambda: store.channel("T", 0).total_ah  # noqa: E731
    store._apply("T", sampled(1, Phase.RUNNING, 0, 0.2))
    assert total() == pytest.approx(0.2)
    store._apply("T", StepFinished(NOW, 0, 1, ended(0, 0.3)))
    store._apply("T", sampled(1, Phase.RUNNING, 1, 0.1))
    assert total() == pytest.approx(0.4)
    store._apply("T", StepFinished(NOW, 0, 1, ended(1, 0.5)))
    store._apply("T", sampled(1, Phase.FINISHED, 2, 0.5))
    assert total() == pytest.approx(0.8)
    store._apply("T", sampled(2, Phase.RUNNING, 0, 0.0))  # a new run starts at zero
    assert total() == 0


def test_a_restored_run_goes_on_from_what_was_saved():
    store = LiveStore()
    store.set_past(1, Past(Trace(), [ended(0, 0.3), ended(1, 0.2)]))
    store._apply("T", sampled(1, Phase.PAUSED, 2, 0.1))
    assert store.channel("T", 0).total_ah == pytest.approx(0.6)

"""The real thread, on a clock that runs 20 times faster than real time."""

import time

import pytest
from loop_bench import LIMITS
from test_runner import discharge

from ebx_studio.app.events import ChannelFaulted, StepFinished
from ebx_studio.app.tester_loop import TesterLoop
from ebx_studio.app.worker import TesterWorker
from ebx_studio.core.faults import FaultCode
from ebx_studio.core.program import Program
from ebx_studio.core.runner import RunnerStateError
from ebx_studio.device.profiles import EBC_X0510A
from ebx_studio.device.sim_cell import SimCell
from ebx_studio.device.simulator import SimulatedTester

SPEED = 20


def fast_clock():
    return time.monotonic() * SPEED


class Rig:
    def __init__(self, name="A"):
        self.tester = SimulatedTester(EBC_X0510A, [SimCell()] * 1 + [None] * 7, fast_clock)
        self.events = []
        self.loop = TesterLoop(
            lambda: self.tester, EBC_X0510A, self.events.append, clock=fast_clock
        )
        self.worker = TesterWorker(self.loop, name, period_s=0.5 / SPEED)
        self.worker.start()

    def start_discharge(self):
        program = Program((discharge(),))
        self.worker.submit(lambda loop: loop.start_program(0, program, LIMITS)).result(2)
        deadline = time.monotonic() + 3
        while not self.output_on:
            assert time.monotonic() < deadline
            time.sleep(0.01)

    @property
    def output_on(self):
        return self.tester._channels[0].active


@pytest.fixture
def rig():
    rig = Rig()
    yield rig
    if rig.worker._thread.is_alive():
        rig.worker.shutdown()


def test_shutdown_turns_the_output_off(rig):
    rig.start_discharge()
    assert rig.worker.shutdown() is True
    assert not rig.output_on
    with pytest.raises(RuntimeError):
        rig.worker.submit(lambda loop: None)


def test_two_testers_run_side_by_side(rig):
    other = Rig("B")
    rig.start_discharge()
    other.start_discharge()
    assert rig.worker.shutdown()
    assert other.output_on
    assert other.worker.shutdown()


def test_request_errors_reach_the_caller(rig):
    with pytest.raises(RunnerStateError):
        rig.worker.submit(lambda loop: loop.runner(5)).result(2)


def test_a_bug_in_the_loop_stops_the_output(rig):
    rig.start_discharge()

    def broken(client, readings):
        raise ZeroDivisionError

    rig.loop._handle = broken
    rig.worker._thread.join(3)
    faults = [e.fault.code for e in rig.events if isinstance(e, ChannelFaulted)]
    assert faults == [FaultCode.INTERNAL_ERROR]
    time.sleep(0.1)
    rig.tester._advance()
    assert not rig.output_on


class SlowLoop:
    """Only what the thread needs; each poll takes a while, as on a real port."""

    may_have_output, all_off, due_in_s = False, True, None

    def __init__(self, poll_s):
        self.poll_s, self.polls = poll_s, []

    def tick(self):
        self.polls.append(time.monotonic())
        time.sleep(self.poll_s)

    def stop_all(self):
        pass

    close = stop_all


def test_a_timed_step_is_stopped_on_time_and_not_at_the_next_poll():
    tester = SimulatedTester(EBC_X0510A, [SimCell()] + [None] * 7)
    starts, ends, events = [], [], []
    loop = TesterLoop(lambda: tester, EBC_X0510A, events.append)
    worker = TesterWorker(loop, "timed", period_s=0.5)
    start, stop = loop._start, loop._stop

    def noting_start(client, channel, action):
        starts.append(time.monotonic())
        start(client, channel, action)

    def noting_stop(client, channels):
        ends.extend(time.monotonic() for _ in channels)
        stop(client, channels)

    loop._start, loop._stop = noting_start, noting_stop
    worker.start()
    program = Program((discharge(seconds=2.2), discharge(seconds=2.4)))
    worker.submit(lambda loop: loop.start_program(0, program, LIMITS)).result(2)
    deadline = time.monotonic() + 15
    while not worker.submit(lambda loop: loop.runner(0).ended).result(2):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    worker.shutdown()
    assert ends[0] - starts[0] == pytest.approx(2.2, abs=0.08)
    assert ends[1] - starts[1] == pytest.approx(2.4, abs=0.08)
    results = [e.result.progress.elapsed_s for e in events if isinstance(e, StepFinished)]
    assert results == pytest.approx([2.2, 2.4], abs=0.08)


def test_the_time_a_poll_takes_is_part_of_the_period():
    loop = SlowLoop(poll_s=0.06)
    worker = TesterWorker(loop, "slow", period_s=0.1)
    worker.start()
    time.sleep(1.2)
    worker.shutdown()
    polls = loop.polls[:9]
    assert 0.095 <= (polls[-1] - polls[0]) / 8 < 0.14  # 0.16 if it were added


def test_a_request_is_served_even_when_polls_take_longer_than_the_period():
    worker = TesterWorker(SlowLoop(poll_s=0.05), "late", period_s=0.01)
    worker.start()
    try:
        assert worker.submit(lambda loop: "served").result(1) == "served"
    finally:
        worker.shutdown()


class ChainLoop(SlowLoop):
    """Eight steps end 0.13 s apart, and each takes a message of its own to stop."""

    def __init__(self, apart_s=0.13, stop_s=0.06):
        super().__init__(poll_s=0.05)
        self.stop_s, self.polls, self.late = stop_s, [], []
        self.due = [time.monotonic() + 0.8 + apart_s * n for n in range(8)]

    def tick(self):
        super().tick()
        self.polls.append(time.monotonic())

    @property
    def due_in_s(self):
        return max(0.0, self.due[0] - time.monotonic()) if self.due else None

    def finish_due(self):
        self.late.append(time.monotonic() - self.due.pop(0))
        time.sleep(self.stop_s)


@pytest.mark.parametrize("apart_s", [0.0, 0.05, 0.3])
@pytest.mark.parametrize("stop_s", [0.1, 0.3, 0.6])
def test_slow_stops_never_end_the_polling(apart_s, stop_s):
    """With a stop slower than the period, the thread once spun for ever between a
    poll that was too late and a step that was due, and did neither."""
    loop = ChainLoop(apart_s, stop_s)
    worker = TesterWorker(loop, "slow stops", period_s=0.25)
    worker.start()
    deadline = time.monotonic() + 10
    while loop.due and time.monotonic() < deadline:
        time.sleep(0.02)
    time.sleep(1.5)
    worker.shutdown()
    assert not loop.due
    assert max(b - a for a, b in zip(loop.polls, loop.polls[1:], strict=False)) < 0.7 + stop_s


def test_steps_ending_one_after_another_do_not_hold_up_the_readings():
    loop = ChainLoop()
    worker = TesterWorker(loop, "chain", period_s=0.25)
    worker.start()
    time.sleep(2.5)
    worker.shutdown()
    assert len(loop.late) == 8 and max(loop.late) < 0.15
    assert max(b - a for a, b in zip(loop.polls, loop.polls[1:], strict=False)) < 0.7

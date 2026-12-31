import pytest
from loop_bench import LoopBench
from test_runner import discharge

from ebx_studio.app.events import LinkState
from ebx_studio.core.faults import FaultCode
from ebx_studio.core.program import Program, RestStep
from ebx_studio.core.run_types import Phase
from ebx_studio.core.runner import RunnerStateError
from ebx_studio.device.errors import ReplyTimeoutError


@pytest.fixture
def bench():
    return LoopBench()


def test_short_unplug_carries_on(bench):
    """As in hardware step 7b."""
    bench.start(Program((discharge(1.0, 60),)))
    bench.run(20)
    bench.tester.unplugged = True
    bench.run(11.5)
    assert bench.links[-1] is LinkState.LOST
    bench.tester.unplugged = False
    bench.run(3)
    assert bench.links[-1] is LinkState.CONNECTED
    assert bench.samples()[-1].reading.current_a == pytest.approx(-1.0)
    assert bench.run_until_end().phase is Phase.FINISHED
    progress = bench.results[0].progress
    assert progress.elapsed_s == pytest.approx(60, abs=1)
    assert progress.capacity_ah == pytest.approx(60 / 3600, abs=0.0015)


def test_long_unplug_is_a_fault(bench):
    """As in hardware step 7c."""
    bench.start(Program((discharge(),)))
    bench.run(10)
    bench.tester.unplugged = True
    bench.run(62)
    bench.tester.unplugged = False
    bench.run(3)
    assert bench.faults == [FaultCode.LINK_LOST]
    assert bench.status().phase is Phase.FAULT


def test_unplug_during_a_rest_carries_on(bench):
    bench.start(Program((RestStep(100), discharge(1, 5))))
    bench.run(10)
    bench.tester.unplugged = True
    bench.run(62)
    bench.tester.unplugged = False
    assert bench.run_until_end().phase is Phase.FINISHED


def test_a_few_bad_replies_are_ignored(bench):
    bench.start(Program((discharge(1, 20),)))
    bench.run(5)
    bench.tester.replies_to_corrupt = 2
    bench.run(3)
    bench.tester.replies_to_drop = 2
    assert bench.run_until_end().phase is Phase.FINISHED
    assert bench.links == [LinkState.CONNECTED]


@pytest.mark.parametrize("kind", ["replies_to_drop", "replies_to_corrupt"])
def test_blind_channel_is_stopped(bench, kind):
    """Requests arrive but replies do not, so the tester would run forever."""
    bench.start(Program((discharge(),)))
    bench.run(5)
    setattr(bench.tester, kind, 10**6)
    bench.run(14)
    assert bench.true_reading().output_off
    assert len(bench.faults) == 1
    setattr(bench.tester, kind, 0)
    bench.run(5)
    assert bench.status().phase is Phase.FAULT


@pytest.mark.parametrize("delivered", [True, False])
def test_lost_reply_to_a_start(bench, delivered):
    bench.run(1)
    original = bench.tester.exchange
    lost = []

    def exchange(request, size):
        if request[4] == 0x33 and not lost:
            lost.append(request)
            if delivered:
                original(request, size)
            raise ReplyTimeoutError("lost")
        return original(request, size)

    bench.tester.exchange = exchange
    bench.start(Program((discharge(1, 10),)))
    status = bench.run_until_end()
    assert lost
    if delivered:
        assert status.phase is Phase.FINISHED
    else:
        assert status.fault.code is FaultCode.NO_CURRENT


def test_lost_stop_is_repeated(bench):
    bench.start(Program((discharge(),)))
    bench.run(5)
    bench.loop.runner(0).stop()
    original = bench.tester.exchange
    dropped = []

    def exchange(request, size):
        if request[4] == 0x66 and len(dropped) < 2:
            dropped.append(request)
            raise ReplyTimeoutError("lost")
        return original(request, size)

    bench.tester.exchange = exchange
    bench.run(4)
    assert len(dropped) == 2
    assert bench.status().phase is Phase.STOPPED and bench.true_reading().output_off


def test_eight_channels_are_independent():
    bench = LoopBench(cell_count=8)
    for channel in range(8):
        bench.start(Program((discharge(0.5 + channel / 10, 30),)), channel)
    bench.run(8)
    bench.tester._channels[2].cell = None
    for channel in range(8):
        phase = bench.run_until_end(channel).phase
        assert phase is (Phase.FAULT if channel == 2 else Phase.FINISHED)
    for channel in (0, 7):
        lowest = min(s.reading.current_a for s in bench.samples(channel))
        assert lowest == pytest.approx(-(0.5 + channel / 10))


def test_busy_channel_refuses_a_second_program(bench):
    bench.start(Program((discharge(),)))
    with pytest.raises(RunnerStateError):
        bench.start(Program((discharge(),)))


def test_wrong_device_gets_no_commands(bench):
    original = bench.tester.exchange
    sent = []

    def exchange(request, size):
        sent.append(request)
        reply = bytearray(original(request, size))
        if request[2] == 0:
            reply[5] ^= 1
            reply[-2] ^= 1
        return bytes(reply)

    bench.tester.exchange = exchange
    bench.start(Program((discharge(),)))
    bench.run(30)
    bench.loop.close()
    assert bench.links == [LinkState.WRONG_DEVICE]
    assert all(request[2] == 0 for request in sent)

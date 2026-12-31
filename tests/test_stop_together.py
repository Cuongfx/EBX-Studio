"""Stopping several channels with one message, and what happens when that fails."""

import pytest
from loop_bench import LoopBench
from test_revision import charge

from ebx_studio.app.events import OrphanStopped
from ebx_studio.core.faults import FaultCode
from ebx_studio.core.program import Program
from ebx_studio.core.run_types import Phase
from ebx_studio.device import codec, frame
from ebx_studio.device.errors import LinkError, ReplyTimeoutError

_SIZES = {codec.READ: 1, codec.RUN: 8, codec.STOP: 2}


def stops_in(request: bytes) -> list[int]:
    """The channels a request asks to stop."""
    parsed = frame.parse(request)
    if parsed.kind != frame.KIND_CHANNELS:
        return []
    found, position = [], 0
    for channel in range(8):
        kind = parsed.payload[position]
        found += [channel] if kind == codec.STOP else []
        position += _SIZES[kind]
    return found


class Wire:
    """Sees every message, and may answer those that stop several channels itself."""

    def __init__(self, bench: LoopBench, joined=None) -> None:
        self.stops: list[list[int]] = []
        self._original = bench.tester.exchange
        self._joined = joined
        bench.tester.exchange = self.exchange

    def exchange(self, request: bytes, size: int) -> bytes:
        stops = stops_in(request)
        if stops:
            self.stops.append(stops)
        if len(stops) > 1 and self._joined:
            return self._joined(self._original, request, size, stops)
        return self._original(request, size)


def running_bench() -> LoopBench:
    bench = LoopBench(cell_count=8)
    for channel in range(8):
        bench.start(Program((charge(1, 3000),)), channel=channel)
    bench.run(6)
    assert all(bench.status(c).phase is Phase.RUNNING for c in range(8))
    return bench


def test_stop_all_is_one_message():
    bench = running_bench()
    wire = Wire(bench)
    bench.loop.stop_all()
    assert wire.stops == [list(range(8))]
    bench.run(4)
    # The runners ask once more at the next poll, also with one message.
    assert wire.stops == [list(range(8))] * 2
    assert all(bench.status(c).phase is Phase.STOPPED for c in range(8))
    assert bench.loop.all_off


def test_steps_that_end_together_stop_with_one_message():
    bench = LoopBench(cell_count=8)
    for channel in range(8):
        bench.start(Program((charge(1, 20),)), channel=channel)
    bench.run(6)
    wire = Wire(bench)
    bench.clock.now += 20
    bench.loop.finish_due()
    assert wire.stops == [list(range(8))]
    bench.run(4)
    assert all(bench.status(c).phase is Phase.FINISHED for c in range(8))


def _no_reply(original, request, size, stops):
    raise ReplyTimeoutError("not understood")


def _refused(original, request, size, stops):
    """Channels from the third on do not obey, and say so."""
    parsed = frame.parse(original(request, size))
    payload = b"".join(
        bytes([codec.STOP, codec.ACCEPTED if n < 2 else 0]) for n in range(len(stops))
    )
    return frame.build(frame.Frame(parsed.address, parsed.kind, payload))


@pytest.mark.parametrize(("joined", "left"), [(_no_reply, range(8)), (_refused, range(2, 8))])
def test_channels_that_did_not_acknowledge_are_stopped_one_by_one(joined, left):
    bench = running_bench()
    wire = Wire(bench, joined)
    bench.loop.stop_all()
    assert wire.stops == [list(range(8)), *([c] for c in left)]
    bench.run(4)
    assert bench.loop.all_off


def test_acknowledged_but_still_running_is_stopped_alone_without_a_fault():
    def ignored(original, request, size, stops):
        payload = bytes([codec.STOP, codec.ACCEPTED]) * len(stops)
        return frame.build(frame.Frame(0, frame.KIND_CHANNELS, payload))

    bench = running_bench()
    wire = Wire(bench, ignored)
    bench.loop.stop_all()
    bench.run(8)
    assert [[c] in wire.stops for c in range(8)] == [True] * 8
    assert all(bench.status(c).phase is Phase.STOPPED for c in range(8))
    assert bench.loop.all_off


def test_a_lost_link_is_not_tried_eight_more_times():
    def gone(original, request, size, stops):
        raise LinkError("gone")

    bench = running_bench()
    wire = Wire(bench, gone)
    bench.loop.stop_all()
    assert len(wire.stops) == 1


def test_an_output_nobody_started_is_stopped_with_the_others():
    bench = running_bench()
    bench.loop._runners[3] = None
    for channel in (0, 1):
        bench.loop.runner(channel).fail(FaultCode.LINK_LOST)
    wire = Wire(bench)
    bench.run(3)
    assert wire.stops[0] == [0, 1, 3]
    assert [e.channel for e in bench.events if isinstance(e, OrphanStopped)] == [3]
    assert all(bench.status(c).phase is Phase.RUNNING for c in (2, 4, 5, 6, 7))


@pytest.mark.parametrize("chosen", [[2], [1, 4, 6]])
def test_only_the_chosen_channels_stop(chosen):
    bench = running_bench()
    wire = Wire(bench)
    for channel in chosen:
        bench.loop.runner(channel).stop()
    bench.run(5)
    assert wire.stops == [chosen]
    for channel in range(8):
        stopped = channel in chosen
        assert bench.status(channel).phase is (Phase.STOPPED if stopped else Phase.RUNNING)
        assert bench.true_reading(channel).output_off is stopped

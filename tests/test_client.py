import pytest

from ebx_studio.core.models import ChargeCommand, DischargeCommand, Mode
from ebx_studio.device.errors import (
    ChannelNotIdleError,
    CommandLimitError,
    FrameError,
    LinkError,
    ReplyTimeoutError,
)

DISCHARGE = DischargeCommand(0.5, 2.8)
CHARGE = ChargeCommand(1.0, 3.5, 0.05)


def test_identify(bench):
    assert bench.client.identify().type_code == 0x18


def test_discharge_is_negative_and_charge_positive(bench):
    bench.client.start(0, DISCHARGE)
    assert bench.run(3).current_a == pytest.approx(-0.5)
    bench.client.stop(0)
    bench.run(2)
    bench.client.start(0, CHARGE)
    assert bench.run(3).current_a == pytest.approx(1.0)


def test_changing_current_the_right_way(bench):
    bench.client.start(0, DISCHARGE)
    bench.run(4)
    bench.client.stop(0)
    while not bench.client.can_start(0):
        bench.run(0.5)
    bench.client.start(0, DischargeCommand(0.2, 2.8))
    assert bench.run(3).current_abs_a == pytest.approx(0.2)


def test_start_needs_a_poll_first(bench):
    with pytest.raises(ChannelNotIdleError):
        bench.new_client().start(0, DISCHARGE)


def test_start_is_refused_while_running(bench):
    bench.client.start(0, DISCHARGE)
    bench.run(3)
    with pytest.raises(ChannelNotIdleError):
        bench.client.start(0, DISCHARGE)


def test_a_reading_right_after_start_does_not_count_as_off(bench):
    bench.client.start(0, DISCHARGE)
    bench.wait(0.2)
    assert bench.client.poll()[0].output_off  # not on yet
    assert not bench.client.can_start(0)


def test_stop_right_after_start_still_waits(bench):
    bench.client.start(0, DISCHARGE)
    bench.wait(0.1)
    bench.client.stop(0)
    bench.wait(0.1)
    bench.client.poll()
    assert not bench.client.can_start(0)
    bench.run(2)
    assert bench.client.can_start(0)


def test_refused_command_sends_nothing(bench):
    with pytest.raises(CommandLimitError):
        bench.client.start(0, DischargeCommand(11, 2.8))
    assert bench.run(3).output_off
    assert bench.client.can_start(0)


def test_lost_start_reply_leaves_the_channel_not_startable(bench):
    bench.tester.replies_to_drop = 1
    with pytest.raises(ReplyTimeoutError):
        bench.client.start(0, DISCHARGE)
    reading = bench.run(3)
    assert reading.running and reading.current_a == pytest.approx(-0.5)
    assert not bench.client.can_start(0)


def test_corrupt_reply_is_an_error(bench):
    bench.tester.replies_to_corrupt = 1
    with pytest.raises(FrameError):
        bench.client.poll()


def test_unplugged_is_a_link_error(bench):
    bench.tester.unplugged = True
    with pytest.raises(LinkError):
        bench.client.poll()


def test_stop_all_keeps_going_after_a_failure(bench):
    bench.client.start(0, DISCHARGE)
    bench.run(3)
    bench.tester.replies_to_drop = 2  # the message for all, then the one for channel 0
    assert list(bench.client.stop_all()) == [0]
    assert bench.run(2).output_off


def test_direction_is_unknown_after_reconnect_until_restored(bench):
    bench.client.start(0, DISCHARGE)
    bench.run(3)
    client = bench.new_client()
    assert client.poll()[0].current_a is None
    client.restore_mode(0, Mode.DISCHARGE_CC)
    assert client.poll()[0].current_a == pytest.approx(-0.5)


def test_discharge_stops_at_its_cutoff(bench):
    bench.cell.soc = 0.10
    bench.client.start(0, DischargeCommand(4, 2.8))
    reading = bench.run(300)
    assert reading.output_off and reading.capacity_ah > 0


def test_charge_tapers_then_stops(bench):
    bench.cell.soc = 0.95
    bench.client.start(0, CHARGE)
    assert bench.run(3).current_a == pytest.approx(1.0)
    seen = []
    for _ in range(4000):
        reading = bench.run(0.5)
        seen.append(reading.current_abs_a)
        assert reading.voltage_v <= 3.5005
        if reading.output_off:
            break
    assert reading.output_off
    assert any(0.05 < amps < 0.9 for amps in seen)

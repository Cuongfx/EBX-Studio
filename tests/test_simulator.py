"""The simulator must repeat what docs/TEST_LOG.md records from the real tester."""

import pytest

from ebx_studio.core.models import DischargeCommand
from ebx_studio.device import codec, frame
from ebx_studio.device.profiles import EBC_X0510A as X0510


def send_raw(bench, block):
    """Bypass the client's guard, as the early hardware tests did."""
    payload = block + codec.READ_BLOCK * 7
    bench.tester.exchange(frame.build(frame.Frame(0, 1, payload)), 78)


def run_block(current_a):
    return codec.encode_run(DischargeCommand(current_a, 2.8), X0510)


def test_step_6d_start_while_running_keeps_the_old_current(bench):
    send_raw(bench, run_block(0.2))
    before = bench.run(4)
    send_raw(bench, run_block(1.0))
    assert bench.client.poll()[0].capacity_ah == 0
    after = bench.run(4)
    assert before.current_abs_a == after.current_abs_a == pytest.approx(0.2)


def test_step_6d_stop_then_immediate_start_keeps_the_old_current(bench):
    send_raw(bench, run_block(0.2))
    bench.run(4)
    send_raw(bench, codec.STOP_BLOCK)
    bench.wait(0.4)
    send_raw(bench, run_block(0.5))
    assert bench.run(4).current_abs_a == pytest.approx(0.2)


def test_run_flag_clears_before_the_current(bench):
    send_raw(bench, run_block(0.2))
    bench.run(4)
    send_raw(bench, codec.STOP_BLOCK)
    bench.wait(0.4)
    reading = bench.client.poll()[0]
    assert not reading.running and reading.current_abs_a > 0 and not reading.output_off


@pytest.mark.parametrize(("silence_s", "still_running"), [(11.8, True), (62, False)])
def test_steps_7b_7c_silence(bench, silence_s, still_running):
    send_raw(bench, run_block(0.2))
    bench.run(16)
    bench.tester.unplugged = True
    bench.wait(silence_s)
    bench.tester.unplugged = False
    reading = bench.client.poll()[0]
    assert reading.running is still_running
    if not still_running:
        assert reading.output_off
        assert reading.energy_wh == pytest.approx(0.008, abs=0.001)  # 7c showed 8 mWh


def test_empty_slot_never_runs(bench):
    payload = codec.READ_BLOCK + run_block(0.2) + codec.READ_BLOCK * 6
    bench.tester.exchange(frame.build(frame.Frame(0, 1, payload)), 78)
    bench.run(3)
    assert bench.client.poll()[1].output_off

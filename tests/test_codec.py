import math

import pytest

from ebx_studio.core.models import ChannelReading, ChargeCommand, DischargeCommand
from ebx_studio.device import codec, frame
from ebx_studio.device.errors import CommandLimitError, FrameError
from ebx_studio.device.profiles import EBC_X0510A as X0510

EMPTY = "55 00 00 00 00 00 00 00 00 00 "


@pytest.mark.parametrize(
    ("command", "block"),
    [
        (DischargeCommand(0.10, 2.80), "33 10 00 0A 01 28 00 00"),
        (DischargeCommand(0.20, 2.80), "33 10 00 14 01 28 00 00"),
        (DischargeCommand(1.00, 2.80), "33 10 00 64 01 28 00 00"),
        (ChargeCommand(0.10, 3.50, 0.02), "33 11 00 0A 01 6E 00 02"),
    ],
)
def test_run_blocks_match_what_the_tester_accepted(command, block):
    raw = bytes.fromhex(block)
    assert codec.encode_run(command, X0510) == raw
    assert codec.decode_run(raw, X0510) == command


def test_voltage_limits_round_to_the_safe_side():
    charge = codec.encode_run(ChargeCommand(1, 3.656, 0.1), X0510)
    discharge = codec.encode_run(DischargeCommand(1, 2.501), X0510)
    assert frame.decode_word(charge[4:6]) == 365
    assert frame.decode_word(discharge[4:6]) == 251


def test_every_exact_voltage_step_is_kept():
    for step in range(1, 456):
        volts = step / 100
        assert frame.decode_word(codec.encode_run(ChargeCommand(1, volts, 0.1), X0510)[4:6]) == step
        assert frame.decode_word(codec.encode_run(DischargeCommand(1, volts), X0510)[4:6]) == step


@pytest.mark.parametrize(
    "command",
    [
        DischargeCommand(10.01, 2.8),
        DischargeCommand(0, 2.8),
        DischargeCommand(-1, 2.8),
        DischargeCommand(math.nan, 2.8),
        DischargeCommand(1, 0),
        DischargeCommand(1, math.nan),
        ChargeCommand(1, 4.56, 0.1),
        ChargeCommand(1, 3.6, 0),
        ChargeCommand(1, 3.6, 1.1),
    ],
)
def test_commands_outside_the_limits_are_refused(command):
    with pytest.raises(CommandLimitError):
        codec.encode_run(command, X0510)


def test_real_readings():
    # Last blocks seen in step 6c at 0.2 A and 1.0 A.
    payload = bytes.fromhex(
        "55 01 00 C8 0D 6F 00 00 00 01" + "55 01 04 28 0D 3E 00 02 00 06" + EMPTY * 6
    )
    low, high, *_ = codec.decode_reply(payload, X0510)
    assert low.running and low.current_abs_a == pytest.approx(0.200)
    assert low.voltage_v == pytest.approx(3.231)
    assert high.current_abs_a == pytest.approx(1.000)
    assert high.capacity_ah == pytest.approx(0.002)
    assert high.energy_wh == pytest.approx(0.006)


def test_real_acknowledgement():
    raw = bytes.fromhex("FA 00 01 48 33 01" + EMPTY * 7 + "67 F8")
    blocks = codec.decode_reply(frame.parse(raw).payload, X0510)
    assert blocks[0] is True
    assert blocks[1].output_off


def test_real_identity():
    raw = bytes.fromhex("FA 00 00 0B 22 18 21 01 01 01 01 01 01 01 01 1B F8")
    identity = codec.decode_identity(frame.parse(raw).payload)
    assert identity.type_code == X0510.type_code
    assert identity.channels_present == (True,) * 8


@pytest.mark.parametrize("payload", [EMPTY * 7, EMPTY * 9, EMPTY * 7 + "55 00", "99 00" * 8])
def test_malformed_replies_are_refused(payload):
    with pytest.raises(FrameError):
        codec.decode_reply(bytes.fromhex(payload), X0510)


@pytest.mark.parametrize(
    ("amp_hours", "unit"), [(4.0, 0.001), (32.767, 0.001), (40, 0.01), (300, 0.1)]
)
def test_counters_cross_ranges(amp_hours, unit):
    reading = ChannelReading(True, 1, 3.2, amp_hours, amp_hours)
    block = codec.encode_reading(reading, X0510)
    decoded = codec.decode_reply(block + bytes.fromhex(EMPTY * 7), X0510)[0]
    assert decoded.capacity_ah == pytest.approx(amp_hours, abs=unit / 2 + 1e-9)

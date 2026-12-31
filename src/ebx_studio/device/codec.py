"""Convert between commands/readings and the per-channel payload blocks."""

import math
from dataclasses import dataclass

from ebx_studio.core.models import ChannelReading, ChargeCommand, Command, DischargeCommand
from ebx_studio.device.errors import CommandLimitError, FrameError
from ebx_studio.device.frame import MAX_WORD, decode_word, encode_word
from ebx_studio.device.profiles import DeviceProfile

READ = 0x55
RUN = 0x33
STOP = 0x66
RUN_DISCHARGE = 0x10
RUN_CHARGE = 0x11
ACCEPTED = 0x01

READ_BLOCK = bytes([READ])
STOP_BLOCK = bytes([STOP, 0x00])
IDENTIFY_PAYLOAD = b"\x22"

READING_SIZE = 10
ACK_SIZE = 2
IDENTITY_SIZE = 11

_FLOAT_SLACK = 1e-6


@dataclass(frozen=True)
class Identity:
    type_code: int
    revision: int
    channels_present: tuple[bool, ...]


type ReplyBlock = ChannelReading | bool
"""A reading, or whether a run/stop command was accepted."""


def encode_run(command: Command, profile: DeviceProfile) -> bytes:
    """Build a run block. Voltage limits round towards the safe side."""
    _check_limits(command, profile)
    steps = profile.set_steps_per_unit
    current = round(command.current_a * steps)
    match command:
        case DischargeCommand():
            mode, cutoff = RUN_DISCHARGE, 0
            voltage = math.ceil(command.cutoff_v * steps - _FLOAT_SLACK)
        case ChargeCommand():
            mode, cutoff = RUN_CHARGE, round(command.cutoff_a * steps)
            voltage = math.floor(command.ceiling_v * steps + _FLOAT_SLACK)
    return bytes([RUN, mode]) + b"".join(map(encode_word, (current, voltage, cutoff)))


def decode_run(block: bytes, profile: DeviceProfile) -> Command:
    """Inverse of :func:`encode_run`, used by the simulator."""
    steps = profile.set_steps_per_unit
    current, voltage, cutoff = (decode_word(block[i : i + 2]) / steps for i in (2, 4, 6))
    if block[1] == RUN_DISCHARGE:
        return DischargeCommand(current, voltage)
    if block[1] == RUN_CHARGE:
        return ChargeCommand(current, voltage, cutoff)
    raise FrameError(f"unknown run mode {block[1]:02X}")


def encode_reading(reading: ChannelReading, profile: DeviceProfile) -> bytes:
    """Inverse of reading decode, used by the simulator."""
    words = (
        round(reading.current_abs_a / profile.read_unit),
        round(reading.voltage_v / profile.read_unit),
        _encode_counter(reading.capacity_ah, profile),
        _encode_counter(reading.energy_wh, profile),
    )
    return bytes([READ, int(reading.running)]) + b"".join(map(encode_word, words))


def decode_reply(payload: bytes, profile: DeviceProfile) -> list[ReplyBlock]:
    """Split a reply into one entry per channel."""
    blocks: list[ReplyBlock] = []
    position = 0
    while position < len(payload):
        kind = payload[position]
        size = READING_SIZE if kind == READ else ACK_SIZE
        block = payload[position : position + size]
        if kind not in (READ, RUN, STOP) or len(block) != size:
            raise FrameError(f"unexpected block {block.hex(' ')} at byte {position}")
        blocks.append(_decode_reading(block, profile) if kind == READ else block[1] == ACCEPTED)
        position += size
    if len(blocks) != profile.channel_count:
        raise FrameError(f"reply has {len(blocks)} channels, expected {profile.channel_count}")
    return blocks


def decode_identity(payload: bytes) -> Identity:
    if len(payload) != IDENTITY_SIZE or payload[0] != IDENTIFY_PAYLOAD[0]:
        raise FrameError(f"not an identity reply: {payload.hex(' ')}")
    return Identity(payload[1], payload[2], tuple(flag == 1 for flag in payload[3:]))


def _decode_reading(block: bytes, profile: DeviceProfile) -> ChannelReading:
    current, voltage, capacity, energy = (decode_word(block[i : i + 2]) for i in (2, 4, 6, 8))
    return ChannelReading(
        running=block[1] != 0,
        current_abs_a=current * profile.read_unit,
        voltage_v=voltage * profile.read_unit,
        capacity_ah=_decode_counter(capacity, profile),
        energy_wh=_decode_counter(energy, profile),
    )


def _decode_counter(word: int, profile: DeviceProfile) -> float:
    span = next(r for r in profile.counter_ranges if word >= r.base)
    return (word - span.base) * span.unit


def _encode_counter(value: float, profile: DeviceProfile) -> int:
    ceiling = MAX_WORD + 1
    word = 0
    for span in profile.counter_ranges:
        candidate = span.base + round(value / span.unit)
        if candidate < ceiling:
            word = candidate
        ceiling = span.base
    return word


def _check_limits(command: Command, profile: DeviceProfile) -> None:
    step = 1 / profile.set_steps_per_unit
    _require("current", command.current_a, step, profile.max_current_a, "A")
    match command:
        case DischargeCommand():
            _require("discharge cutoff", command.cutoff_v, step, profile.max_voltage_v, "V")
        case ChargeCommand():
            _require("charge ceiling", command.ceiling_v, step, profile.max_voltage_v, "V")
            _require("cutoff current", command.cutoff_a, step, command.current_a, "A")


def _require(name: str, value: float, low: float, high: float, unit: str) -> None:
    # Written so that NaN fails too.
    if not low - _FLOAT_SLACK <= value <= high + _FLOAT_SLACK:
        raise CommandLimitError(f"{name} {value} {unit} is outside {low}..{high} {unit}")

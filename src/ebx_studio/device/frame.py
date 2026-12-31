"""Frame layout: ``FA address kind length payload checksum F8``."""

from dataclasses import dataclass
from functools import reduce
from operator import xor

from ebx_studio.device.errors import FrameError

START = 0xFA
END = 0xF8
OVERHEAD = 6
BASE = 240  # keeps number bytes below the START and END markers
MAX_WORD = BASE * 256 - 1

KIND_IDENTIFY = 0x00
KIND_CHANNELS = 0x01


@dataclass(frozen=True)
class Frame:
    address: int
    kind: int
    payload: bytes


def checksum(payload: bytes) -> int:
    return reduce(xor, payload, 0) % BASE


def build(frame: Frame) -> bytes:
    head = bytes([START, frame.address, frame.kind, len(frame.payload)])
    return head + frame.payload + bytes([checksum(frame.payload), END])


def parse(raw: bytes) -> Frame:
    if len(raw) < OVERHEAD:
        raise FrameError(f"frame too short: {len(raw)} bytes")
    if raw[0] != START or raw[-1] != END:
        raise FrameError(f"bad frame markers: {raw[0]:02X}..{raw[-1]:02X}")
    payload = raw[4:-2]
    if raw[3] != len(payload):
        raise FrameError(f"length byte says {raw[3]}, payload has {len(payload)}")
    if raw[-2] != checksum(payload):
        raise FrameError(f"checksum {raw[-2]:02X}, expected {checksum(payload):02X}")
    return Frame(address=raw[1], kind=raw[2], payload=payload)


def encode_word(value: int) -> bytes:
    if not 0 <= value <= MAX_WORD:
        raise ValueError(f"word out of range: {value}")
    return bytes(divmod(value, BASE))


def decode_word(raw: bytes) -> int:
    high, low = raw
    return high * BASE + low

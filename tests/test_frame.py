import pytest

from ebx_studio.device import frame
from ebx_studio.device.errors import FrameError

# Sent to or received from the real EBC-X0510A.
REAL_FRAMES = [
    "FA 00 00 01 22 22 F8",
    "FA 00 00 0B 22 18 21 01 01 01 01 01 01 01 01 1B F8",
    "FA 00 01 08 55 55 55 55 55 55 55 55 00 F8",
    "FA 00 01 09 66 00 55 55 55 55 55 55 55 33 F8",
    "FA 00 01 0F 33 10 00 0A 01 28 00 00 55 55 55 55 55 55 55 55 F8",
    "FA 00 01 0F 33 11 00 0A 01 6E 00 02 55 55 55 55 55 55 55 10 F8",
]


@pytest.mark.parametrize("text", REAL_FRAMES)
def test_real_frames_round_trip(text):
    raw = bytes.fromhex(text)
    assert frame.build(frame.parse(raw)) == raw


@pytest.mark.parametrize("position", range(7))
def test_any_damaged_byte_that_matters_is_rejected(position):
    raw = bytearray.fromhex("FA 00 00 01 22 22 F8")
    raw[position] ^= 0x01
    if position in (1, 2):  # address and kind are not covered by the checksum
        assert frame.parse(bytes(raw)) != frame.Frame(0, 0, b"\x22")
    else:
        with pytest.raises(FrameError):
            frame.parse(bytes(raw))


def test_short_and_truncated_frames_are_rejected():
    raw = bytes.fromhex(REAL_FRAMES[1])
    for size in range(len(raw)):
        with pytest.raises(FrameError):
            frame.parse(raw[:size])


def test_checksum_wraps_at_240():
    assert frame.checksum(b"\xf5") == 5


@pytest.mark.parametrize("value", [0, 239, 240, 280, 3245, 0x8000, 0xD000, frame.MAX_WORD])
def test_words_round_trip(value):
    assert frame.decode_word(frame.encode_word(value)) == value


@pytest.mark.parametrize("value", [-1, frame.MAX_WORD + 1])
def test_words_out_of_range(value):
    with pytest.raises(ValueError):
        frame.encode_word(value)

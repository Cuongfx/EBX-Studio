"""Read the commands of a .tf test file.

The layout was worked out from one file (docs/TF_FORMAT.md). Anything that was
not in it is refused with the number of the command, never guessed.
"""

import struct
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from ebx_studio.core.profile import CurrentProfile

_MAGIC = b"BettaTestFile"
HEADER_SIZE = 1145
_COMMANDS_AT = 1153
NO_JUMP = 0x7FAFAFAF
NO_UNIT = 0x0502
_AMPS, _VOLTS = 2, 5
_AT_LEAST, _AT_MOST = 1, 2


class Kind(Enum):
    CHARGE_CC = 1
    DISCHARGE_CC = 2
    CHARGE_CV = 4
    CYCLE = 10
    REST = 11
    PROFILE = 12


@dataclass(frozen=True)
class Command:
    kind: Kind
    current_a: float | None = None
    hold_v: float | None = None
    until_s: float | None = None
    until_v: float | None = None
    until_a: float | None = None
    profile: CurrentProfile | None = None  # positive charges
    back_to: int = 0  # a command number, from 1
    count: int = 0


class TfFileError(Exception):
    """``command`` is its number in the file; 0 is the file as a whole."""

    def __init__(self, command: int = 0) -> None:
        super().__init__(f"cannot read command {command}")
        self.command = command


def read_header(path: Path) -> bytes:
    """Settings of the whole test, passed on as they are when a file is written."""
    return path.read_bytes()[:HEADER_SIZE]


def read_tf(path: Path) -> tuple[Command, ...]:
    data = path.read_bytes()
    if not data.startswith(_MAGIC) or len(data) < _COMMANDS_AT:
        raise TfFileError
    reader = _Reader(data, _COMMANDS_AT)
    (total,) = struct.unpack_from("<I", data, HEADER_SIZE)
    commands: list[Command] = []
    for number in range(1, total + 1):
        try:
            commands.append(_command(reader, number))
        except (struct.error, ValueError) as error:
            raise TfFileError(number) from error
    if not commands or reader.at != len(data):
        raise TfFileError
    return tuple(commands)


class _Reader:
    def __init__(self, data: bytes, at: int) -> None:
        self._data = data
        self.at = at

    def take(self, layout: str) -> tuple:
        values = struct.unpack_from("<" + layout, self._data, self.at)
        self.at += struct.calcsize("<" + layout)
        return values

    def expect(self, layout: str, *values: object) -> None:
        if self.take(layout) != values:
            raise ValueError("unknown content")


def _command(reader: _Reader, number: int) -> Command:
    code, unit = reader.take("HH")
    kind = Kind(code)
    expected_unit = {Kind.CHARGE_CV: _VOLTS, Kind.CYCLE: NO_UNIT, Kind.REST: NO_UNIT}
    if unit != expected_unit.get(kind, _AMPS):
        raise ValueError("unknown unit")
    if kind is Kind.CYCLE:
        back_to, count = reader.take("II")
        reader.expect("III", 0, 0, 0)
        if not (1 <= back_to < number and count >= 1):
            raise ValueError("bad cycle")
        return Command(kind, back_to=back_to, count=count)
    (value,) = reader.take("f")
    ends = _ends(reader, kind)
    reader.expect("II", 0, 0)
    match kind:
        case Kind.REST:
            needed, ends = "until_s", ends
        case Kind.CHARGE_CV:
            needed, ends = "until_a", ends | {"hold_v": _positive(value)}
        case Kind.PROFILE:
            needed, ends = "until_v", ends | {"profile": _profile(reader)}
        case _:
            needed, ends = "until_v", ends | {"current_a": _positive(value)}
    if needed not in ends:
        raise ValueError(f"{needed} is missing")
    return Command(kind, **ends)


def _ends(reader: _Reader, kind: Kind) -> dict[str, object]:
    ends: dict[str, object] = {}
    (count,) = reader.take("I")
    for _ in range(count):
        quantity, unit, comparison, value, jump = reader.take("HHIdI")
        rising = _AT_MOST if kind is Kind.DISCHARGE_CC else _AT_LEAST
        match quantity, unit, comparison:
            case 1, 1, 1:
                name, value = "until_s", value / 1000
            case 2, 2, 2 if kind is Kind.CHARGE_CV:
                name = "until_a"
            case ((3 | 8), 5, _) if comparison == rising and (quantity == 8) == (
                kind is Kind.PROFILE
            ):
                name = "until_v"
            case 12, 15, 1:
                continue  # a temperature; this tester has no sensor
            case _:
                raise ValueError("unknown end condition")
        if jump != NO_JUMP or name in ends:
            raise ValueError("unknown jump")
        ends[name] = _positive(value)
    return ends


def _profile(reader: _Reader) -> CurrentProfile:
    reader.expect("I", 10)
    (count,) = reader.take("I")
    starts, values, end_ms = [], [], 0
    for _ in range(count):
        zero, unit, value, until_ms = reader.take("HHfI")
        if zero or unit != _AMPS or until_ms <= end_ms or not -1e4 < value < 1e4:
            raise ValueError("unknown profile row")
        starts.append(end_ms / 1000)
        values.append(value)
        end_ms = until_ms
    if count < 2:
        raise ValueError("a profile needs two rows")
    return CurrentProfile(tuple(starts), tuple(values))


def _positive(value: float) -> float:
    if not 0 < value < 1e9:
        raise ValueError("not a positive number")
    return round(value, 4)  # stored in single precision

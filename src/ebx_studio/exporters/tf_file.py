"""Write commands as a .tf file (docs/TF_FORMAT.md)."""

import struct

from ebx_studio.importers.tf_file import HEADER_SIZE, NO_JUMP, NO_UNIT, Command, Kind

# The original file has this on every active command. The unit 15 is degrees.
_MOST_DEGREES = 60.0


def tf_bytes(commands: tuple[Command, ...], header: bytes) -> bytes:
    """``header`` is the start of an original file: it holds settings that
    this app does not know, such as the limits of the whole test."""
    if len(header) != HEADER_SIZE:
        raise ValueError("not the header of a .tf file")
    start = struct.pack("<II", len(commands), 1)  # the number of the first to run
    body = [
        _command(command, number, commands[number : number + 1])
        for number, command in enumerate(commands, 1)
    ]
    return header + start + b"".join(body)


def _command(command: Command, number: int, following: tuple[Command, ...]) -> bytes:
    kind = command.kind
    if kind is Kind.CYCLE:
        return struct.pack("<HHII12x", kind.value, NO_UNIT, command.back_to, command.count)
    ends = []
    if command.until_s is not None:
        ends.append(_end(1, 1, 1, command.until_s * 1000))
    if command.until_v is not None:
        quantity = 8 if kind is Kind.PROFILE else 3
        ends.append(_end(quantity, 5, 2 if kind is Kind.DISCHARGE_CC else 1, command.until_v))
    if command.until_a is not None:
        ends.append(_end(2, 2, 2, command.until_a))
    if kind is Kind.REST:
        head = struct.pack("<HHI", kind.value, NO_UNIT, NO_JUMP)
    else:
        # Too hot while a constant-voltage phase follows: skip that phase too.
        held_next = bool(following) and following[0].kind is Kind.CHARGE_CV
        ends.append(_end(12, 15, 1, _MOST_DEGREES, number + 2 if held_next else NO_JUMP))
        values = {Kind.CHARGE_CV: (5, command.hold_v), Kind.PROFILE: (2, -1.0)}
        head = struct.pack("<HHf", kind.value, *values.get(kind, (2, command.current_a)))
    data = head + struct.pack("<I", len(ends)) + b"".join(ends) + bytes(8)
    return data + _profile(command) if kind is Kind.PROFILE else data


def _end(quantity: int, unit: int, comparison: int, value: float, jump: int = NO_JUMP) -> bytes:
    return struct.pack("<HHIdI", quantity, unit, comparison, value, jump)


def _profile(command: Command) -> bytes:
    profile = command.profile
    until_s = [*profile.times_s[1:], profile.times_s[0] + profile.duration_s]
    rows = [
        struct.pack("<HHfI", 0, 2, value, round(end * 1000))
        for value, end in zip(profile.values, until_s, strict=True)
    ]
    return struct.pack("<II", 10, len(rows)) + b"".join(rows)

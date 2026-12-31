"""Read a current profile from a .txt or .csv file with two columns:
time in seconds, and current."""

import math
import re
from enum import Enum
from pathlib import Path

from ebx_studio.core.profile import CurrentProfile

_ENCODINGS = ("utf-8-sig", "utf-16")


class ProfileProblem(Enum):
    NOT_TEXT = "not_text"
    COLUMNS = "columns"
    NUMBER = "number"
    TIME_ORDER = "time_order"
    TOO_SHORT = "too_short"


class ProfileFileError(Exception):
    def __init__(self, problem: ProfileProblem, line: int = 0) -> None:
        super().__init__(f"{problem.value} at line {line}")
        self.problem = problem
        self.line = line


def read_profile(path: Path) -> CurrentProfile:
    """Anything unexpected is an error with its line, never skipped, except
    empty lines and one line of headings at the top."""
    times: list[float] = []
    values: list[float] = []
    heading_allowed = True
    for number, line in enumerate(_decode(path.read_bytes()).splitlines(), 1):
        if not line.strip():
            continue
        fields = _split(line)
        numbers = [_to_number(field) for field in fields]
        if heading_allowed and all(value is None for value in numbers):
            heading_allowed = False
            continue
        heading_allowed = False
        if len(fields) != 2:
            raise ProfileFileError(ProfileProblem.COLUMNS, number)
        if None in numbers:
            raise ProfileFileError(ProfileProblem.NUMBER, number)
        if times and numbers[0] <= times[-1]:
            raise ProfileFileError(ProfileProblem.TIME_ORDER, number)
        times.append(numbers[0])
        values.append(numbers[1])
    if len(times) < 2:
        raise ProfileFileError(ProfileProblem.TOO_SHORT)
    return CurrentProfile(tuple(times), tuple(values))


def _decode(data: bytes) -> str:
    encodings = _ENCODINGS[::-1] if data[:2] in (b"\xff\xfe", b"\xfe\xff") else _ENCODINGS[:1]
    try:
        return data.decode(encodings[0])
    except UnicodeDecodeError:
        raise ProfileFileError(ProfileProblem.NOT_TEXT) from None


def _split(line: str) -> list[str]:
    """Tab or semicolon first, since numbers may then use a decimal comma."""
    for separator in ("\t", ";", ","):
        if separator in line:
            return [field.strip() for field in line.strip().split(separator)]
    return re.split(r"\s+", line.strip())


def _to_number(field: str) -> float | None:
    try:
        value = float(field.replace(",", "."))
    except ValueError:
        return None
    return value if math.isfinite(value) else None

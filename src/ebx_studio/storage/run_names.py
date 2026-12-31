"""Names of saved runs: what the user typed, the tester and the channel number.
They also serve as file names, so they hold no spaces and nothing Windows refuses."""

import re
from collections.abc import Callable

MAX_TYPED = 80
_REFUSED = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def run_name(typed: str, tester: str, channel: int) -> str:
    """Haidi_test1 on channel 2 of "EBC-X 1" is Haidi_test1_EBC-X_1_2."""
    name = _REFUSED.sub("-", f"{typed.strip()}_{tester.strip()}_{channel + 1}")
    return re.sub(r"\s+", "_", name)


def unique(name: str, taken: Callable[[str], bool]) -> str:
    """For when nobody was asked: "name", then "name(2)" and so on."""
    result, number = name, 1
    while taken(result):
        number += 1
        result = f"{name}({number})"
    return result

"""Keep Windows from sleeping: asleep, the app cannot watch the testers."""

import ctypes

_CONTINUOUS = 0x80000000
_SYSTEM_REQUIRED = 0x00000001


def keep_awake(needed: bool) -> None:
    """Holds until changed, for the thread that called it."""
    flags = _CONTINUOUS | (_SYSTEM_REQUIRED if needed else 0)
    ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(flags))

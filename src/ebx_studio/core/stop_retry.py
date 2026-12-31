"""Decides when to repeat a stop that has not taken effect."""

RETRY_S = 2.0  # measured 0.9 s from the stop to reading 0 A
TRIES_BEFORE_FAULT = 3


class StopRetry:
    def __init__(self) -> None:
        self._sent_at: float | None = None
        self._tries = 0

    def due(self, now: float) -> bool:
        if self._sent_at is not None and now - self._sent_at < RETRY_S:
            return False
        self._sent_at = now
        self._tries += 1
        return True

    @property
    def just_exhausted(self) -> bool:
        """True once, on the first try past the allowed number."""
        return self._tries == TRIES_BEFORE_FAULT + 1

    def not_sent(self) -> None:
        self._sent_at = None

    def reset(self) -> None:
        self._sent_at = None
        self._tries = 0

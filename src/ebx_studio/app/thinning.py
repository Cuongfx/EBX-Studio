"""Keep only some of a channel's readings, as each step asks."""

from ebx_studio.app.events import ChannelSampled

# Readings come about every 0.5 s, sometimes slightly early; without this one
# that is a little early would be left out and the gap would be 0.5 s too long.
_EARLY_S = 0.2


class SampleThinner:
    """The first and last reading of every phase of a step are always kept."""

    def __init__(self) -> None:
        self._key: object = None
        self._due_s = 0.0
        self._held: ChannelSampled | None = None

    def keep(self, event: ChannelSampled) -> list[ChannelSampled]:
        """What to save now, oldest first."""
        run, interval_s = event.run, event.sample_every_s
        key = (event.run_id, run.step_index, tuple(run.completed_passes.items()), run.phase)
        elapsed_s = run.progress.elapsed_s
        if key != self._key:
            kept = [*self.flush(), event]
            self._key = key
            self._due_s = elapsed_s + (interval_s or 0)
            return kept
        if interval_s is not None and elapsed_s < self._due_s - _EARLY_S:
            self._held = event
            return []
        self._held = None
        if interval_s is not None:
            # Counted from when it was due, so that small delays do not add up.
            self._due_s += interval_s
            if self._due_s <= elapsed_s:
                self._due_s = elapsed_s + interval_s
        return [event]

    def flush(self) -> list[ChannelSampled]:
        held, self._held = self._held, None
        return [held] if held else []

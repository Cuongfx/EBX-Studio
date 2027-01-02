"""What the UI knows about the testers right now."""

from array import array
from dataclasses import dataclass, field
from datetime import datetime

from PySide6.QtCore import QObject, Signal

from ebx_studio.app.events import (
    ChannelFaulted,
    ChannelSampled,
    Event,
    LinkChanged,
    LinkState,
    OrphanStopped,
    StepFinished,
)
from ebx_studio.core.faults import Fault
from ebx_studio.core.program import Program
from ebx_studio.core.protection import ChannelLimits
from ebx_studio.core.run_types import END_PHASES, Phase, StepResult
from ebx_studio.core.timeline import Timeline
from ebx_studio.storage.history import Curve
from ebx_studio.ui.channel_state import ChannelState, state_of

MAX_POINTS = 40_000


@dataclass(frozen=True)
class RunInfo:
    name: str
    program: Program
    limits: ChannelLimits
    started_at: datetime | None = None  # only when it began before this app did
    saved_as: str = ""


class Trace:
    """Readings of one run for drawing. When full, every second one is dropped;
    the database keeps them all."""

    def __init__(self) -> None:
        self.seconds = array("d")
        self.voltage_v = array("d")
        self.current_a = array("d")
        self.breaks: tuple[float, ...] = ()  # nothing was measured after these seconds
        self._stride = 1
        self._skipped = 0
        self._start: float | None = None

    @classmethod
    def of(cls, curve: Curve) -> "Trace":
        """Goes on from what was saved."""
        trace = cls()
        if curve.seconds:
            trace._start = curve.start_s
            trace.breaks = (*curve.breaks, curve.seconds[-1])
            trace.seconds.extend(curve.seconds)
            trace.voltage_v.extend(curve.voltage_v)
            trace.current_a.extend(curve.current_a)
        return trace

    def add(self, at: float, voltage_v: float, current_a: float) -> None:
        self._start = at if self._start is None else self._start
        self._skipped += 1
        if self._skipped < self._stride:
            return
        self._skipped = 0
        self.seconds.append(at - self._start)
        self.voltage_v.append(voltage_v)
        self.current_a.append(current_a)
        if len(self.seconds) > MAX_POINTS:
            self.seconds = self.seconds[::2]
            self.voltage_v = self.voltage_v[::2]
            self.current_a = self.current_a[::2]
            self._stride *= 2


@dataclass(frozen=True)
class Past:
    """What a restored run did before it was cut short."""

    trace: Trace
    results: list[StepResult]


@dataclass
class LiveChannel:
    sample: ChannelSampled | None = None
    run: RunInfo | None = None
    trace: Trace = field(default_factory=Trace)
    results: list[StepResult] = field(default_factory=list)
    faults: list[Fault] = field(default_factory=list)
    run_id: int | None = None
    started_at: datetime | None = None
    lasted_s: float = 0.0  # since the start, pauses included
    timeline: Timeline | None = None
    finished_ah: float = 0.0  # moved by ``results``

    @property
    def total_ah(self) -> float:
        """Charged and discharged Ah added up since the start; it never goes down."""
        run = self.sample.run if self.sample else None
        # The result of the last step is already in when a run finishes.
        if run is None or run.phase is Phase.FINISHED:
            return self.finished_ah
        return self.finished_ah + run.progress.capacity_ah


class LiveStore(QObject):
    """``receive`` may be called from any thread; the signals come on the UI's."""

    channel_changed = Signal(str, int)
    link_changed = Signal(str)
    faulted = Signal(str, int, object)
    finished = Signal(str, int)  # to the end of the program
    orphan_stopped = Signal(str, int)
    _arrived = Signal(str, object)

    def __init__(self) -> None:
        super().__init__()
        self._channels: dict[tuple[str, int], LiveChannel] = {}
        self._links: dict[str, LinkState] = {}
        self._runs: dict[int, RunInfo] = {}
        self._timelines: dict[int, Timeline | None] = {}
        self._pasts: dict[int, Past] = {}
        self._arrived.connect(self._apply)

    def receive(self, tester: str, event: Event) -> None:
        self._arrived.emit(tester, event)

    def register_run(self, run_id: int, info: RunInfo) -> None:
        self._runs[run_id] = info

    def set_past(self, run_id: int, past: Past) -> None:
        """Before the run is put back on its channel."""
        self._pasts[run_id] = past

    def set_timeline(self, run_id: int, timeline: Timeline | None) -> None:
        self._timelines[run_id] = timeline

    def forget_tester(self, tester: str) -> None:
        self._links.pop(tester, None)
        for key in [key for key in self._channels if key[0] == tester]:
            del self._channels[key]

    def channel(self, tester: str, channel: int) -> LiveChannel:
        return self._channels.setdefault((tester, channel), LiveChannel())

    def link(self, tester: str) -> LinkState | None:
        return self._links.get(tester)

    def state(self, tester: str, channel: int) -> ChannelState:
        return state_of(self.channel(tester, channel).sample, self.link(tester))

    def active_runs(self, tester: str | None = None) -> int:
        """Runs that have not ended, whatever the state of the link."""
        return sum(
            live.sample is not None
            and live.sample.run is not None
            and live.sample.run.phase not in END_PHASES
            for (name, _), live in self._channels.items()
            if tester in (None, name)
        )

    def _apply(self, tester: str, event: Event) -> None:
        match event:
            case LinkChanged(_, state, _):
                self._links[tester] = state
                self.link_changed.emit(tester)
            case ChannelSampled():
                live = self.channel(tester, event.channel)
                before = live.sample.run if live.sample and live.run_id == event.run_id else None
                self._sample(live, event)
                if (
                    before is not None
                    and event.run is not None
                    and before.phase is not Phase.FINISHED
                    and event.run.phase is Phase.FINISHED
                ):
                    self.finished.emit(tester, event.channel)
                self.channel_changed.emit(tester, event.channel)
            case StepFinished(_, channel, _, result):
                live = self.channel(tester, channel)
                live.results.append(result)
                live.finished_ah += result.progress.capacity_ah
            case ChannelFaulted(_, channel, _, fault):
                self.channel(tester, channel).faults.append(fault)
                self.faulted.emit(tester, channel, fault)
            case OrphanStopped(_, channel):
                self.orphan_stopped.emit(tester, channel)

    def _sample(self, live: LiveChannel, event: ChannelSampled) -> None:
        if event.run_id != live.run_id:
            live.run_id = event.run_id
            past = self._pasts.pop(event.run_id, None)
            live.trace = past.trace if past else Trace()
            live.results = past.results if past else []
            live.finished_ah = sum(result.progress.capacity_ah for result in live.results)
            live.faults = []
            live.started_at = None
            live.lasted_s = 0.0
        live.run = self._runs.get(event.run_id) if event.run_id is not None else None
        live.timeline = self._timelines.get(event.run_id)
        live.sample = event
        ended = event.run is not None and event.run.phase in END_PHASES
        if event.run is not None and not ended:
            if live.run is not None and live.run.started_at is not None:
                live.started_at = live.run.started_at
            live.started_at = live.started_at or event.at
            live.lasted_s = (event.at - live.started_at).total_seconds()
            live.trace.add(
                event.at.timestamp(), event.reading.voltage_v, event.reading.current_a or 0.0
            )

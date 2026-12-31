"""Saves what one tester reports, while it happens."""

from collections import defaultdict
from functools import partial

from ebx_studio.app.events import (
    ChannelFaulted,
    ChannelSampled,
    Event,
    LinkChanged,
    OrphanStopped,
    StepFinished,
)
from ebx_studio.app.thinning import SampleThinner
from ebx_studio.core.run_types import END_PHASES, Phase
from ebx_studio.storage import run_repository as repository
from ebx_studio.storage.run_repository import RunState
from ebx_studio.storage.writer import DatabaseWriter

_FINAL_STATES = {Phase.FINISHED: RunState.FINISHED, Phase.STOPPED: RunState.STOPPED_BY_USER}


class Recorder:
    """Called on the tester's thread only."""

    def __init__(self, tester: str, writer: DatabaseWriter) -> None:
        self._tester = tester
        self._writer = writer
        self._last_phase: dict[int, tuple[int, Phase]] = {}  # channel -> run, phase
        self._thinners: defaultdict[int, SampleThinner] = defaultdict(SampleThinner)

    def handle(self, event: Event) -> None:
        match event:
            case ChannelSampled():
                self._sample(event)
            case StepFinished(at, _, int(run_id), result):
                self._post(repository.add_step_result, run_id, at, result)
            case ChannelFaulted(at, _, int(run_id), fault):
                self._post(repository.add_fault, run_id, at, fault)
            case LinkChanged(at, state, detail):
                self._post(repository.add_tester_event, self._tester, at, state.value, detail)
            case OrphanStopped(at, channel):
                self._post(
                    repository.add_tester_event, self._tester, at, "orphan_stopped", str(channel)
                )

    def _sample(self, event: ChannelSampled) -> None:
        if event.run_id is None or event.run is None:
            return
        now = (event.run_id, event.run.phase)
        repeated = self._last_phase.get(event.channel) == now
        self._last_phase[event.channel] = now
        ended = event.run.phase in END_PHASES
        if repeated and (ended or event.run.phase is Phase.PAUSED):
            return  # nothing changes any more
        for kept in self._thinners[event.channel].keep(event):
            self._post(repository.add_sample, kept.run_id, kept.at, kept.reading, kept.run)
        if event.checkpoint is not None:
            self._post(repository.save_checkpoint, event.run_id, event.at, event.checkpoint)
        if state := _FINAL_STATES.get(event.run.phase):
            self._post(repository.set_state, event.run_id, state, event.at)
        elif ended:
            self._post(repository.set_ended, event.run_id, event.at)

    def _post(self, job: object, *arguments: object) -> None:
        self._writer.post(partial(_call, job, arguments))


def _call(job: object, arguments: tuple, connection: object) -> object:
    return job(connection, *arguments)

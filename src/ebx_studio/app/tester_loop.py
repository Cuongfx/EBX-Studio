"""One tester and its eight channel runners, advanced one poll at a time.

Has no thread of its own, so tests can drive it with a fake clock.
"""

import time
from collections.abc import Callable
from datetime import UTC, datetime

from ebx_studio.app.events import (
    ChannelFaulted,
    ChannelSampled,
    Event,
    LinkChanged,
    LinkState,
    OrphanStopped,
    StepFinished,
)
from ebx_studio.core.faults import FaultCode
from ebx_studio.core.models import ChannelReading
from ebx_studio.core.program import Program
from ebx_studio.core.protection import ChannelLimits
from ebx_studio.core.revision import Revision
from ebx_studio.core.run_types import Checkpoint, StartAction, StopAction
from ebx_studio.core.runner import ChannelRunner, RunnerStateError
from ebx_studio.core.validation import InvalidProgramError, validate
from ebx_studio.device.client import TesterClient
from ebx_studio.device.errors import (
    CommandRejectedError,
    DeviceError,
    FrameError,
    LinkError,
    ReplyTimeoutError,
)
from ebx_studio.device.port import Transport
from ebx_studio.device.profiles import DeviceProfile

BAD_POLLS_TO_REPORT = 3
RECONNECT_PERIOD_S = 1.0
# Requests may still arrive while replies do not, which keeps the tester running
# with nobody watching. After this long, stop everything without waiting to see.
BLIND_STOP_S = 10.0
STARTS_PER_TICK = 2  # each command takes as long as a poll and delays the others


class TesterLoop:
    def __init__(
        self,
        open_transport: Callable[[], Transport],
        profile: DeviceProfile,
        emit: Callable[[Event], None],
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._open_transport = open_transport
        self._profile = profile
        self._emit = emit
        self._clock = clock
        self._wall_clock = wall_clock
        self._transport: Transport | None = None
        self._client: TesterClient | None = None
        self._identified = False
        self._runners: list[ChannelRunner | None] = [None] * profile.channel_count
        self._run_ids: list[int | None] = [None] * profile.channel_count
        self._orphans: set[int] = set()
        self._readings: list[ChannelReading] | None = None
        self._link: LinkState | None = None
        self._bad_polls = 0
        self._gap_code = FaultCode.LINK_LOST
        self._retry_at = 0.0
        self._all_off = False
        self._last_good_at = clock()

    # Requests

    def start_program(
        self,
        channel: int,
        program: Program,
        limits: ChannelLimits,
        run_id: int | None = None,
        checkpoint: Checkpoint | None = None,
    ) -> None:
        """With a checkpoint the run is loaded paused, waiting for ``resume``."""
        runner = self._runners[channel]
        if runner is not None and not runner.ended:
            raise RunnerStateError(f"channel {channel} is already in use")
        if issues := validate(program, limits, self._profile.hardware_limits):
            raise InvalidProgramError(issues)
        self._runners[channel] = (
            ChannelRunner(program, limits)
            if checkpoint is None
            else ChannelRunner.restored(program, limits, checkpoint)
        )
        self._run_ids[channel] = run_id

    def runner(self, channel: int) -> ChannelRunner:
        runner = self._runners[channel]
        if runner is None:
            raise RunnerStateError(f"channel {channel} has no program")
        return runner

    def run_id(self, channel: int) -> int | None:
        return self._run_ids[channel]

    def change_program(self, channel: int, revision: Revision, resume_at: int) -> None:
        """Of a paused run; see ``ChannelRunner.change_program``."""
        runner = self.runner(channel)
        hardware = self._profile.hardware_limits
        if issues := validate(revision.program, runner.limits, hardware):
            raise InvalidProgramError(issues)
        runner.change_program(revision, resume_at)

    def stop_all(self) -> None:
        """Stop every channel, including outputs that no runner started."""
        for runner in filter(None, self._runners):
            runner.stop()
        self._stop_outputs()

    @property
    def readings(self) -> list[ChannelReading] | None:
        """The latest poll, or None while there is no contact."""
        return self._readings

    @property
    def may_have_output(self) -> bool:
        """Whether something would keep running if this process died now."""
        return self._has_active_run or not self._all_off

    @property
    def all_off(self) -> bool:
        """Whether the latest poll confirmed every output off."""
        return self._all_off

    # Between polls

    @property
    def due_in_s(self) -> float | None:
        """How long until the first step ends by its time. None if none will, or if
        the tester cannot be told."""
        if self._client is None or not self._identified:
            return None
        due = [at for r in filter(None, self._runners) if (at := r.due_at) is not None]
        return max(0.0, min(due) - self._clock()) if due else None

    def finish_due(self) -> None:
        """Stop the outputs whose time is up."""
        if self._client is None:
            return
        due = []
        for channel, runner in enumerate(self._runners):
            if runner is not None and runner.finish_due(self._clock()):
                due.append(channel)
        self._stop(self._client, due)

    # Polling

    def tick(self) -> None:
        self._all_off = False
        self._readings = None
        try:
            client = self._connected_client()
            if client is None:
                return
            readings = client.poll()
        except (FrameError, ReplyTimeoutError) as error:
            self._bad_poll(error)
            return
        except LinkError as error:
            self._lose_link(error)
            return
        self._bad_polls = 0
        self._last_good_at = self._clock()
        self._set_link(LinkState.CONNECTED)
        self._all_off = all(map(client.can_start, range(len(readings))))
        self._readings = readings
        self._handle(client, readings)
        self._gap_code = FaultCode.LINK_LOST

    def abort(self, code: FaultCode) -> None:
        """Fault every run and stop the outputs at once."""
        for channel in range(len(self._runners)):
            self._fail(channel, code)
        self._stop_outputs()

    def close(self) -> None:
        if self._transport is not None:
            self._transport.close()
        self._transport = self._client = None
        self._identified = False

    @property
    def _has_active_run(self) -> bool:
        return any(runner is not None and not runner.ended for runner in self._runners)

    def _stop_outputs(self) -> None:
        # Never send commands to something that may not be our tester.
        if self._client is not None and (self._identified or self._has_active_run):
            self._client.stop_all()

    def _handle(self, client: TesterClient, readings: list[ChannelReading]) -> None:
        stops: list[int] = []
        starts: list[tuple[int, StartAction]] = []
        for channel, reading in enumerate(readings):
            runner = self._runners[channel]
            run_id = self._run_ids[channel]
            if runner is None:
                if self._is_orphan(channel, reading):
                    stops.append(channel)
            else:
                update = runner.update(
                    self._clock(),
                    reading,
                    confirmed_off=client.can_start(channel),
                    start_allowed=len(starts) < STARTS_PER_TICK,
                    gap_code=self._gap_code,
                )
                if isinstance(update.action, StartAction):
                    starts.append((channel, update.action))
                elif update.action is not None:
                    stops.append(channel)
                for result in update.results:
                    self._emit(StepFinished(self._wall_clock(), channel, run_id, result))
                for fault in update.faults:
                    self._emit(ChannelFaulted(self._wall_clock(), channel, run_id, fault))
            self._emit(
                ChannelSampled(
                    self._wall_clock(),
                    channel,
                    reading,
                    run_id,
                    runner.status if runner else None,
                    runner.checkpoint if runner else None,
                    runner.sample_every_s if runner else None,
                )
            )
        # Stops first: a start must never delay a stop.
        self._stop(client, stops)
        for channel, action in starts:
            self._start(client, channel, action)

    def _is_orphan(self, channel: int, reading: ChannelReading) -> bool:
        """Polling keeps a tester running, so an output nobody watches must go off."""
        if not reading.running:
            self._orphans.discard(channel)
            return False
        if channel not in self._orphans:
            self._orphans.add(channel)
            self._emit(OrphanStopped(self._wall_clock(), channel))
        return True

    def _stop(self, client: TesterClient, channels: list[int]) -> None:
        """What fails is asked again at the next poll."""
        if not channels:
            return
        for channel in channels:
            if runner := self._runners[channel]:
                runner.sending(StopAction(), self._clock())
        for channel in client.stop_many(channels):
            if runner := self._runners[channel]:
                runner.stop_not_sent()

    def _start(self, client: TesterClient, channel: int, action: StartAction) -> None:
        runner = self.runner(channel)
        runner.sending(action, self._clock())
        try:
            client.start(channel, action.command)
        except CommandRejectedError:
            runner.stop_not_sent()
            self._fail(channel, FaultCode.COMMAND_REJECTED)
        except DeviceError:
            # The command may or may not have arrived; the next readings tell.
            runner.stop_not_sent()

    # Link

    def _connected_client(self) -> TesterClient | None:
        if self._client is None:
            if self._clock() < self._retry_at:
                return None
            self._retry_at = self._clock() + RECONNECT_PERIOD_S
            self._transport = self._open_transport()
            self._client = TesterClient(self._transport, self._profile, clock=self._clock)
        if not self._identified and not self._identify(self._client):
            return None
        return self._client

    def _identify(self, client: TesterClient) -> bool:
        identity = client.identify()
        if identity.type_code != self._profile.type_code:
            self.close()
            self._set_link(LinkState.WRONG_DEVICE, f"0x{identity.type_code:02X}")
            return False
        for channel, runner in enumerate(self._runners):
            if runner is not None and runner.command is not None:
                client.restore_mode(channel, runner.command.mode)
        self._identified = True
        return True

    def _bad_poll(self, error: DeviceError) -> None:
        self._bad_polls += 1
        blind_s = self._clock() - self._last_good_at
        if blind_s >= BLIND_STOP_S and self._has_active_run:
            self.abort(self._gap_code)
            self._last_good_at = self._clock()  # repeat after another such period
        if self._bad_polls < BAD_POLLS_TO_REPORT:
            return
        if isinstance(error, ReplyTimeoutError):
            self._bad_polls = 0
            self._lose_link(error)  # reopening the port may help
        else:
            self._gap_code = FaultCode.BAD_DATA
            self._set_link(LinkState.BAD_DATA, str(error))

    def _fail(self, channel: int, code: FaultCode) -> None:
        runner = self._runners[channel]
        if runner is not None and (fault := runner.fail(code)):
            self._emit(ChannelFaulted(self._wall_clock(), channel, self._run_ids[channel], fault))

    def _lose_link(self, error: DeviceError) -> None:
        self.close()
        self._gap_code = FaultCode.LINK_LOST
        self._set_link(LinkState.LOST, str(error))

    def _set_link(self, state: LinkState, detail: str = "") -> None:
        if state is not self._link:
            self._link = state
            self._emit(LinkChanged(self._wall_clock(), state, detail))

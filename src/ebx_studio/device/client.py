"""Typed requests to one tester. Not thread-safe: one thread owns it."""

import time
from collections.abc import Callable, Iterable
from dataclasses import replace

from ebx_studio.core.models import ChannelReading, Command, Mode
from ebx_studio.device import codec, frame
from ebx_studio.device.codec import Identity, ReplyBlock
from ebx_studio.device.errors import (
    ChannelNotIdleError,
    CommandRejectedError,
    DeviceError,
    FrameError,
    LinkError,
    ReplyTimeoutError,
)
from ebx_studio.device.port import Transport
from ebx_studio.device.profiles import DeviceProfile

# A channel asked to stop this long ago and still not off is asked on its own.
STOP_ALONE_AFTER_S = 1.5  # measured 0.9 s from the stop to reading 0 A


class TesterClient:
    """Channels are numbered from 0.

    The tester acknowledges a start on a channel whose output is still on, but
    keeps the old current. ``start`` therefore refuses until a poll has shown
    the output off.
    """

    def __init__(
        self,
        transport: Transport,
        profile: DeviceProfile,
        address: int = 0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._transport = transport
        self._profile = profile
        self._address = address
        self._clock = clock
        count = profile.channel_count
        self._modes: list[Mode | None] = [None] * count
        self._started_at: list[float | None] = [None] * count
        self._seen_off = [False] * count
        self._stop_asked_at: list[float | None] = [None] * count

    def identify(self) -> Identity:
        reply = self._request(frame.KIND_IDENTIFY, codec.IDENTIFY_PAYLOAD, codec.IDENTITY_SIZE)
        return codec.decode_identity(reply)

    def poll(self) -> list[ChannelReading]:
        blocks = self._send_blocks({})
        readings = []
        for channel, block in enumerate(blocks):
            if not isinstance(block, ChannelReading):
                raise FrameError(f"channel {channel}: expected a reading")
            self._seen_off[channel] = block.output_off and self._settled(channel)
            if self._seen_off[channel]:
                self._stop_asked_at[channel] = None
            readings.append(replace(block, mode=self._modes[channel]))
        return readings

    def start(self, channel: int, command: Command) -> None:
        """An acknowledgement does not prove the current; compare it in later polls."""
        block = codec.encode_run(command, self._profile)
        self._check_channel(channel)
        if not self._seen_off[channel]:
            raise ChannelNotIdleError(f"channel {channel}: output not seen off yet")
        # Set first: if the reply is lost, the channel may still have started.
        self._seen_off[channel] = False
        self._modes[channel] = command.mode
        self._started_at[channel] = self._clock()
        self._stop_asked_at[channel] = None
        self._command(channel, block)

    def stop(self, channel: int) -> None:
        """Ask a channel to stop. It is off only once a poll shows ``output_off``."""
        self._note_stop(channel)
        self._command(channel, codec.STOP_BLOCK)

    def stop_many(self, channels: Iterable[int]) -> dict[int, DeviceError]:
        """Stop several channels with one message, so that the last one does not wait
        for the others. Those it did not work for are asked one by one. Tries every
        channel, even after a failure; returns the failures."""
        channels = list(channels)
        alone = [c for c in channels if self._was_asked_in_vain(c)]
        together = [c for c in channels if c not in alone]
        if len(together) > 1:
            try:
                alone += self._stop_together(together)
            except LinkError as error:
                return dict.fromkeys(channels, error)
        else:
            alone += together
        failures: dict[int, DeviceError] = {}
        for channel in alone:
            try:
                self.stop(channel)
            except DeviceError as error:
                failures[channel] = error
        return failures

    def stop_all(self) -> dict[int, DeviceError]:
        """See ``stop_many``."""
        return self.stop_many(range(self._profile.channel_count))

    def can_start(self, channel: int) -> bool:
        self._check_channel(channel)
        return self._seen_off[channel]

    def restore_mode(self, channel: int, mode: Mode) -> None:
        """Tell a new client the direction of a channel that was already running."""
        self._check_channel(channel)
        self._modes[channel] = mode

    def _stop_together(self, channels: list[int]) -> list[int]:
        """Return the channels that did not acknowledge."""
        for channel in channels:
            self._note_stop(channel)
        try:
            blocks = self._send_blocks(dict.fromkeys(channels, codec.STOP_BLOCK))
        except (ReplyTimeoutError, FrameError):
            return channels
        return [c for c in channels if blocks[c] is not True]

    def _note_stop(self, channel: int) -> None:
        self._check_channel(channel)
        self._seen_off[channel] = False
        if self._stop_asked_at[channel] is None:
            self._stop_asked_at[channel] = self._clock()

    def _was_asked_in_vain(self, channel: int) -> bool:
        self._check_channel(channel)
        asked_at = self._stop_asked_at[channel]
        return asked_at is not None and self._clock() - asked_at >= STOP_ALONE_AFTER_S

    def _settled(self, channel: int) -> bool:
        started_at = self._started_at[channel]
        return started_at is None or self._clock() - started_at >= self._profile.start_settle_s

    def _command(self, channel: int, block: bytes) -> None:
        if self._send_blocks({channel: block})[channel] is not True:
            raise CommandRejectedError(f"channel {channel}: command not acknowledged")

    def _send_blocks(self, commands: dict[int, bytes]) -> list[ReplyBlock]:
        count = self._profile.channel_count
        payload = b"".join(commands.get(c, codec.READ_BLOCK) for c in range(count))
        size = len(commands) * codec.ACK_SIZE + (count - len(commands)) * codec.READING_SIZE
        reply = self._request(frame.KIND_CHANNELS, payload, size)
        return codec.decode_reply(reply, self._profile)

    def _request(self, kind: int, payload: bytes, reply_payload_size: int) -> bytes:
        request = frame.build(frame.Frame(self._address, kind, payload))
        raw = self._transport.exchange(request, reply_payload_size + frame.OVERHEAD)
        reply = frame.parse(raw)
        if (reply.address, reply.kind) != (self._address, kind):
            raise FrameError(f"reply from address {reply.address} kind {reply.kind}")
        return reply.payload

    def _check_channel(self, channel: int) -> None:
        if not 0 <= channel < self._profile.channel_count:
            raise ValueError(f"no channel {channel}")

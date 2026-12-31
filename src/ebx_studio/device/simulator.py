"""A tester in memory that speaks the real protocol through ``Transport``."""

import time
from collections.abc import Callable, Sequence

from ebx_studio.device import codec, frame
from ebx_studio.device.errors import LinkError, ReplyTimeoutError
from ebx_studio.device.profiles import DeviceProfile
from ebx_studio.device.sim_cell import SimCell
from ebx_studio.device.sim_channel import SimChannel

REVISION = 0x21
STEP_S = 0.1
_REQUEST_SIZES = {codec.READ: 1, codec.RUN: 8, codec.STOP: 2}


class SimulatedTester:
    """``cells`` gives the cell in each channel; None is an empty slot."""

    def __init__(
        self,
        profile: DeviceProfile,
        cells: Sequence[SimCell | None],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if len(cells) != profile.channel_count:
            raise ValueError(f"need {profile.channel_count} cells, got {len(cells)}")
        self._profile = profile
        self._channels = [SimChannel(cell) for cell in cells]
        self._clock = clock
        self._now = self._last_contact = clock()
        self.unplugged = False
        self.replies_to_drop = 0  # the command is still carried out
        self.replies_to_corrupt = 0

    def exchange(self, request: bytes, reply_size: int) -> bytes:
        reply = self.respond(request)
        if len(reply) != reply_size:
            raise ReplyTimeoutError(f"got {len(reply)} of {reply_size} bytes")
        return reply

    def respond(self, request: bytes) -> bytes:
        self._advance()
        if self.unplugged:
            raise LinkError("simulated cable is unplugged")
        parsed = frame.parse(request)
        self._last_contact = self._now
        if parsed.kind == frame.KIND_IDENTIFY:
            payload = self._identity()
        else:
            payload = self._handle_blocks(parsed.payload)
        reply = frame.build(frame.Frame(parsed.address, parsed.kind, payload))
        if self.replies_to_drop:
            self.replies_to_drop -= 1
            raise ReplyTimeoutError("simulated lost reply")
        if self.replies_to_corrupt:
            self.replies_to_corrupt -= 1
            reply = reply[:-2] + bytes([reply[-2] ^ 1]) + reply[-1:]
        return reply

    def close(self) -> None:
        """Closing the port does not stop the tester; silence does, later."""

    def _identity(self) -> bytes:
        present = bytes([1] * self._profile.channel_count)
        return codec.IDENTIFY_PAYLOAD + bytes([self._profile.type_code, REVISION]) + present

    def _handle_blocks(self, payload: bytes) -> bytes:
        reply = b""
        position = 0
        for channel in self._channels:
            kind = payload[position]
            block = payload[position : position + _REQUEST_SIZES[kind]]
            position += len(block)
            if kind == codec.READ:
                reply += codec.encode_reading(channel.reading(self._now), self._profile)
                continue
            if kind == codec.RUN:
                channel.start(codec.decode_run(block, self._profile), self._now)
            else:
                channel.stop(self._now)
            reply += bytes([kind, codec.ACCEPTED])
        return reply

    def _advance(self) -> None:
        """Catch up with the clock, including what happened while nobody asked."""
        target = self._clock()
        while self._now < target and any(c.active for c in self._channels):
            dt_s = min(STEP_S, target - self._now)
            self._now += dt_s
            silent = self._now - self._last_contact >= self._profile.silence_stop_s
            for channel in self._channels:
                if silent:
                    channel.stop(self._now)
                channel.advance(self._now, dt_s)
        self._now = target

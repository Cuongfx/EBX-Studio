"""Byte transport to a tester over a COM port."""

from typing import Protocol

import serial

from ebx_studio.device.errors import LinkError, ReplyTimeoutError

BAUD_RATE = 9600
REPLY_TIMEOUT_S = 0.8  # slowest reply measured was about 0.31 s
WRITE_TIMEOUT_S = 0.8


class Transport(Protocol):
    def exchange(self, request: bytes, reply_size: int) -> bytes:
        """Send one request and return exactly ``reply_size`` bytes."""
        ...

    def close(self) -> None: ...


class SerialTransport:
    """After a LinkError, close this one and open a new one: a replugged cable
    does not revive the old handle."""

    def __init__(self, port_name: str) -> None:
        try:
            # Also accepts pyserial URLs, which the tests use to reach a simulator.
            self._serial = serial.serial_for_url(
                port_name,
                baudrate=BAUD_RATE,
                parity=serial.PARITY_EVEN,
                bytesize=serial.EIGHTBITS,
                stopbits=serial.STOPBITS_ONE,
                timeout=REPLY_TIMEOUT_S,
                write_timeout=WRITE_TIMEOUT_S,
            )
            self._serial.dtr = True
            self._serial.rts = False
        except (serial.SerialException, OSError) as error:
            raise LinkError(f"cannot open {port_name}: {error}") from error

    def exchange(self, request: bytes, reply_size: int) -> bytes:
        try:
            self._serial.reset_input_buffer()
            self._serial.write(request)
            reply = self._serial.read(reply_size)
        except (serial.SerialException, OSError) as error:
            raise LinkError(f"link lost: {error}") from error
        if len(reply) < reply_size:
            raise ReplyTimeoutError(f"got {len(reply)} of {reply_size} bytes")
        return reply

    def close(self) -> None:
        self._serial.close()

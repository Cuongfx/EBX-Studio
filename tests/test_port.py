import pytest
import serial

from ebx_studio.device import port
from ebx_studio.device.errors import LinkError, ReplyTimeoutError


class FakeSerial:
    reply = b"1234"
    error = None

    def __init__(self, name, **settings):
        self.settings = settings

    def reset_input_buffer(self):
        if self.error:
            raise self.error

    def write(self, data):
        self.written = data

    def read(self, size):
        return self.reply[:size]


@pytest.fixture
def fake(monkeypatch):
    kind = type("Fake", (FakeSerial,), {})
    monkeypatch.setattr(port.serial, "serial_for_url", kind)
    return kind


def test_exchange(fake):
    assert port.SerialTransport("COM_TEST").exchange(b"x", 4) == b"1234"


def test_short_reply_is_a_timeout(fake):
    with pytest.raises(ReplyTimeoutError):
        port.SerialTransport("COM_TEST").exchange(b"x", 5)


def test_unplugged_cable_is_a_link_error(fake):
    transport = port.SerialTransport("COM_TEST")
    fake.error = serial.SerialException("gone")
    with pytest.raises(LinkError):
        transport.exchange(b"x", 4)


def test_missing_port_is_a_link_error():
    with pytest.raises(LinkError):
        port.SerialTransport("COM_DOES_NOT_EXIST")

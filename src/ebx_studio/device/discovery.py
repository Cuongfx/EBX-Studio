"""List serial ports, those with the tester's USB chip first."""

from dataclasses import dataclass

from serial.tools import list_ports

CH340_VENDOR = 0x1A86


@dataclass(frozen=True)
class PortInfo:
    name: str
    description: str
    likely: bool


def list_serial_ports() -> list[PortInfo]:
    """Only asks Windows; opens nothing."""
    ports = [
        PortInfo(p.device, p.description, p.vid == CH340_VENDOR) for p in list_ports.comports()
    ]
    return sorted(ports, key=lambda p: (not p.likely, len(p.name), p.name))

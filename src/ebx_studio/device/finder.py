"""Find out which serial ports have a supported tester behind them."""

import time
from collections.abc import Callable, Collection
from dataclasses import dataclass

from ebx_studio.device.client import TesterClient
from ebx_studio.device.discovery import PortInfo, list_serial_ports
from ebx_studio.device.errors import DeviceError
from ebx_studio.device.port import SerialTransport, Transport
from ebx_studio.device.profiles import PROFILES_BY_TYPE

ASK_AGAIN_S = 15.0  # the port may be in use by other software, or the tester switched off


@dataclass(frozen=True)
class Scan:
    present: frozenset[str]  # every port Windows lists
    testers: tuple[str, ...]  # those, of the ports nobody uses, where a tester answered


class PortScanner:
    """Only ports with the tester's USB chip are opened, and only the question for the
    model is sent: it starts and stops nothing. Not thread-safe."""

    def __init__(
        self,
        list_ports: Callable[[], list[PortInfo]] = list_serial_ports,
        open_transport: Callable[[str], Transport] = SerialTransport,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._list_ports = list_ports
        self._open_transport = open_transport
        self._clock = clock
        self._testers: set[str] = set()
        self._asked_at: dict[str, float] = {}

    def scan(self, in_use: Collection[str]) -> Scan:
        """``in_use`` are ports the app already talks to; they are left alone."""
        ports = self._list_ports()
        present = frozenset(port.name for port in ports)
        free = [port.name for port in ports if port.likely and port.name not in in_use]
        # Unplugged ports are forgotten: something else may come back under that name.
        self._testers.intersection_update(free)
        self._asked_at = {name: at for name, at in self._asked_at.items() if name in free}
        for name in free:
            if name not in self._testers and self._due(name):
                self._asked_at[name] = self._clock()
                if is_tester(name, self._open_transport):
                    self._testers.add(name)
        return Scan(present, tuple(name for name in free if name in self._testers))

    def _due(self, name: str) -> bool:
        asked_at = self._asked_at.get(name)
        return asked_at is None or self._clock() - asked_at >= ASK_AGAIN_S


def is_tester(port: str, open_transport: Callable[[str], Transport] = SerialTransport) -> bool:
    try:
        transport = open_transport(port)
    except DeviceError:
        return False
    try:
        # Any known profile can identify.
        profile = next(iter(PROFILES_BY_TYPE.values()))
        return TesterClient(transport, profile).identify().type_code in PROFILES_BY_TYPE
    except DeviceError:
        return False
    finally:
        transport.close()

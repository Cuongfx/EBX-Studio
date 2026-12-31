"""Testers that exist only in memory, for trying the app without hardware."""

from ebx_studio.device.port import SerialTransport, Transport
from ebx_studio.device.profiles import EBC_X0510A
from ebx_studio.device.sim_cell import SimCell
from ebx_studio.device.simulator import SimulatedTester

DEMO_PREFIX = "DEMO"

_START_SOC = (0.30, 0.45, 0.20, 0.70, 0.55, 0.12, 0.90)  # the eighth slot stays empty


def is_demo(port: str) -> bool:
    return port.startswith(DEMO_PREFIX)


class DemoPorts:
    """Keeps each demo tester alive while its connection is closed and reopened."""

    def __init__(self) -> None:
        self._testers: dict[str, SimulatedTester] = {}

    def open(self, port: str) -> Transport:
        if not is_demo(port):
            return SerialTransport(port)
        if port not in self._testers:
            cells = [SimCell(soc=soc) for soc in _START_SOC]
            self._testers[port] = SimulatedTester(EBC_X0510A, [*cells, None])
        return self._testers[port]


def open_port(port: str) -> Transport:
    return SerialTransport(port)

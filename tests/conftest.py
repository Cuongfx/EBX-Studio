import pytest

from ebx_studio.device.client import TesterClient
from ebx_studio.device.profiles import EBC_X0510A
from ebx_studio.device.sim_cell import SimCell
from ebx_studio.device.simulator import SimulatedTester


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class Bench:
    """A client wired to a simulated tester, with a cell in channel 0 only."""

    def __init__(self) -> None:
        self.clock = FakeClock()
        self.cell = SimCell()
        self.tester = SimulatedTester(EBC_X0510A, [self.cell] + [None] * 7, self.clock)
        self.client = self.new_client()
        self.client.poll()

    def new_client(self) -> TesterClient:
        return TesterClient(self.tester, EBC_X0510A, clock=self.clock)

    def wait(self, seconds: float) -> None:
        """Let time pass without contacting the tester."""
        self.clock.now += seconds

    def run(self, seconds: float, period: float = 0.5):
        """Poll regularly, as the app does; return the last channel 0 reading."""
        for _ in range(round(seconds / period)):
            self.wait(period)
            reading = self.client.poll()[0]
        return reading


@pytest.fixture(autouse=True)
def no_real_ports(monkeypatch):
    """The app looks for testers by itself: a test must never reach a real one."""
    monkeypatch.setattr("serial.tools.list_ports.comports", list)


@pytest.fixture
def bench() -> Bench:
    return Bench()

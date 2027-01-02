"""Testers are found by asking, without disturbing anything."""

from types import SimpleNamespace

from ebx_studio.app.events import LinkState
from ebx_studio.core.models import DischargeCommand
from ebx_studio.device import frame
from ebx_studio.device.discovery import PortInfo
from ebx_studio.device.errors import LinkError, ReplyTimeoutError
from ebx_studio.device.finder import ASK_AGAIN_S, PortScanner
from ebx_studio.device.profiles import EBC_X0510A
from ebx_studio.device.sim_cell import SimCell
from ebx_studio.device.simulator import SimulatedTester
from ebx_studio.storage.settings import SavedTester
from ebx_studio.ui.tester_finder import Found, TesterFinder


class Silent:
    def exchange(self, request, reply_size):
        raise ReplyTimeoutError("nothing")

    def close(self):
        pass


class Desk:
    """Ports with something behind them; None cannot be opened."""

    def __init__(self, clock, **devices):
        self.devices = devices
        self.opened = []
        self.unlikely = set()
        self.scanner = PortScanner(self.ports, self.open, clock)

    def ports(self):
        return [PortInfo(name, "", name not in self.unlikely) for name in self.devices]

    def open(self, name):
        self.opened.append(name)
        if self.devices[name] is None:
            raise LinkError("in use")
        return self.devices[name]


def simulated(clock):
    return SimulatedTester(EBC_X0510A, [SimCell() for _ in range(8)], clock)


def test_only_a_tester_that_answers_is_found(bench):
    desk = Desk(bench.clock, COM3=Silent(), COM4=simulated(bench.clock), COM5=None)
    scan = desk.scanner.scan(())
    assert scan.testers == ("COM4",)
    assert scan.present == {"COM3", "COM4", "COM5"}


def test_ports_in_use_or_with_another_chip_are_not_opened(bench):
    desk = Desk(bench.clock, COM1=Silent(), COM4=simulated(bench.clock))
    desk.unlikely = {"COM1"}
    assert desk.scanner.scan({"COM4"}).testers == ()
    assert desk.opened == []


def test_a_port_is_not_asked_all_the_time(bench):
    desk = Desk(bench.clock, COM3=Silent(), COM4=simulated(bench.clock))
    for _ in range(3):
        assert desk.scanner.scan(()).testers == ("COM4",)
    assert desk.opened == ["COM3", "COM4"]
    bench.wait(ASK_AGAIN_S)
    desk.scanner.scan(())
    assert desk.opened == ["COM3", "COM4", "COM3"]
    del desk.devices["COM4"]
    assert desk.scanner.scan(()).testers == ()
    desk.devices["COM4"] = Silent()  # something else came back under that name
    assert desk.scanner.scan(()).testers == ()


def test_looking_sends_nothing_but_the_question(bench):
    """A channel that runs keeps running."""
    bench.client.start(0, DischargeCommand(0.5, 2.0))
    bench.wait(2)
    sent = []
    wire = SimpleNamespace(
        exchange=lambda request, size: sent.append(request) or bench.tester.exchange(request, size),
        close=lambda: None,
    )
    scanner = PortScanner(lambda: [PortInfo("COM4", "", True)], lambda name: wire, bench.clock)
    assert scanner.scan(()).testers == ("COM4",)
    assert [frame.parse(request).kind for request in sent] == [frame.KIND_IDENTIFY]
    bench.wait(1)
    assert bench.client.poll()[0].current_abs_a > 0.4


def test_a_tester_moved_only_if_there_is_no_doubt():
    one, two = SavedTester("A", "COM6"), SavedTester("B", "COM7")
    assert Found(("COM4",), (one,)).moved is one
    assert Found(("COM4",), (one, two)).moved is None
    assert Found(("COM4", "COM5"), (one,)).moved is None
    assert Found(("COM4",)).moved is None


def test_a_tester_is_lost_when_its_port_is_gone():
    links = {}
    finder = SimpleNamespace(
        _context=SimpleNamespace(store=SimpleNamespace(link=links.get)),
    )
    scan = SimpleNamespace(present={"COM4"})

    def lost(port):
        return TesterFinder._is_lost(finder, SavedTester("A", port), scan)

    assert lost("COM6") and not lost("COM4") and not lost("DEMO1")
    links["A"] = LinkState.LOST
    assert lost("COM6") and not lost("COM4")
    links["A"] = LinkState.WRONG_DEVICE
    assert lost("COM4")
    links["A"] = LinkState.CONNECTED
    assert not lost("COM6")

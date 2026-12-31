import pytest
from conftest import FakeClock

from ebx_studio.watchdog.messages import Beat, Goodbye, Release, TakeOver, from_line, to_line
from ebx_studio.watchdog.monitor import Monitor


@pytest.fixture
def clock():
    return FakeClock()


def wait(monitor, clock, seconds):
    for _ in range(seconds):
        clock.now += 1
        if monitor.app_is_hung():
            return True
    return False


@pytest.mark.parametrize("message", [Beat("COM6", True), TakeOver("a"), Release("b"), Goodbye()])
def test_lines_round_trip(message):
    assert from_line(to_line(message)) == message


def test_death_stops_only_ports_with_output(clock):
    monitor = Monitor(clock)
    monitor.receive(Beat("COM6", True))
    monitor.receive(Beat("COM7", False))
    monitor.receive(Beat("COM8", True))
    monitor.receive(Release("COM8"))
    assert monitor.app_died() == {"COM6"} and monitor.finished


def test_hang(clock):
    monitor = Monitor(clock)
    monitor.receive(Beat("COM6", True))
    assert not wait(monitor, clock, 14)
    monitor.receive(Beat("COM6", True))
    assert not wait(monitor, clock, 14)
    assert wait(monitor, clock, 3)


def test_idle_app_is_never_called_hung(clock):
    monitor = Monitor(clock)
    monitor.receive(Beat("COM6", False))
    assert not wait(monitor, clock, 100)


def test_sleeping_computer_is_not_a_hang(clock):
    monitor = Monitor(clock)
    monitor.receive(Beat("COM6", True))
    wait(monitor, clock, 2)
    clock.now += 3600
    assert not monitor.app_is_hung()
    assert not wait(monitor, clock, 10)


def test_takeover_stops_at_once(clock):
    monitor = Monitor(clock)
    monitor.receive(Beat("COM6", True))
    assert monitor.receive(TakeOver("COM6")) == {"COM6"}
    assert monitor.app_died() == set()

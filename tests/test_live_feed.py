"""What the app tells other programs about every channel."""

import json
import time
from datetime import UTC, datetime

import pytest

from ebx_studio.app.events import ChannelSampled, LinkChanged, LinkState
from ebx_studio.app.live_feed import LiveFeed, read_now
from ebx_studio.core.conditions import StepProgress
from ebx_studio.core.faults import Fault, FaultCode
from ebx_studio.core.models import ChannelReading, Mode
from ebx_studio.core.run_types import Phase, RunStatus
from ebx_studio.liveview.test_status import TestState, read, set_line

AT = datetime(2027, 1, 1, tzinfo=UTC)


@pytest.fixture
def feed(tmp_path):
    made = LiveFeed(tmp_path / "live.json")
    made.add("T", "COM4")
    return made


def sample(channel, current_a=0.0, run=None, run_id=None):
    mode = Mode.DISCHARGE_CC if current_a else None
    reading = ChannelReading(bool(current_a), current_a, 3.3, 0.0, 0.0, mode)
    return ChannelSampled(AT, channel, reading, run_id, run)


def now(feed, tmp_path):
    feed._write(is_open=True)
    return read_now(tmp_path / "live.json").testers[0]


def test_it_shows_channels_with_and_without_a_test(feed, tmp_path):
    fault = Fault(FaultCode.OVER_TIME, actual=2, limit=1)
    feed.receive("T", LinkChanged(AT, LinkState.CONNECTED))
    feed.receive("T", sample(0))
    feed.receive("T", sample(2, 0.5, RunStatus(Phase.RUNNING, 0, {}, StepProgress(), fault), 7))
    shown = now(feed, tmp_path)
    assert (shown.port, shown.link) == ("COM4", "connected")
    idle, busy = shown.channels[0], shown.channels[2]
    assert (idle.voltage_v, idle.run_id, idle.phase) == (3.3, None, None)
    assert (busy.current_a, busy.run_id, busy.phase, busy.fault) == (
        -0.5,
        7,
        "running",
        "over_time",
    )
    assert busy.at == AT.timestamp()  # not when it was written: a stuck tester must show


def test_old_readings_go_when_the_link_is_lost(feed, tmp_path):
    feed.receive("T", LinkChanged(AT, LinkState.CONNECTED))
    feed.receive("T", sample(0))
    feed.receive("T", LinkChanged(AT, LinkState.LOST))
    assert now(feed, tmp_path).channels == {}
    feed.remove("T")
    feed.receive("T", sample(0))  # one that was still on its way
    feed._write(is_open=True)
    assert read_now(tmp_path / "live.json").testers == ()


def test_it_writes_by_itself_and_says_goodbye(feed, tmp_path):
    path = tmp_path / "live.json"
    assert read_now(path) is None
    feed.start()
    end = time.monotonic() + 5
    while not path.exists():
        assert time.monotonic() < end
        time.sleep(0.02)
    assert read_now(path).open
    feed.close()
    assert not read_now(path).open


def test_a_file_that_cannot_be_written_harms_nothing(tmp_path, caplog):
    feed = LiveFeed(tmp_path / "missing" / "live.json")
    feed._write(is_open=True)
    feed._write(is_open=True)
    assert len(caplog.records) == 1


def test_the_list_of_tests_is_kept_in_order(tmp_path):
    assert read(tmp_path) == ()
    set_line(tmp_path, "A1", TestState.WAITING, "app")
    set_line(tmp_path, "A2", TestState.WAITING)
    set_line(tmp_path, "A1", TestState.PASSED)
    lines = [(line.name, line.state.value, line.text) for line in read(tmp_path)]
    assert lines == [("A1", "passed", "app"), ("A2", "waiting", "")]
    assert json.loads((tmp_path / "tests.json").read_text(encoding="utf-8"))

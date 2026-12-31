"""A TesterLoop on a simulated tester and a fake clock."""

from conftest import FakeClock

from ebx_studio.app.events import ChannelFaulted, ChannelSampled, LinkChanged, StepFinished
from ebx_studio.app.tester_loop import TesterLoop
from ebx_studio.core.protection import ChannelLimits
from ebx_studio.device.errors import LinkError
from ebx_studio.device.profiles import EBC_X0510A
from ebx_studio.device.sim_cell import SimCell
from ebx_studio.device.simulator import SimulatedTester

LIMITS = ChannelLimits(min_voltage_v=2.0, max_voltage_v=3.7, max_current_a=5.0)


class LoopBench:
    def __init__(self, cell_count=1):
        self.clock = FakeClock()
        self.cells = [SimCell() for _ in range(cell_count)] + [None] * (8 - cell_count)
        self.tester = SimulatedTester(EBC_X0510A, self.cells, self.clock)
        self.events = []
        self.loop = TesterLoop(self._open, EBC_X0510A, self.events.append, self.clock)

    def _open(self):
        if self.tester.unplugged:
            raise LinkError("no such port")
        return self.tester

    def start(self, program, channel=0, limits=LIMITS):
        self.loop.start_program(channel, program, limits)

    def run(self, seconds, period=0.5):
        for _ in range(round(seconds / period)):
            self.clock.now += period
            self.loop.tick()

    def run_until_end(self, channel=0, max_s=60_000):
        for _ in range(int(max_s * 2)):
            self.run(0.5)
            if self.loop.runner(channel).ended:
                return self.status(channel)
        raise AssertionError(f"did not end: {self.status(channel)}")

    def status(self, channel=0):
        return self.loop.runner(channel).status

    def true_reading(self, channel=0):
        """What the output is really doing, without going through the protocol."""
        self.tester._advance()
        return self.tester._channels[channel].reading(self.clock.now)

    def _of(self, kind):
        return [e for e in self.events if isinstance(e, kind)]

    @property
    def results(self):
        return [e.result for e in self._of(StepFinished)]

    @property
    def faults(self):
        return [e.fault.code for e in self._of(ChannelFaulted)]

    @property
    def links(self):
        return [e.state for e in self._of(LinkChanged)]

    def samples(self, channel=0):
        return [e for e in self._of(ChannelSampled) if e.channel == channel]

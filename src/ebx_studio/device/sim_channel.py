"""One simulated channel, copying the behaviour measured on the real tester."""

from ebx_studio.core.models import ChannelReading, ChargeCommand, Command
from ebx_studio.device.sim_cell import SimCell

RUN_FLAG_DELAY_S = 0.4
TURN_ON_DELAY_S = 0.8
TURN_OFF_DELAY_S = 0.85


class SimChannel:
    def __init__(self, cell: SimCell | None) -> None:
        self.cell = cell
        self._command: Command | None = None  # what the output is doing now
        self._started_at = 0.0
        self._stopping_at: float | None = None
        self._capacity_ah = 0.0
        self._energy_wh = 0.0

    @property
    def active(self) -> bool:
        return self._command is not None

    def start(self, command: Command, now: float) -> None:
        """While the output is still on, the old command survives the new one.

        Measured for current only; that voltage limits and direction also
        survive is an assumption.
        """
        self._capacity_ah = self._energy_wh = 0.0
        self._stopping_at = None
        if self._command is None and self.cell is not None:
            self._command = command
            self._started_at = now

    def stop(self, now: float) -> None:
        if self._command is not None and self._stopping_at is None:
            self._stopping_at = now

    def advance(self, now: float, dt_s: float) -> None:
        if self._stopping_at is not None and now - self._stopping_at >= TURN_OFF_DELAY_S:
            self._turn_off()
        if self._command is None or self.cell is None or not self._output_on(now):
            return
        current_a = self._signed_current()
        voltage_v = self.cell.voltage_v(current_a)
        amp_hours = abs(current_a) * dt_s / 3600
        self._capacity_ah += amp_hours
        self._energy_wh += amp_hours * voltage_v
        self.cell.pass_charge(current_a * dt_s / 3600)
        if self._reached_cutoff():
            self._turn_off()

    def reading(self, now: float) -> ChannelReading:
        current_a = self._signed_current() if self._output_on(now) else 0.0
        flag_up = self.active and now - self._started_at >= RUN_FLAG_DELAY_S
        return ChannelReading(
            running=flag_up and self._stopping_at is None,
            current_abs_a=abs(current_a),
            voltage_v=self.cell.voltage_v(current_a) if self.cell else 0.0,
            capacity_ah=self._capacity_ah,
            energy_wh=self._energy_wh,
        )

    def _output_on(self, now: float) -> bool:
        return self.active and now - self._started_at >= TURN_ON_DELAY_S

    def _signed_current(self) -> float:
        command, cell = self._command, self.cell
        if command is None or cell is None:
            return 0.0
        if isinstance(command, ChargeCommand):
            cv_limit_a = (command.ceiling_v - cell.open_circuit_v) / cell.resistance_ohm
            return max(0.0, min(command.current_a, cv_limit_a))
        return -command.current_a

    def _reached_cutoff(self) -> bool:
        command, cell = self._command, self.cell
        if command is None or cell is None:
            return False
        current_a = self._signed_current()
        if isinstance(command, ChargeCommand):
            return current_a <= command.cutoff_a
        return cell.voltage_v(current_a) <= command.cutoff_v

    def _turn_off(self) -> None:
        self._command = None
        self._stopping_at = None

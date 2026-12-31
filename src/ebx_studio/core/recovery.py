"""Work out what happened between the last saved reading and a restart."""

from enum import Enum

from ebx_studio.core.models import ChannelReading, Mode
from ebx_studio.core.protection import NO_CELL_V
from ebx_studio.core.run_types import Checkpoint

# The tester runs on for about 30 s without contact; anything beyond this
# cannot be the same run, for example after other software used the channel.
MAX_UNSEEN_S = 45.0
SAME_CELL_NOISE_V = 0.03
MAX_RELAXATION_V = 1.0
MAX_IDLE_CHANGE_V = 0.10


class CellCheck(Enum):
    OK = "ok"
    MISSING = "missing"
    DIFFERENT = "different"  # the voltage does not fit; ask the user


def unseen_output(saved: Checkpoint, reading: ChannelReading) -> tuple[float, float, float]:
    """Seconds, Ah and Wh to add, from the counters the tester kept."""
    grown_ah = reading.capacity_ah - saved.counter_ah
    grown_wh = reading.energy_wh - saved.counter_wh
    if not saved.running or saved.current_abs_a <= 0 or grown_ah < 0 or grown_wh < 0:
        return 0.0, 0.0, 0.0
    seconds = grown_ah / saved.current_abs_a * 3600
    if seconds > MAX_UNSEEN_S + 0.001 / saved.current_abs_a * 3600:  # counter step is 1 mAh
        return 0.0, 0.0, 0.0
    return seconds, grown_ah, grown_wh


def check_cell(saved: Checkpoint, mode: Mode | None, voltage_v: float) -> CellCheck:
    """Compare the resting voltage now with the last one saved. A cell recovers
    upwards after a discharge and downwards after a charge."""
    if voltage_v < NO_CELL_V:
        return CellCheck.MISSING
    change_v = voltage_v - saved.voltage_v
    if saved.current_abs_a == 0 or mode is None:
        fits = abs(change_v) <= MAX_IDLE_CHANGE_V
    elif mode is Mode.DISCHARGE_CC:
        fits = -SAME_CELL_NOISE_V <= change_v <= MAX_RELAXATION_V
    else:
        fits = -MAX_RELAXATION_V <= change_v <= SAME_CELL_NOISE_V
    return CellCheck.OK if fits else CellCheck.DIFFERENT

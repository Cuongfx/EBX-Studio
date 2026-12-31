"""The one word that describes a channel, with its colour and symbol."""

from enum import Enum

from ebx_studio.app.events import ChannelSampled, LinkState
from ebx_studio.core.protection import NO_CELL_V
from ebx_studio.core.run_types import Phase
from ebx_studio.ui.theme import Palette


class ChannelState(Enum):
    DISCONNECTED = "disconnected"
    EMPTY = "empty"
    READY = "ready"
    CHARGING = "charging"
    DISCHARGING = "discharging"
    RESTING = "resting"
    SWITCHING = "switching"
    PAUSED = "paused"
    FINISHED = "finished"
    STOPPED = "stopped"
    FAULT = "fault"


BUSY = frozenset(
    {
        ChannelState.CHARGING,
        ChannelState.DISCHARGING,
        ChannelState.RESTING,
        ChannelState.SWITCHING,
    }
)

SYMBOLS = {
    ChannelState.DISCONNECTED: "⊘",
    ChannelState.EMPTY: "–",
    ChannelState.READY: "○",
    ChannelState.CHARGING: "▲",
    ChannelState.DISCHARGING: "▼",
    ChannelState.RESTING: "◆",
    ChannelState.SWITCHING: "◇",
    ChannelState.PAUSED: "❚❚",
    ChannelState.FINISHED: "✓",
    ChannelState.STOPPED: "■",
    ChannelState.FAULT: "!",
}

_PHASES = {
    Phase.PAUSED: ChannelState.PAUSED,
    Phase.FINISHED: ChannelState.FINISHED,
    Phase.STOPPED: ChannelState.STOPPED,
    Phase.RESTING: ChannelState.RESTING,
}


def state_of(sample: ChannelSampled | None, link: LinkState | None) -> ChannelState:
    if sample is None or link is not LinkState.CONNECTED:
        return ChannelState.DISCONNECTED
    run = sample.run
    if run is not None and run.fault is not None:
        return ChannelState.FAULT
    if run is None or run.phase in (Phase.FINISHED, Phase.STOPPED):
        if sample.reading.voltage_v < NO_CELL_V:
            return ChannelState.EMPTY
        if run is None:
            return ChannelState.READY
    return state_in(run.phase, sample.reading.current_a or 0.0)


def state_in(phase: Phase, current_a: float) -> ChannelState:
    """Of a channel with a run that has no fault."""
    if phase in _PHASES:
        return _PHASES[phase]
    if current_a == 0:
        return ChannelState.SWITCHING
    return ChannelState.CHARGING if current_a > 0 else ChannelState.DISCHARGING


def state_color(state: ChannelState, palette: Palette) -> str:
    return {
        ChannelState.READY: palette.ready,
        ChannelState.CHARGING: palette.charge,
        ChannelState.DISCHARGING: palette.discharge,
        ChannelState.PAUSED: palette.ink,
        ChannelState.FINISHED: palette.ink,
        ChannelState.FAULT: palette.alert,
    }.get(state, palette.muted)


def state_style(state: ChannelState, palette: Palette) -> str:
    """For the label with the symbol and the word."""
    color = state_color(state, palette)
    if state is ChannelState.FAULT:
        return (
            f"background: {color}; color: {palette.alert_ink}; font-weight: 600;"
            " border-radius: 4px; padding: 1px 8px;"
        )
    return f"color: {color}; font-weight: 600;"

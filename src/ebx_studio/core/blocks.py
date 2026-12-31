"""Steps that stand for many: written, shown and edited as one."""

from dataclasses import dataclass

from ebx_studio.core.c_rate import CurrentSetting
from ebx_studio.core.profile import CurrentProfile


@dataclass(frozen=True)
class OcvStep:
    """A full charge, then a very slow discharge and charge, resting after each."""

    prepare_current: CurrentSetting
    prepare_voltage_v: float
    prepare_cutoff: CurrentSetting
    discharge_current: CurrentSetting
    min_voltage_v: float
    charge_current: CurrentSetting
    charge_voltage_v: float
    charge_cutoff: CurrentSetting
    rest_after_prepare_s: float = 3600
    rest_after_discharge_s: float = 7200
    rest_after_charge_s: float = 7200
    include_charge: bool = True
    sample_every_s: float | None = None


@dataclass(frozen=True)
class Pulse:
    """One HPPC pulse with its own current, voltage limit, length and rest."""

    charging: bool
    current: CurrentSetting
    voltage_limit_v: float
    duration_s: float
    rest_after_s: float


@dataclass(frozen=True)
class SocStep:
    """The discharge that lowers the state of charge after a level's pulses."""

    current: CurrentSetting
    voltage_limit_v: float
    duration_s: float
    rest_after_s: float


@dataclass(frozen=True)
class Level:
    """One state of charge. Nothing in it is shared with the other levels."""

    pulses: tuple[Pulse, ...]
    soc_step: SocStep


@dataclass(frozen=True)
class HppcStep:
    """Pulses at several states of charge. The cell should be full before it."""

    levels: tuple[Level, ...]
    sample_every_s: float | None = None


@dataclass(frozen=True)
class PulseStep:
    """A current that follows a file. ``None`` is what the user has yet to choose:
    the file does not say it, and a wrong guess would be harmful."""

    name: str
    profile: CurrentProfile | None
    in_c: bool | None  # the values are C-rates, not amperes
    positive_is_charge: bool | None
    max_current_a: float  # a higher peak scales the whole profile down
    max_voltage_v: float
    min_voltage_v: float
    segment_s: float = 10
    repeats: int = 1
    sample_every_s: float | None = None
    # CC-CV: the profile is run again until the voltage is reached, then held until
    # the current falls to this. None is CC. Only for a profile that only charges.
    cv_cutoff: CurrentSetting | None = None

    @property
    def complete(self) -> bool:
        return None not in (self.profile, self.in_c, self.positive_is_charge)

    @property
    def directions(self) -> set[bool]:
        """True if some of it charges, False if some of it discharges."""
        if not self.complete:
            return set()
        return {(value > 0) == self.positive_is_charge for value in self.profile.values if value}

    @property
    def holds_voltage(self) -> bool:
        return self.cv_cutoff is not None and self.directions == {True}


type Block = OcvStep | HppcStep | PulseStep

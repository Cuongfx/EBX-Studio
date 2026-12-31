"""Capacity, rate and cycle-life tests."""

from ebx_studio.core.c_rate import CRate, CurrentSetting
from ebx_studio.core.program import (
    ChargeStep,
    DischargeStep,
    LoopStep,
    Program,
    RestStep,
    Step,
)


def cycling(
    charge: CurrentSetting,
    charge_cutoff: CurrentSetting,
    discharge: CurrentSetting,
    max_voltage_v: float,
    min_voltage_v: float,
    rest_s: float,
    cycles: int,
    cell_capacity_ah: float | None,
) -> Program:
    """One cycle measures capacity; many measure cycle life."""
    return Program(
        (
            ChargeStep(charge, max_voltage_v, charge_cutoff),
            RestStep(rest_s),
            DischargeStep(discharge, min_voltage_v),
            RestStep(rest_s),
            LoopStep(0, cycles),
        ),
        cell_capacity_ah,
    )


def rate_test(
    charge: CurrentSetting,
    charge_cutoff: CurrentSetting,
    rates: tuple[CRate, ...],
    max_voltage_v: float,
    min_voltage_v: float,
    rest_s: float,
    cell_capacity_ah: float,
) -> Program:
    """The same charge, then a discharge at each rate in turn."""
    steps: list[Step] = []
    for rate in rates:
        steps += [
            ChargeStep(charge, max_voltage_v, charge_cutoff),
            RestStep(rest_s),
            DischargeStep(rate, min_voltage_v),
            RestStep(rest_s),
        ]
    return Program(tuple(steps), cell_capacity_ah)

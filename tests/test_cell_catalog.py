"""The cell types that come with the app, and how their limits act."""

import json
from dataclasses import replace

import pytest

from ebx_studio.core.c_rate import Amps, CRate
from ebx_studio.core.cell_catalog import CATALOG, HAIDI
from ebx_studio.core.faults import FaultCode
from ebx_studio.core.models import ChannelReading, Mode
from ebx_studio.core.program import ChargeStep, DischargeStep, Program
from ebx_studio.core.protection import ChannelLimits, ProtectionMonitor
from ebx_studio.core.validation import IssueCode, validate
from ebx_studio.device.profiles import EBC_X0510A
from ebx_studio.storage.settings import SettingsStore
from ebx_studio.ui.program.hppc_table import new_hppc
from ebx_studio.ui.program.ocv_editor import new_ocv

LIMITS = ChannelLimits(2.4, 4.25, 8, 2)


@pytest.mark.parametrize("cell", CATALOG, ids=lambda cell: cell.name)
def test_every_cell_can_be_tested_with_the_starting_values(cell):
    limits, hardware = cell.limits, EBC_X0510A.hardware_limits
    assert limits.charge_a <= 10 and limits.discharge_a <= 10
    assert limits.min_voltage_v < cell.discharge_voltage_v
    assert limits.max_voltage_v > cell.charge_voltage_v
    steps = (
        ChargeStep(CRate(0.5), cell.charge_voltage_v, Amps(cell.charge_cutoff_a)),
        DischargeStep(CRate(0.5), cell.discharge_voltage_v),
        new_ocv(cell),
        new_hppc(cell),
    )
    assert validate(Program(steps, cell.capacity_ah), limits, hardware) == []


def test_each_direction_has_its_own_limit():
    def issues(step):
        found = validate(Program((step,), 3.4), LIMITS, EBC_X0510A.hardware_limits)
        return [issue.code for issue in found]

    assert issues(DischargeStep(Amps(8), 2.5)) == []
    assert issues(ChargeStep(Amps(2), 4.2, Amps(0.1))) == []
    assert issues(ChargeStep(Amps(3), 4.2, Amps(0.1))) == [IssueCode.CURRENT_OUT_OF_RANGE]

    def fault(mode, current_a):
        reading = ChannelReading(True, current_a, 3.6, 0, 0, mode)
        violation = ProtectionMonitor(LIMITS).check(reading)
        return violation and (violation.code, violation.limit)

    assert fault(Mode.CHARGE_CC_CV, 3) == (FaultCode.OVER_CURRENT, 2)
    assert fault(Mode.DISCHARGE_CC, 3) is None and fault(None, 3) is None
    assert fault(Mode.DISCHARGE_CC, 9) == (FaultCode.OVER_CURRENT, 8)


def test_older_settings_get_the_cells_once_and_keep_their_own(tmp_path):
    path = tmp_path / "settings.json"
    old_limits = {"type": "ChannelLimits", "min_voltage_v": 1.9, "max_voltage_v": 3.7}
    mine = {
        "type": "CellProfile",
        "name": HAIDI.name,
        "capacity_ah": 3.9,  # changed by the user
        "charge_voltage_v": 3.65,
        "discharge_voltage_v": 2.0,
        "limits": {**old_limits, "max_current_a": 6.0},
        "charge_cutoff_a": 0.08,
    }
    path.write_text(json.dumps({"type": "Settings", "language": "en", "cells": [mine]}))
    store = SettingsStore(path)
    cells = store.current.cells
    assert len(cells) == len(CATALOG) and cells[0].capacity_ah == 3.9
    assert cells[0].limits.charge_a == cells[0].limits.discharge_a == 6
    store.save(replace(store.current, cells=cells[:3]))
    assert SettingsStore(path).current.cells == cells[:3]  # deleted ones do not come back

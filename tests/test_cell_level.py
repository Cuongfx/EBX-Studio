"""The level of a cell from only the latest results."""

import random

from ebx_studio.core.c_rate import Amps
from ebx_studio.core.cell_level import StepCharge, cell_level, since_known
from ebx_studio.core.conditions import StepProgress
from ebx_studio.core.program import ChargeStep, DischargeStep, Program, RestStep
from ebx_studio.core.run_types import EndReason, StepResult

PROGRAM = Program(
    (
        ChargeStep(Amps(4), 3.65, Amps(0.08)),
        RestStep(5),
        DischargeStep(Amps(4), 2.0),
        ChargeStep(Amps(4), 3.65, Amps(0.2), constant_voltage=False),
    ),
    4.0,
)


def level(results):
    charges = [
        StepCharge(it.step_index, it.completed_passes, it.progress.capacity_ah, it.reason)
        for it in results
    ]
    return cell_level(PROGRAM, charges, None)


def result(index, reason, ah=0.5):
    return StepResult(index, {}, reason, StepProgress(capacity_ah=ah))


def test_the_latest_results_give_the_same_level_as_all():
    chance = random.Random(1)
    reasons = [EndReason.CONDITION, EndReason.CONDITION, EndReason.CUTOFF, EndReason.SKIPPED]
    for _ in range(300):
        results = [
            result(chance.randrange(4), chance.choice(reasons), chance.random())
            for _ in range(chance.randrange(12))
        ]
        assert level(since_known(PROGRAM, results)) == level(results)


def test_only_what_follows_a_full_cell_is_needed():
    full = result(0, EndReason.CUTOFF)
    results = [result(2, EndReason.CONDITION)] * 50 + [full, result(2, EndReason.CONDITION)]
    assert list(since_known(PROGRAM, results)) == results[-2:]

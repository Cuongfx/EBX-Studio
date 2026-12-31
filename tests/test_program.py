import pytest

from ebx_studio.core.c_rate import Amps, CRate
from ebx_studio.core.conditions import Comparison, Criterion, EndCondition, Quantity
from ebx_studio.core.cursor import ProgramCursor
from ebx_studio.core.models import ChargeCommand
from ebx_studio.core.preview import preview
from ebx_studio.core.program import ChargeStep, DischargeStep, LoopStep, Program, RestStep
from ebx_studio.core.protection import ChannelLimits
from ebx_studio.core.validation import IssueCode, validate
from ebx_studio.device.profiles import EBC_X0510A

LIMITS = ChannelLimits(2.0, 3.7, 5.0)
REST = RestStep(1)
LONG = Criterion(Quantity.ELAPSED_S, Comparison.AT_LEAST, 10)


def visit(*steps):
    cursor = ProgramCursor(Program(steps))
    seen = []
    while not cursor.finished:
        seen.append(cursor.index)
        cursor.advance()
    return seen


def issues(*steps, capacity=4.0, limits=LIMITS):
    found = validate(Program(steps, capacity), limits, EBC_X0510A.hardware_limits)
    return [(i.code, i.step_index) for i in found]


def test_loop_counts_total_passes():
    assert visit(REST, REST, LoopStep(0, 3)) == [0, 1] * 3
    assert visit(REST, LoopStep(0, 1), REST) == [0, 2]


def test_nested_loops_start_over():
    assert visit(REST, REST, LoopStep(1, 2), LoopStep(0, 2)) == [0, 1, 1, 0, 1, 1]


def test_loop_whose_target_is_another_loop():
    assert visit(REST, LoopStep(0, 2), LoopStep(1, 2)) == [0, 0, 0]


def test_far_more_than_30_steps():
    assert len(visit(*[REST] * 5000)) == 5000


def test_c_rate_uses_cell_capacity():
    step = ChargeStep(CRate(0.5), 3.65, CRate(0.02))
    assert Program((step,), 4.0).command_for(step) == ChargeCommand(2.0, 3.65, 0.08)


def test_a_good_program_has_no_issues():
    assert not issues(
        ChargeStep(CRate(0.5), 3.65, CRate(0.02)),
        REST,
        DischargeStep(Amps(4), 2.0, (EndCondition((LONG,), goto=4),)),
        LoopStep(0, 500),
    )


@pytest.mark.parametrize(
    ("step", "code"),
    [
        (DischargeStep(Amps(5.1), 2.5), IssueCode.CURRENT_OUT_OF_RANGE),
        (DischargeStep(Amps(0.001), 2.5), IssueCode.CURRENT_OUT_OF_RANGE),
        (DischargeStep(Amps(float("nan")), 2.5), IssueCode.CURRENT_OUT_OF_RANGE),
        (DischargeStep(Amps(1), 1.9), IssueCode.VOLTAGE_OUT_OF_RANGE),
        (ChargeStep(Amps(1), 3.8, Amps(0.1)), IssueCode.VOLTAGE_OUT_OF_RANGE),
        (ChargeStep(Amps(1), 3.6, Amps(1)), IssueCode.CUTOFF_CURRENT_INVALID),
        (RestStep(0), IssueCode.DURATION_INVALID),
        (LoopStep(1, 2), IssueCode.LOOP_INVALID),
        (LoopStep(0, 0), IssueCode.LOOP_INVALID),
        (DischargeStep(Amps(1), 2.5, (EndCondition(()),)), IssueCode.CONDITION_INVALID),
        (DischargeStep(Amps(1), 2.5, (EndCondition((LONG,), 0),)), IssueCode.GOTO_NOT_FORWARD),
        (DischargeStep(Amps(1), 2.5, (EndCondition((LONG,), 9),)), IssueCode.GOTO_NOT_FORWARD),
    ],
)
def test_mistakes_are_found(step, code):
    assert issues(REST, step) == [(code, 1)]


def test_missing_capacity_and_empty_program():
    assert issues(DischargeStep(CRate(1), 2.5), capacity=None) == [(IssueCode.CAPACITY_NEEDED, 0)]
    assert issues() == [(IssueCode.EMPTY_PROGRAM, None)]


def test_limits_must_make_sense():
    assert (IssueCode.LIMITS_INVALID, None) in issues(REST, limits=ChannelLimits(3.7, 2.0, 5))


def test_preview_ends_where_an_empty_cell_ends_the_program():
    ten_minutes = (EndCondition((Criterion(Quantity.ELAPSED_S, Comparison.AT_LEAST, 600),)),)
    step = DischargeStep(Amps(4), 2.0, ten_minutes, goto_at_cutoff=6)
    shown = preview(Program((step,) * 6, 4.0), 4.0)  # starts half full: 30 minutes
    assert shown.complete and shown.duration_s == pytest.approx(1800)
    assert all(segment.duration_s > 1 for segment in shown.segments[:3])
    assert len(shown.segments) <= 4

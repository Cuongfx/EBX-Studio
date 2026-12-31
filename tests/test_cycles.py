from dataclasses import dataclass

from ebx_studio.core.c_rate import Amps
from ebx_studio.core.cursor import ProgramCursor
from ebx_studio.core.cycle_totals import CycleTotal, cycle_totals, loops
from ebx_studio.core.cycles import cycles
from ebx_studio.core.program import ChargeStep, DischargeStep, LoopStep, Program, RestStep
from ebx_studio.core.timeline import timeline
from ebx_studio.storage.run_names import run_name, unique

NESTED = Program((RestStep(10), RestStep(20), LoopStep(1, 3), RestStep(5), LoopStep(0, 2)), 4.0)


def test_nested_cycles_are_counted_from_the_outside():
    cursor, seen = ProgramCursor(NESTED), []
    while not cursor.finished:
        found = cycles(NESTED, cursor.index, cursor.completed_passes)
        seen.append((cursor.index, *(cycle.number for cycle in found)))
        cursor.advance()
    one = lambda n: [(0, n), (1, n, 1), (1, n, 2), (1, n, 3), (3, n)]  # noqa: E731
    assert seen == one(1) + one(2)


def test_time_left_counts_every_pass():
    line = timeline(NESTED)
    assert line.total_s == 2 * (10 + 3 * 20 + 5)
    assert line.left_s(0, {}, 4) == 146
    assert line.left_s(1, {2: 2, 4: 1}, 0) == 20 + 5
    assert line.left_s(1, {2: 2, 4: 1}, 99) == 5  # it takes longer than expected
    assert line.left_s(3, {2: 7}, 0) is None
    # Half of 4 Ah at 1 A.
    assert timeline(Program((DischargeStep(Amps(1), 2.0),), 4.0)).total_s == 7200
    assert timeline(Program((DischargeStep(Amps(1), 2.0),))) is None  # capacity not known


def test_names_have_no_spaces_and_suit_windows():
    assert run_name("Haidi_test1", "EBC-X 1", 1) == "Haidi_test1_EBC-X_1_2"
    assert run_name(" a  b/c:1? ", "T", 0) == "a_b-c-1-_T_1"
    assert unique("a", {"a", "a(2)"}.__contains__) == "a(3)"


@dataclass(frozen=True)
class Row:
    step_index: int
    completed_passes: dict[int, int]
    capacity_ah: float = 1.0


def test_charge_is_summed_for_each_pass_of_the_chosen_loop():
    out = DischargeStep(Amps(1), 2.0)
    program = Program(
        (out, ChargeStep(Amps(1), 3.6, Amps(0.1)), out, LoopStep(1, 3), LoopStep(0, 2)), 4.0
    )
    cursor, rows = ProgramCursor(program), []
    while not cursor.finished:
        rows.append(Row(cursor.index, cursor.completed_passes))
        cursor.advance()
    assert loops(program) == (3, 4)
    inner = [CycleTotal(n, 1, 1) for n in range(1, 7)]
    assert cycle_totals(program, rows, 3, finished=True) == inner
    assert cycle_totals(program, rows, 3, finished=False) == inner[:-1]
    assert cycle_totals(program, rows[:4], 3, finished=False) == inner[:1]  # cut short
    outer = [CycleTotal(n, 3, 4) for n in (1, 2)]
    assert cycle_totals(program, rows, 4, finished=True) == outer

"""What the window for curves calculates."""

import csv

import numpy as np
import pytest
from curve_data import PROGRAM, TAIL_AH, add_steps, saved

from ebx_studio.analysis.measure import measure
from ebx_studio.analysis.pieces import Axis, Show, cycles_of, pieces
from ebx_studio.analysis.run_curve import RunCurve
from ebx_studio.storage.database import open_for_writing
from ebx_studio.storage.history import History
from ebx_studio.storage.samples import read_samples
from ebx_studio.ui.curves.save import Points, save_points
from ebx_studio.ui.curves.selection import DrawnLine, spread_out
from ebx_studio.ui.view_history import ViewHistory

STEP_AH = 0.009 + TAIL_AH


@pytest.fixture
def database(tmp_path):
    return tmp_path / "runs.sqlite"


def curve_of(database, run_id, **options) -> RunCurve:
    history = History(database)
    results = history.steps(run_id)
    history.close()
    return RunCurve(PROGRAM, read_samples(database, run_id, **options), results)


def test_steps_are_found_with_their_cycle_and_what_they_moved(database):
    (run_id,) = saved(database)
    curve = curve_of(database, run_id)
    assert [(p.step, p.cycle, p.direction) for p in curve.parts[:4]] == [
        (0, (1,), 1), (1, (1,), 0), (2, (1,), -1), (0, (2,), 1),
    ]  # fmt: skip
    assert cycles_of(curve) == [(1,), (2,), (3,)]
    # As the table of results says, although the last reading had counted less.
    assert curve.moved_ah(curve.parts[0])[-1] == pytest.approx(STEP_AH)
    assert curve.moved_ah(curve.parts[2])[-1] == pytest.approx(STEP_AH)
    assert curve.charged_ah[-1] == pytest.approx(3 * STEP_AH)
    assert curve.discharged_ah[-1] == pytest.approx(3 * STEP_AH)


def test_reading_on_gives_the_same_as_reading_all(database):
    (run_id,) = saved(database, cycles=2, running=True)
    begun = read_samples(database, run_id)
    db = open_for_writing(database)
    add_steps(db, run_id, 6, [(0, 2), (1, 2)])
    db.commit()
    db.close()
    went_on, whole = read_samples(database, run_id, begun), read_samples(database, run_id)
    assert len(whole) == len(begun) + 20
    for name in ("seconds", "voltage_v", "step_index", "passes", "step_ah"):
        assert np.array_equal(getattr(went_on, name), getattr(whole, name))
    assert went_on.passes_found == whole.passes_found


def test_a_long_run_is_thinned_without_losing_ah(database):
    (run_id,) = saved(database)
    curve = curve_of(database, run_id, most=30)
    assert curve.samples.stride == 3 and len(curve.samples) == 30
    assert curve.charged_ah[-1] == pytest.approx(3 * STEP_AH)


def test_time_without_readings_is_known(database):
    (run_id,) = saved(database, cycles=1, running=True)
    db = open_for_writing(database)
    db.execute(
        "INSERT INTO samples (run_id, at, step_index, passes, phase, current_a, voltage_v,"
        " step_elapsed_s, step_capacity_ah, step_energy_wh)"
        " SELECT run_id, at + 100, step_index, passes, 'paused', 0, voltage_v, step_elapsed_s,"
        " step_capacity_ah, step_energy_wh FROM samples ORDER BY id DESC LIMIT 1"
    )
    db.commit()
    db.close()
    history = History(database)
    samples = read_samples(database, run_id)
    assert samples.breaks == history.curve(run_id).breaks == (29.0,)
    history.close()
    # The time without readings does not count for the average.
    curve = RunCurve(PROGRAM, samples)
    found = measure(curve, 20, 30)
    assert found.seconds == 109
    assert found.current.mean == pytest.approx(-3.6)


def test_measuring_between_two_readings(database):
    (run_id,) = saved(database)
    curve = curve_of(database, run_id)
    found = measure(curve, 9, 2)  # in any order
    assert found.seconds == 7
    assert found.voltage_step_v == pytest.approx(0.007)
    assert found.charged_ah == pytest.approx(0.007 + TAIL_AH)
    assert found.discharged_ah == 0
    assert found.voltage.mean == pytest.approx(3.4055)
    assert (found.current.lowest, found.current.highest) == (3.6, 3.6)


def test_cycles_are_laid_on_top_of_each_other(database):
    (run_id,) = saved(database)
    curve = curve_of(database, run_id)
    (second,) = pieces(curve, "k", only=[(2,)])
    assert (second.first, second.last, second.x[0], second.x[-1]) == (30, 59, 0, 29)
    over_ah = pieces(curve, "k", Axis.CAPACITY, Show.DISCHARGE)
    assert [piece.part.cycle for piece in over_ah] == [(1,), (2,), (3,)]
    assert all(piece.x[0] == pytest.approx(0) for piece in over_ah)
    assert all(piece.x[-1] == pytest.approx(STEP_AH) for piece in over_ah)
    assert over_ah[0].nearest(0.0041) == 24
    assert over_ah[0].nearest(1.0) is None


def test_of_many_cycles_some_are_chosen():
    many = [(n,) for n in range(1, 101)]
    assert spread_out(many[:5], 8) == tuple(many[:5])
    chosen = spread_out(many, 8)
    assert len(set(chosen)) == 8 and chosen[0] == (1,) and chosen[-1] == (100,)


def test_the_points_in_view_are_saved(database, tmp_path):
    (run_id,) = saved(database)
    curve = curve_of(database, run_id)
    history = History(database)
    run = history.run(run_id)
    history.close()
    lines = [DrawnLine(piece, "A", None) for piece in pieces(curve, "k")]
    target = tmp_path / "part.csv"
    assert save_points(Points(lines, {id(curve): run}, Axis.TIME, 29.5, 33.5), target) == 4
    with target.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    assert [row["elapsed_s"] for row in rows] == ["30.0", "31.0", "32.0", "33.0"]
    assert {(row["step"], row["cycle"], row["channel"]) for row in rows} == {("1", "2", "1")}
    assert rows[0]["current_a"] == "3.6"


def test_going_back_and_forward():
    views = ViewHistory("all")
    views.add("a")
    views.add("a")
    views.add("b")
    assert views.back() == "a" and views.back() == "all" and views.back() == "all"
    assert views.forward() == "a"
    views.add("c")
    assert not views.can_go_forward and views.back() == "a"


def test_what_is_read_after_the_end_is_no_step_of_its_own(database):
    (run_id,) = saved(database)
    db = open_for_writing(database)
    columns = [row[1] for row in db.execute("PRAGMA table_info(samples)") if row[1] != "id"]
    last = db.execute("SELECT * FROM samples ORDER BY id DESC LIMIT 1").fetchone()
    after = dict(last) | {"at": last["at"] + 0.5, "step_index": len(PROGRAM.steps), "passes": "{}"}
    db.execute(
        f"INSERT INTO samples ({','.join(columns)}) VALUES ({','.join('?' * len(columns))})",
        [after[name] for name in columns],
    )
    db.commit()
    db.close()
    curve = curve_of(database, run_id)
    assert [(p.step, p.cycle) for p in curve.parts[-2:]] == [(1, (3,)), (2, (3,))]
    assert curve.parts[-1].last == len(curve.samples) - 1

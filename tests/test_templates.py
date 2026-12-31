import dataclasses

import pytest
from loop_bench import LoopBench

from ebx_studio.core import program_edit
from ebx_studio.core.blocks import HppcStep, Level, OcvStep, Pulse, PulseStep, SocStep
from ebx_studio.core.c_rate import Amps, CRate
from ebx_studio.core.conditions import Comparison, Criterion, EndCondition, Quantity
from ebx_studio.core.expand import expand
from ebx_studio.core.preview import preview
from ebx_studio.core.profile import CurrentProfile
from ebx_studio.core.program import ChargeStep, DischargeStep, LoopStep, Program, RestStep
from ebx_studio.core.protection import ChannelLimits
from ebx_studio.core.run_types import EndReason, Phase
from ebx_studio.core.validation import IssueCode, validate
from ebx_studio.device.profiles import EBC_X0510A
from ebx_studio.storage import json_codec
from ebx_studio.storage.program_library import ProgramLibrary
from ebx_studio.storage.settings import Settings, SettingsStore
from ebx_studio.templates import capacity

LIMITS = ChannelLimits(1.9, 3.7, 10)
OCV = OcvStep(Amps(2), 3.65, Amps(0.08), CRate(0.05), 2.0, CRate(0.05), 3.6, Amps(0.02))


def hppc(levels=2, soc_seconds=360):
    pulses = (
        Pulse(False, Amps(3), 2.0, 10, 40),
        Pulse(True, Amps(2), 3.65, 8, 30),
    )
    level = Level(pulses, SocStep(CRate(1), 2.0, soc_seconds, 50))
    return HppcStep((level,) * levels)


def from_full(step):
    return Program((ChargeStep(CRate(1), 3.65, Amps(0.1)), RestStep(60), step), 4.0)


@pytest.mark.parametrize(
    "program",
    [
        Program((OCV,), 4.0),
        Program((dataclasses.replace(OCV, include_charge=False),), 4.0),
        from_full(hppc()),
        capacity.cycling(CRate(0.5), Amps(0.1), CRate(1), 3.65, 2.0, 600, 500, 4.0),
        capacity.rate_test(CRate(0.5), Amps(0.1), (CRate(0.2), CRate(2)), 3.65, 2.0, 600, 4.0),
    ],
)
def test_templates_are_valid(program):
    assert not validate(program, LIMITS, EBC_X0510A.hardware_limits)
    assert preview(program, 4.0).duration_s > 0


def test_hppc_runs_each_pulse_as_set():
    settings = hppc()
    first = settings.levels[0]
    changed = Level(
        (dataclasses.replace(first.pulses[0], current=Amps(1), rest_after_s=20), first.pulses[1]),
        SocStep(Amps(2), 2.2, 30, 25),
    )
    settings = dataclasses.replace(settings, levels=(first, changed))
    bench = LoopBench()
    bench.start(expand(from_full(settings)), limits=LIMITS)
    assert bench.run_until_end().phase is Phase.FINISHED and not bench.faults
    assert [r.step_index for r in bench.results] == list(range(14))
    lowest = {
        index: min(s.reading.current_a for s in bench.samples() if s.run.step_index == index)
        for index in (2, 6, 8, 12)
    }
    assert lowest == pytest.approx({2: -3, 6: -4, 8: -1, 12: -2})
    assert bench.results[12].progress.elapsed_s == pytest.approx(30, abs=1)
    assert bench.results[2].progress.elapsed_s == pytest.approx(10, abs=1)
    assert bench.results[9].progress.elapsed_s == pytest.approx(20, abs=1)


def test_hppc_ends_when_the_cell_is_empty():
    bench = LoopBench()
    bench.start(expand(from_full(hppc(levels=5, soc_seconds=2400))), limits=LIMITS)
    assert bench.run_until_end().phase is Phase.FINISHED and not bench.faults
    assert bench.results[-1].reason is EndReason.CUTOFF
    assert len(bench.results) < 2 + 5 * 6


REST = RestStep(1)


def jump(goto):
    condition = EndCondition((Criterion(Quantity.ELAPSED_S, Comparison.AT_LEAST, 1),), goto)
    return DischargeStep(Amps(1), 2.5, (condition,), goto_at_cutoff=goto)


def test_edits_keep_references():
    steps = (jump(3), RestStep(11), RestStep(12), RestStep(13), LoopStep(1, 2))
    inserted = program_edit.insert(steps, 1, REST)
    assert inserted[0] == jump(4) and inserted[5] == LoopStep(2, 2)
    assert program_edit.remove(inserted, 1) == steps
    moved = program_edit.move(steps, 3, 1)
    assert moved[0] == jump(1) and moved[4] == LoopStep(2, 2)
    assert program_edit.move(moved, 1, 3) == steps


def test_a_jump_to_the_end_stays_at_the_end():
    steps = (jump(2), REST)
    assert program_edit.insert(steps, 2, REST)[0] == jump(3)
    assert program_edit.remove(steps, 1)[0] == jump(1)


def test_preview_follows_time_and_capacity():
    steps = (ChargeStep(Amps(4), 3.6, Amps(0.1)), jump(None), REST, LoopStep(1, 3))
    result = preview(Program(steps), 4.0)
    assert result.complete
    assert [s.step_index for s in result.segments] == [0, 1, 2, 1, 2, 1, 2]
    assert result.segments[0].duration_s == pytest.approx(1800)  # from half full
    assert result.segments[1].duration_s == pytest.approx(1)
    assert not preview(Program((REST, LoopStep(0, 10**6))), 4.0).complete


def test_library_and_settings_survive_reopening(tmp_path):
    library = ProgramLibrary(tmp_path / "programs.json")
    program = from_full(hppc())
    library.save("HPPC", program)
    library.save("b", program)
    library.delete("b")
    reopened = ProgramLibrary(tmp_path / "programs.json")
    assert reopened.names == ["HPPC"] and reopened.get("HPPC") == program
    store = SettingsStore(tmp_path / "settings.json")
    store.save(Settings(language="en", dark=True))
    reopened = SettingsStore(tmp_path / "settings.json").current
    assert (reopened.language, reopened.dark) == ("en", True)


def test_a_step_reports_its_voltage_under_load():
    bench = LoopBench()
    bench.start(Program((jump(None), REST), 4.0), limits=LIMITS)
    bench.run_until_end()
    loaded = [s.reading.voltage_v for s in bench.samples() if s.reading.current_abs_a > 0]
    rested = bench.samples()[-1].reading.voltage_v
    assert bench.results[0].progress.voltage_v == pytest.approx(loaded[-1], abs=0.01)
    assert bench.results[0].progress.voltage_v < rested - 0.01
    assert bench.results[1].progress.voltage_v == pytest.approx(rested, abs=0.01)


def test_a_block_is_one_step_and_jumps_find_it():
    steps = (jump(1), hppc(), jump(3), OCV, LoopStep(1, 2))
    program = expand(Program(steps, 4.0))
    assert program.listed == steps and expand(program) is program
    assert len(program.steps) == 1 + 12 + 1 + 6 + 1
    assert program.steps[0].goto_at_cutoff == 1 and program.steps[13].goto_at_cutoff == 14
    assert program.steps[5].goto_at_cutoff == 13  # an empty cell leaves the HPPC step
    assert program.steps[-1] == LoopStep(1, 2)
    at = program.position(5)
    assert (at.step, at.part, at.parts) == (1, 5, 12)
    assert program.position(21).step == 5  # the end
    assert [program.first_index(n) for n in range(6)] == [0, 1, 13, 14, 20, 21]


def test_a_block_problem_names_the_step_once():
    bad = dataclasses.replace(OCV, charge_current=Amps(50), discharge_current=Amps(50))
    issues = validate(Program((REST, bad), 4.0), LIMITS, EBC_X0510A.hardware_limits)
    assert [(i.code, i.step_index) for i in issues] == [(IssueCode.CURRENT_OUT_OF_RANGE, 1)]


def test_blocks_survive_saving():
    pulse = PulseStep("a", CurrentProfile((0, 1), (1.5, 2)), False, True, 10, 3.65, 2.0)
    for program in (Program((OCV, hppc(), pulse), 4.0), expand(Program((OCV, pulse), 4.0))):
        assert json_codec.loads(json_codec.dumps(program)) == program


def test_the_sampling_time_of_a_block_reaches_its_steps():
    steps = program_edit.sample_all((OCV, hppc()), 5)
    assert all(step.sample_every_s == 5 for step in expand(Program(steps, 4.0)).steps)

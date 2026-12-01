"""The forecast of the controller tuning tool (plan, phase 1).

Two rules carry the tool: a forecast never touches the real process, and
with unchanged gains it *is* the real process, to the bit.
"""

import copy
from pathlib import Path

import numpy as np
import pytest

from biofermentation.control.phases import PhaseAutomaton, PhaseStatus
from biofermentation.core.forecast import (
    AT_STOP_LIMIT,
    Scenario,
    Watch,
    forecast,
    fork,
    metrics,
    run_blocks,
)
from biofermentation.core.runner import build_state, run_steps
from biofermentation.db import load_phases
from biofermentation.organisms import discover_organisms, get_organism

TEMPLATE_DB = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "biofermentation"
    / "resources"
    / "SimulationAppDB_template.db"
)

#: The pO2 loop through the stirrer, as phase 2's catalogue will describe it.
STIRRER = Watch(
    setpoint="pO2w",
    measurement="pO2",
    output=lambda v, p: v["NSt"] / p["NStmax"],
    series=("NSt",),
    low=0.3,
    high=1.0,
)

#: The pO2 gains of "Escherichia model" (tools/tune_po2.py); project 716
#: still carries the old ones.
TUNED_AGITATION = {"KP_agi": 1.0, "KI_agi": 60.0, "KD_agi": 0.002}


@pytest.fixture(scope="module", autouse=True)
def registry():
    discover_organisms()


def _ecoli(hours: float, **extra):
    p = dict(load_phases(TEMPLATE_DB, 716).p) | {"f_Inoc": 1.0, "f_InocStart": 1.0} | extra
    model = get_organism("escherichia_coli")
    state = build_state(p, model, dt=2 / 3600)
    run_steps(state, model, round(hours * 1800))
    return state, model


def _pichia_with_phases(hours: float):
    """Project 519 from the start, its five phases ahead of it.

    519 is stored with its fed batch running; set back to upcoming, the batch
    ends at 3.17 h and the fed batch starts in the block after.
    """
    setup = load_phases(TEMPLATE_DB, 519)
    for phase in setup.phases:
        phase.statusID = PhaseStatus.UPCOMING
    model = get_organism("pichia_pastoris")
    state = build_state(dict(setup.p) | {"f_Inoc": 1.0, "f_InocStart": 1.0}, model, dt=2 / 3600)
    automaton = PhaseAutomaton.from_setup(setup)
    run_blocks(state, model, automaton, round(hours * 1800))
    return state, model, automaton


def _same(first, second) -> list[str]:
    """Names in which two containers differ, NaN equal to NaN."""
    differing = []
    for name in set(first) | set(second):
        a, b = first.get(name), second.get(name)
        if isinstance(a, np.ndarray) or isinstance(b, np.ndarray):
            if not (
                isinstance(a, np.ndarray)
                and isinstance(b, np.ndarray)
                and np.array_equal(a, b, equal_nan=True)
            ):
                differing.append(name)
        elif a != b and not (isinstance(a, float) and np.isnan(a) and np.isnan(b)):
            differing.append(name)
    return differing


def _phase_record(automaton):
    return [(int(p.statusID), p.start.time, p.end.time) for p in automaton.phases]


# ----------------------------------------------------------------- rule one --


def test_a_fork_leaves_the_original_untouched():
    """Other gains, a setpoint step and two phase changes: none reach the original."""
    state, model, automaton = _pichia_with_phases(3.0)
    before_state, before_automaton = copy.deepcopy((state, automaton))

    result = forecast(
        state,
        model,
        automaton,
        0.5,
        STIRRER,
        gains={"KP_agi": 3.0, "KI_agi": 10.0, "KD_agi": 0.0, "f_awpO2": 1.0},
        scenario=Scenario("setpoint step", 30.0),
    )

    assert result.state is not state
    assert state.idx == before_state.idx
    assert state.dt == before_state.dt
    assert _same(state.v, before_state.v) == []
    assert _same(state.a, before_state.a) == []
    assert _same(state.p, before_state.p) == []
    assert _phase_record(automaton) == _phase_record(before_automaton)
    assert automaton.current == before_automaton.current
    assert automaton.log == before_automaton.log
    # ... while the copy did run, with what it was given
    assert result.state.idx == state.idx + len(result.t) - 1 > state.idx
    assert result.state.p.KP_agi == 3.0 and result.state.p.f_awpO2 == 1.0
    assert result.state.p.pO2w == state.p.pO2w + 30.0
    assert result.state.a.get("switch_exp") is True, "the fed batch started in the copy"
    assert not state.a.get("switch_exp"), "and not in the original"


def test_fork_shares_nothing():
    state, _, automaton = _pichia_with_phases(0.1)
    twin, twin_automaton = fork(state, automaton)
    assert not [n for n in state.v if state.v[n] is twin.v[n]]
    assert not [
        n for n in state.a if isinstance(state.a[n], np.ndarray) and state.a[n] is twin.a[n]
    ]
    assert state.p is not twin.p
    assert twin_automaton.phases is not automaton.phases
    assert all(a is not b for a, b in zip(automaton.phases, twin_automaton.phases, strict=True))


# ----------------------------------------------------------------- rule two --


@pytest.mark.parametrize("speedfactor", [1, 3])
def test_a_forecast_with_the_same_gains_is_the_real_run(speedfactor):
    """The touchstone. Phases included: the fed batch starts inside the forecast."""
    state, model, automaton = _pichia_with_phases(3.0)
    hours = 0.5

    result = forecast(state, model, automaton, hours, STIRRER, speedfactor=speedfactor)
    start = state.idx
    run_blocks(state, model, automaton, (len(result.t) - 1) // speedfactor, speedfactor=speedfactor)

    assert state.idx == result.state.idx
    window = slice(start, state.idx + 1)
    differing = [
        name
        for name in state.v
        if not np.array_equal(state.v[name][window], result.state.v[name][window], equal_nan=True)
    ]
    assert differing == []
    assert np.array_equal(result.measurement, state.v.pO2[window])


def test_phases_start_in_the_forecast_as_they_would_in_the_run():
    state, model, automaton = _pichia_with_phases(3.0)
    statuses = [int(p.statusID) for p in automaton.phases]
    twin, twin_automaton = fork(state, automaton)

    run_blocks(twin, model, twin_automaton, 900)
    run_blocks(state, model, automaton, 900)

    assert [int(p.statusID) for p in twin_automaton.phases] != statuses, "a phase changed"
    assert _phase_record(twin_automaton) == _phase_record(automaton)
    assert twin.a.get("switch_exp") == state.a.get("switch_exp") is True


def test_the_gains_reach_the_forecast():
    """The same copy with other gains computes something else."""
    state, model = _ecoli(1.0)
    shipped = forecast(state, model, None, 0.5, STIRRER)
    tuned = forecast(state, model, None, 0.5, STIRRER, gains=TUNED_AGITATION)
    assert not np.array_equal(shipped.output, tuned.output)
    assert tuned.metrics.iae < shipped.metrics.iae, (tuned.metrics, shipped.metrics)


# --------------------------------------------------------------- scenarios --


def test_a_setpoint_step_is_applied_at_the_start_of_the_forecast():
    state, model = _ecoli(1.0, **TUNED_AGITATION)
    before = state.p.pO2w
    result = forecast(
        state, model, None, 0.5, STIRRER, scenario=Scenario("setpoint step", 10.0), band=0.5
    )
    assert state.p.pO2w == before
    assert np.all(result.setpoint == before + 10.0)
    assert result.t[0] == 0.0
    # The measurement starts where the process is and goes to the new setpoint.
    assert result.measurement[0] == pytest.approx(state.v.pO2[state.idx])
    assert abs(result.measurement[-1] - (before + 10.0)) < 0.5
    assert 0.0 < result.metrics.settling_time < 0.5


def test_an_unknown_scenario_is_refused():
    with pytest.raises(ValueError):
        Scenario("ramp", 1.0)


def test_a_setpoint_changed_on_the_way_is_recorded():
    """The setpoint series follows p, as a phase can change it mid-forecast."""
    state, model = _ecoli(0.5, **TUNED_AGITATION)
    before = state.p.pO2w

    class Shifting(type(model)):
        calls = 0

        def calculate_step(self, s):
            super().calculate_step(s)
            Shifting.calls += 1
            if Shifting.calls == 100:
                s.p.pO2w = 40.0

    result = forecast(state, Shifting(), None, 200 / 1800, STIRRER)
    assert result.setpoint[99] == before
    assert np.all(result.setpoint[100:] == 40.0)


# ----------------------------------------------------------------- metrics --


def test_the_metrics_on_known_signals():
    t = np.linspace(0.0, 1.0, 11)  # 0.1 h apart
    setpoint = np.full(11, 10.0)
    # error 2 for the first half, then an overshoot of 0.5, then on target
    measurement = np.array([8, 8, 8, 8, 8, 10.5, 10, 10, 10, 10, 10], float)
    output = np.array([0.0, 1, 1, 1, 1, 0.5, 0, 0, 0, 0, 0])

    m = metrics(t, measurement, setpoint, output, low=0.0, high=1.0, band=0.1, direction=1.0)

    # trapezoids: four of 2·0.1, one from 2 to 0.5, one from 0.5 to 0
    assert m.iae == pytest.approx(4 * 0.2 + (2 + 0.5) / 2 * 0.1 + 0.5 / 2 * 0.1)
    assert m.max_error == 2.0
    assert m.overshoot == 0.5
    assert m.settling_time == pytest.approx(0.6)  # last outside the band at 0.5
    assert m.travel == pytest.approx(1 + 0.5 + 0.5)
    # from the first step on: 1, 1, 1, 1 at the top and 0 five times at the bottom
    assert m.at_stop == pytest.approx(9 / 10 * 100)


def test_the_metrics_without_a_step_and_never_settled():
    t = np.linspace(0.0, 1.0, 5)
    m = metrics(t, np.array([1.0, 3, 1, 3, 1]), np.full(5, 2.0), np.full(5, 0.5), band=0.1)
    assert m.overshoot == 0.0
    assert m.settling_time is None
    assert m.at_stop == 0.0
    assert m.iae == pytest.approx(1.0)


def test_a_supply_limited_loop_is_reported():
    """Pichia 519 at the shipped 20 %: the stirrer cannot go slower (plan, K3)."""
    setup = load_phases(TEMPLATE_DB, 519)
    model = get_organism("pichia_pastoris")
    state = build_state(
        dict(setup.p) | {"f_Inoc": 1.0, "f_InocStart": 1.0, "Mode_pO2": 1.0}, model, dt=2 / 3600
    )
    run_steps(state, model, 900)
    result = forecast(state, model, None, 0.5, STIRRER)
    assert result.metrics.at_stop > AT_STOP_LIMIT
    assert result.metrics.at_a_stop


def test_a_loop_that_controls_is_not_reported():
    state, model = _ecoli(1.0, **TUNED_AGITATION)
    result = forecast(state, model, None, 0.5, STIRRER)
    assert not result.metrics.at_a_stop

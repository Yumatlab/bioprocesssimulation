"""Step test, process model and SIMC proposal (plan, phase 3)."""

import copy
from pathlib import Path

import numpy as np
import pytest

from biofermentation.control import identification
from biofermentation.control.identification import (
    FILTER_T,
    Plant,
    Refusal,
    Suggestion,
    first_order,
    fit,
    integrating,
    simc,
    step_test,
    suggest,
)
from biofermentation.control.tuning import loops_for
from biofermentation.core.forecast import Scenario, forecast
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

#: The pO2 gains of "Escherichia model" (tools/tune_po2.py).
TUNED = {"KP_agi": 1.0, "KI_agi": 60.0, "KD_agi": 0.002}


@pytest.fixture(scope="module", autouse=True)
def registry():
    discover_organisms()


def _ecoli(dt_s: float = 2, hours: float = 1.5, **extra):
    p = dict(load_phases(TEMPLATE_DB, 716).p) | {
        "f_Inoc": 1.0,
        "f_InocStart": 1.0,
        "deltatsec": float(dt_s),
    }
    p |= TUNED | extra
    model = get_organism("escherichia_coli")
    state = build_state(p, model, dt=dt_s / 3600)
    run_steps(state, model, round(hours * 3600 / dt_s))
    return state, model


def _loop(name: str, reservoirs: int = 1):
    loops = loops_for(reservoirs)
    return next(loop for loop in loops if loop.name == name), loops


# ----------------------------------------------------------------- fitting --


def test_a_known_first_order_plant_is_identified():
    t = np.linspace(0, 0.05, 91)  # 2 s steps for 3 minutes, in hours
    response = 0.05 * first_order(t, 0.8, 15 / 3600, 9 / 3600)
    plant = fit(t, response, 0.05)
    assert plant.form == "first order"
    assert plant.gain == pytest.approx(0.8, rel=0.02)
    assert pytest.approx(15 / 3600, rel=0.05) == plant.T
    assert pytest.approx(9 / 3600, rel=0.05) == plant.L
    assert plant.r2 > 0.999


def test_a_known_integrator_is_identified():
    t = np.linspace(0, 0.5, 901)
    response = -0.1 * integrating(t, 0.83, 30 / 3600, 2 / 3600)
    plant = fit(t, response, -0.1)
    assert plant.form == "integrating"
    assert plant.gain == pytest.approx(0.83, rel=0.02)


def test_a_slow_first_order_plant_is_taken_as_the_integrator_it_looks_like():
    """T far beyond the window: no fit can tell it from an integrator."""
    t = np.linspace(0, 0.5, 901)
    response = 0.05 * first_order(t, 5.0, 20.0, 0.0)  # T = 20 h, window 0.5 h
    assert fit(t, response, 0.05).form == "integrating"


# ------------------------------------------------------------------- SIMC --


def _plant(form, gain, T, theta):
    """A plant whose rule dead time comes out at theta with dt = 0."""
    lag = T if form == "integrating" else 0.0
    return Plant(form, gain, T, theta - FILTER_T - lag, 1.0)


def test_simc_gives_the_textbook_numbers():
    """Skogestad (2003), PI with tau_c = theta.

    First order: Kc = T / (K (tau_c + theta)), tau_I = min(T, 4 (tau_c + theta)).
    Integrating: Kc = 1 / (k' (tau_c + theta)), tau_I = 4 (tau_c + theta).
    """
    s = simc(_plant("first order", 1.0, 1.0, 1.0), dt=0.0)
    assert pytest.approx((0.5, 0.5, 0.0)) == (s.KP, s.KI, s.KD)
    s = simc(_plant("first order", 1.0, 8.0, 1.0), dt=0.0)
    assert pytest.approx((4.0, 0.5)) == (s.KP, s.KI)  # tau_I = min(8, 8)
    s = simc(_plant("first order", 2.0, 20.0, 1.0), dt=0.0)
    assert pytest.approx((5.0, 5.0 / 8.0)) == (s.KP, s.KI)  # tau_I = 4 (tau_c + theta)
    s = simc(_plant("integrating", 1.0, 0.0, 1.0), dt=0.0)
    assert pytest.approx((0.5, 0.5 / 8.0)) == (s.KP, s.KI)


def test_the_rule_counts_half_a_step_and_the_error_filter():
    plant = Plant("first order", 1.0, 1.0, 0.01, 1.0)
    assert simc(plant, dt=0.002).theta == pytest.approx(0.01 + 0.001 + FILTER_T)


def test_a_slower_closed_loop_gives_gentler_gains():
    plant = Plant("first order", 1.0, 0.01, 0.002, 1.0)
    tight, smooth = simc(plant, dt=0.0), simc(plant, dt=0.0, tau_c=0.01)
    assert smooth.KP < tight.KP and smooth.KI < tight.KI


def test_an_error_taken_the_other_way_round_turns_the_gain():
    plant = Plant("integrating", -0.83, 0.0, 0.0005, 1.0)
    assert simc(plant, dt=0.0, error_sign=-1).KP > 0
    assert simc(plant, dt=0.0).KP < 0


# --------------------------------------------------------- the step test --


def test_the_step_test_leaves_the_process_untouched():
    state, model = _ecoli()
    loop, loops = _loop("pO2 — agitation")
    before = copy.deepcopy(state)
    step_test(state, model, loop, loops=loops)
    assert state.idx == before.idx
    assert dict(state.p) == dict(before.p)
    for name in state.v:
        assert np.array_equal(state.v[name], before.v[name], equal_nan=True), name
    for name, value in state.a.items():
        if isinstance(value, np.ndarray):
            assert np.array_equal(value, before.a[name], equal_nan=True), name
        else:
            assert value == before.a[name] or (value != value and before.a[name] != before.a[name])


def test_the_stirrer_is_identified_on_the_running_process():
    state, model = _ecoli()
    loop, loops = _loop("pO2 — agitation")
    response = step_test(state, model, loop, loops=loops)
    plant = fit(response.t, response.dy, response.du)
    assert plant.form == "first order" and plant.r2 > 0.99
    # phase 0 after F-37: K 1.30, T 18 s, L 9 s
    assert plant.gain == pytest.approx(1.3, rel=0.1)
    assert 10 < plant.T * 3600 < 30 and 5 < plant.L * 3600 < 15


# ---------------------------------------------------------------- suggest --


def test_the_suggestion_is_in_the_units_of_the_code():
    """It controls the loop it was made for.

    Normalised wrongly — the error in % instead of /99 — the gains would be
    off by two orders of magnitude and the loop would not settle. Measured
    against a setpoint step of 5 % on the running process.
    """
    state, model = _ecoli()
    loop, loops = _loop("pO2 — agitation")
    s = suggest(state, model, loop, loops=loops)
    assert isinstance(s, Suggestion)
    # same order of magnitude as the gains found by search (1 / 60)
    assert 0.1 < s.KP < 10 and 10 < s.KI < 600 and s.KD == 0.0
    result = forecast(
        state,
        model,
        None,
        0.25,
        loop.watch(dict(state.p)),
        gains={"KP_agi": s.KP, "KI_agi": s.KI, "KD_agi": s.KD},
        scenario=Scenario("setpoint step", 5.0),
        band=1.0,
    )
    assert result.metrics.settling_time is not None and result.metrics.settling_time < 0.1
    assert result.metrics.overshoot < 3.0


def test_a_larger_dt_gives_gentler_gains():
    """More dead time, more caution (plan, phase 0: L grows with the step width)."""
    loop, loops = _loop("pO2 — agitation")
    fine = suggest(*_ecoli(2), loop, loops=loops)
    coarse = suggest(*_ecoli(10), loop, loops=loops)
    assert coarse.theta > fine.theta
    assert coarse.KP < fine.KP and coarse.KI < fine.KI


def test_the_liquid_weight_gets_positive_gains():
    """Its error is measurement - setpoint; harvest lowers the weight."""
    state, model = _ecoli(Mode_harvest=1.0)
    loop, loops = _loop("Liquid weight")
    s = suggest(state, model, loop, loops=loops)
    assert isinstance(s, Suggestion), s
    assert s.plant.form == "integrating" and s.plant.gain < 0
    assert s.KP > 0 and s.KI > 0


def test_a_supply_limited_loop_gets_no_suggestion():
    """Pichia 519 at 20 %: the slowest stirrer brings more oxygen than needed."""
    p = dict(load_phases(TEMPLATE_DB, 519).p) | {"f_Inoc": 1.0, "f_InocStart": 1.0, "Mode_pO2": 1.0}
    model = get_organism("pichia_pastoris")
    state = build_state(p, model, dt=2 / 3600)
    run_steps(state, model, 1800)
    loop, loops = _loop("pO2 — agitation", 2)
    s = suggest(state, model, loop, loops=loops)
    assert isinstance(s, Refusal) and "out of reach" in s.reason


def test_ph_gets_no_suggestion():
    state, model = _ecoli(hours=0.1)
    loop, loops = _loop("pH")
    s = suggest(state, model, loop, loops=loops)
    assert isinstance(s, Refusal) and "dead band" in s.reason


def test_a_loop_that_does_not_act_gets_no_suggestion():
    state, model = _ecoli(hours=0.1)
    loop, loops = _loop("pO2 — aeration")  # 716 runs agitation
    s = suggest(state, model, loop, loops=loops)
    assert isinstance(s, Refusal) and "does not act" in s.reason


def test_a_poor_fit_gets_no_suggestion(monkeypatch):
    """A rule on a fit that explains half the response would pretend to accuracy."""
    state, model = _ecoli(hours=0.5)
    loop, loops = _loop("pO2 — agitation")
    monkeypatch.setattr(
        identification, "fit", lambda t, dy, du: Plant("first order", 1.0, 0.005, 0.002, 0.5)
    )
    s = suggest(state, model, loop, loops=loops)
    assert isinstance(s, Refusal) and "neither form" in s.reason

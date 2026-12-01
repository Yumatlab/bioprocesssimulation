"""The catalogue of tunable loops and the log sliders (plan, phase 2).

The catalogue says how each controller normalises its error and its output.
A tuning rule computed in other units is off by orders of magnitude, so the
tests hold the catalogue against the model source, not against itself.
"""

import csv
import math
import sqlite3
from pathlib import Path

import numpy as np
import pytest

from biofermentation.control.tuning import (
    CATALOGUE,
    DECADES,
    STEP,
    Gain,
    LogScale,
    acting_loops,
    feed_loop,
    loops_for,
    slider_for,
    value_at,
)
from biofermentation.core.forecast import forecast
from biofermentation.core.runner import build_state, run_steps
from biofermentation.core.state import Namespace
from biofermentation.db import load_phases
from biofermentation.organisms import discover_organisms, get_organism
from biofermentation.organisms.shared import CONTROL_LOOPS

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_DB = ROOT / "src" / "biofermentation" / "resources" / "SimulationAppDB_template.db"
SOURCES = {
    organism: (ROOT / "src" / "biofermentation" / "organisms" / organism / "model.py").read_text(
        encoding="utf-8"
    )
    for organism in ("escherichia_coli", "pichia_pastoris")
}


@pytest.fixture(scope="module", autouse=True)
def registry():
    discover_organisms()


def _all_gains(loop):
    return loop.gains + loop.extra_gains


def _parameter_names() -> set[str]:
    path = ROOT / "src" / "biofermentation" / "resources" / "defaults" / "parameterTab.csv"
    with path.open(encoding="utf-8") as handle:
        return {row["name"] for row in csv.DictReader(handle)}


def _model_values(model_id: int) -> dict[str, float]:
    with sqlite3.connect(TEMPLATE_DB) as conn:
        rows = conn.execute(
            "SELECT p.name, mp.value FROM model_parameterTab mp "
            "JOIN parameterTab p USING (parameterID) WHERE mp.modelID = ?",
            (model_id,),
        ).fetchall()
    return {name: float(value) for name, value in rows}


# ------------------------------------------------------------- the source --


def test_the_catalogue_is_the_loops_of_the_controllers_tab():
    shown = {loop.name: loop for loop in CONTROL_LOOPS}
    assert {loop.name for loop in CATALOGUE} == set(shown)
    for loop in CATALOGUE:
        other = shown[loop.name]
        assert (loop.mode_parameter, loop.mode_value) == (other.mode_parameter, other.mode_value)
        assert (loop.setpoint, loop.measurement, loop.error) == (
            other.setpoint,
            other.measurement,
            other.error,
        )
        assert tuple(g.name for g in loop.gains) == other.gains


@pytest.mark.parametrize("organism", sorted(SOURCES))
def test_every_gain_in_the_catalogue_exists_in_both_models(organism):
    """Read by the model, and a parameter the database knows."""
    source = SOURCES[organism]
    known = _parameter_names()
    for loop in CATALOGUE:
        for gain in _all_gains(loop):
            read = f"p.{gain.name}" in source or f'p[f"{gain.name}"]' in source
            assert read, f"{organism} does not read {gain.name}"
            names = [gain.name.replace("{n}", str(n)) for n in (1, 2)]
            assert any(name in known for name in names), gain.name


@pytest.mark.parametrize("organism", sorted(SOURCES))
def test_the_anti_windup_switch_of_each_loop_is_read(organism):
    for loop in CATALOGUE:
        if loop.anti_windup:
            assert f'anti_windup(p, a, "{loop.anti_windup}")' in SOURCES[organism], loop.name


@pytest.mark.parametrize("organism", sorted(SOURCES))
def test_each_loop_knows_how_its_error_and_output_are_normalised(organism):
    """The denominator of the error and the line writing the output, as written.

    Then the scale's value against the source expression evaluated on the
    project's parameters.
    """
    source = SOURCES[organism]
    p = dict(load_phases(TEMPLATE_DB, 716 if organism == "escherichia_coli" else 519).p)
    for loop in loops_for(2 if organism == "pichia_pastoris" else 1):
        assert f"/ {loop.error_source}" in source, (loop.name, loop.error_source)
        assert loop.output_source in source, (loop.name, loop.output_source)
        if loop.reservoir is None:
            expected = eval(loop.error_source, {"p": Namespace(p)})
        else:
            n = loop.reservoir
            expected = eval(
                loop.error_source,
                {"cSLwmax": p[f"cS{n}R{n}"] * 0.2, "cSLwmin": 0.01},
            )
        assert loop.error_scale(p) == pytest.approx(expected), loop.name


def test_the_stirrer_output_is_the_sum_of_its_shares():
    """In numbers too: NSt/NStmax is P + I + D, clamped to the stops."""
    loop = next(loop for loop in CATALOGUE if loop.name == "pO2 — agitation")
    p = dict(load_phases(TEMPLATE_DB, 716).p) | {"f_Inoc": 1.0, "f_InocStart": 1.0}
    model = get_organism("escherichia_coli")
    state = build_state(p, model, dt=2 / 3600)
    low, high = loop.stops(p)
    for _ in range(600):
        run_steps(state, model, 1)
        a = state.a
        shares = a.cP_agi + a.cI_agi + a.cD_agi
        assert loop.output(state) == pytest.approx(min(max(shares, low), high), abs=1e-12)


def test_a_loop_with_a_reservoir_has_to_be_resolved():
    template = next(loop for loop in CATALOGUE if "{n}" in loop.name)
    with pytest.raises(TypeError):
        template.error_scale({})
    resolved = feed_loop(2)
    assert resolved.name == "Feed R2"
    assert [g.name for g in resolved.gains] == ["KP_feedR2", "KI_feedR2", "KD_feedR2"]
    assert resolved.setpoint == "cS2Lw" and resolved.measurement == "cS2L"


# ------------------------------------------------------------------ signs --


def test_the_catalogue_signs_are_the_signs_of_the_shipped_gains():
    shipped = _model_values(1) | {k: v for k, v in _model_values(2).items() if k.endswith("R2")}
    for loop in loops_for(2):
        for gain in _all_gains(loop):
            value = shipped.get(gain.name)
            if value:
                assert math.copysign(1, value) == gain.sign, gain.name


def test_the_typical_magnitudes_are_the_shipped_model_values():
    """The centre of a slider for a gain standing at zero (E. coli model)."""
    shipped = _model_values(1)
    for loop in loops_for(1):
        for gain in _all_gains(loop):
            assert gain.typical == pytest.approx(abs(shipped[gain.name])), gain.name


def test_the_sign_of_a_gain_is_kept():
    """KP_feedpO2 is negative on purpose; the slider moves its magnitude."""
    gain = next(g for loop in CATALOGUE for g in loop.gains if g.name == "KP_feedpO2")
    scale = slider_for(-2.0, gain)
    assert scale.centre == 2.0
    for position in (0, scale.positions // 2, scale.positions):
        assert value_at(scale, position, gain) < 0
    assert value_at(scale, scale.positions // 2, gain) == pytest.approx(-2.0)


# ---------------------------------------------------------------- sliders --


def test_the_log_slider_spans_three_decades_each_way():
    scale = LogScale(5.0)
    assert scale.positions == round(2 * DECADES / STEP) == 120
    assert scale.magnitude(0) == pytest.approx(5e-3)
    assert scale.magnitude(scale.positions) == pytest.approx(5e3)
    assert scale.magnitude(scale.positions // 2) == pytest.approx(5.0)


def test_the_log_slider_round_trips_within_half_a_step():
    scale = LogScale(0.002)
    for magnitude in np.logspace(math.log10(2e-6), math.log10(2.0), 301):
        back = scale.magnitude(scale.position(magnitude))
        assert abs(math.log10(back) - math.log10(magnitude)) <= STEP / 2 + 1e-12


def test_beyond_its_ends_the_slider_stops():
    scale = LogScale(1.0)
    assert scale.position(1e-9) == 0
    assert scale.position(1e9) == scale.positions


def test_zero_is_off_not_a_slider_position():
    with pytest.raises(ValueError):
        LogScale(0.0)
    scale = LogScale(1.0)
    with pytest.raises(ValueError):
        scale.position(0.0)
    gain = Gain("KD_agi", "D", typical=0.002)
    assert value_at(scale, 60, gain, on=False) == 0.0
    # A gain at zero gets its slider around the typical value, ready to switch on.
    assert slider_for(0.0, gain).centre == 0.002


# ------------------------------------------------------------------ modes --


def _names(p, a=None, reservoirs=1):
    return {loop.name for loop in acting_loops(p, a or {}, reservoirs)}


def test_only_the_loop_of_the_current_mode_is_active():
    p = dict(load_phases(TEMPLATE_DB, 716).p)  # pH, temperature, pO2 by agitation
    assert _names(p) == {"pH", "Temperature", "pO2 — agitation"}
    assert _names(p | {"Mode_pO2": 2.0}) == {"pH", "Temperature", "pO2 — aeration"}
    assert "pO2 — gas mixing" in _names(p | {"Mode_pO2": 3.0})
    assert "Liquid weight" in _names(p | {"Mode_harvest": 1.0})


def test_the_closed_loop_feed_acts_only_where_the_model_runs_it():
    """The order of the branches in _feeding: phases, pO2 feed, then the loop."""
    p = dict(load_phases(TEMPLATE_DB, 716).p) | {"f_feed": 1.0, "Mode_feed": 1.0, "R_feed": 1.0}
    assert "Feed R1" in _names(p)

    loop = feed_loop(1)
    assert loop.acting(p | {"f_feed": 0.0}, {}) == (False, "the feed is switched off (f_feed)")
    acting, why = loop.acting(p, {"switch_exp": True})
    assert not acting and "exponential" in why
    acting, why = loop.acting(p | {"Mode_pO2": 4.0}, {})
    assert not acting and "Mode_pO2 = 4" in why
    assert "pO2 — feed" in _names(p | {"Mode_pO2": 4.0})
    assert "pO2 — feed" not in _names(p | {"Mode_pO2": 4.0}, {"switch_pulse": True})


def test_the_feed_acts_on_the_reservoir_it_is_set_to():
    p = dict(load_phases(TEMPLATE_DB, 519).p) | {"f_feed": 1.0, "Mode_feed": 1.0, "R_feed": 2.0}
    names = _names(p, reservoirs=2)
    assert "Feed R2" in names and "Feed R1" not in names
    acting, why = feed_loop(1).acting(p, {})
    assert not acting and "reservoir 2" in why


def test_the_watch_of_a_loop_scores_a_forecast():
    loop = next(loop for loop in CATALOGUE if loop.name == "Temperature")
    p = dict(load_phases(TEMPLATE_DB, 716).p) | {"f_Inoc": 1.0, "f_InocStart": 1.0}
    model = get_organism("escherichia_coli")
    state = build_state(p, model, dt=2 / 3600)
    run_steps(state, model, 900)
    result = forecast(state, model, None, 0.25, loop.watch(p))
    # The master's output is a jacket temperature near its working point.
    assert np.all(np.abs(result.output - p["thetaDJ_WP"]) < 10.0)
    assert result.metrics.at_stop == 0.0

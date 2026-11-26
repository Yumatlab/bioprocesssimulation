"""Errors inherited from MATLAB, fixed in 3.1.0 (FEHLER.md, docs/changes_from_matlab.md).

For every fix two kinds of test: that the error is gone, and that nothing
else moved — the fixed model gives exactly the old numbers wherever the old
code was not wrong. The second kind is what keeps a fix from being a
different model in disguise.
"""

from pathlib import Path

import numpy as np
import pytest

from biofermentation.core.runner import build_state, run_steps
from biofermentation.db import load_phases
from biofermentation.organisms import discover_organisms, get_organism

REPO_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_DB = REPO_ROOT / "src" / "biofermentation" / "resources" / "SimulationAppDB_template.db"
ORGANISMS = [("escherichia_coli", 716), ("pichia_pastoris", 519)]


@pytest.fixture(scope="module", autouse=True)
def _registry():
    discover_organisms()


def _state(organism: str, project: int, model=None, **parameters):
    model = model or get_organism(organism)
    p = dict(load_phases(TEMPLATE_DB, project).p)
    p.update(parameters)
    return build_state(p, model, dt=2 / 3600), model


def _identical(first, second) -> bool:
    a, b = first.trimmed(), second.trimmed()
    return a.keys() == b.keys() and all(
        np.array_equal(a[name], b[name], equal_nan=True) for name in a
    )


# ------------------------------------------------- F-07: antifoam at t = 0 --


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
def test_antifoam_doses_after_an_inoculation_at_the_start(organism, project):
    """MATLAB asked ToI != 0 — the time of inoculation, which is 0 at the start."""
    state, model = _state(
        organism, project, f_Inoc=1.0, f_InocStart=1.0, f_antifoam=1.0, VT30=0.5, FT3max=0.1
    )
    run_steps(state, model, 900)
    assert state.a.ToI == 0.0  # the case the old condition could not see
    assert np.nanmax(state.v.AAF[: state.idx + 1]) > 0.3
    assert state.v.VT3[state.idx] < 0.5


def _with_matlab_antifoam(organism: str):
    """The model with MATLAB's condition, for comparison only."""
    base = type(get_organism(organism))

    class Original(base):
        def _antifoam(self, state, prev):
            p, v, a = state.p, state.v, state.a
            if p.f_antifoam == 1 and a.ToI != 0:
                TON = v.t[prev] - a.ToI
                return p.AAFtast * p.VAF ** (TON / p.Ttast)
            return 0.0

    return Original()


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
def test_an_inoculation_during_the_run_gives_the_old_numbers(organism, project):
    """Inoculated after t = 0, ToI != 0 and inoc_occ are the same question."""
    runs = []
    for model in (get_organism(organism), _with_matlab_antifoam(organism)):
        state, model = _state(
            organism, project, model=model, f_Inoc=0.0, f_InocStart=0.0, f_antifoam=1.0
        )
        run_steps(state, model, 100)
        state.p.f_Inoc = 1.0
        run_steps(state, model, 500)
        assert state.a.ToI > 0
        runs.append(state)
    assert np.nanmax(runs[0].v.AAF[: runs[0].idx + 1]) > 0, "the antifoam did act"
    assert _identical(*runs)


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
def test_without_inoculation_there_is_still_no_antifoam(organism, project):
    state, model = _state(organism, project, f_Inoc=0.0, f_InocStart=0.0, f_antifoam=1.0)
    run_steps(state, model, 200)
    assert np.nanmax(state.v.AAF[: state.idx + 1]) == 0.0


# ------------------------------------------- F-04: crossed pump limits --


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
@pytest.mark.parametrize("direction", ["acid", "alkali"])
def test_each_ph_pump_is_held_by_its_own_limit(organism, project, direction):
    """MATLAB scaled the acid pump with FT2max and the alkali pump with FT1max.

    Two runs with the same limit for the pump at work and a different one for
    the other pump: the pump at work must not notice. With the crossed limits
    it did — its flow followed the other pump's limit.
    """
    flows = []
    for other in (0.2, 0.8):
        state, model = _state(organism, project, f_Inoc=1.0, f_InocStart=1.0, Mode_pH=1.0)
        # A setpoint no culture reaches, so that only one pump ever runs. Not
        # relative to pH0: Pichia's medium settles at 7.4 in the first step
        # from a pH0 of 5.0, so pH0 + 2 would lie below the actual pH.
        state.p.pHw = 3.0 if direction == "acid" else 11.0
        if direction == "acid":
            state.p.FT1max, state.p.FT2max = 0.3, other
        else:
            state.p.FT1max, state.p.FT2max = other, 0.3
        run_steps(state, model, 300)
        working = state.v.FT1 if direction == "acid" else state.v.FT2
        idle = state.v.FT2 if direction == "acid" else state.v.FT1
        series = np.asarray(working[: state.idx + 1])
        assert np.nanmax(series) > 0, "the pump at work did run"
        assert np.nanmax(series) <= 0.3 + 1e-12, "and stayed under its own limit"
        assert np.nanmax(idle[: state.idx + 1]) == 0.0
        flows.append(series)
    assert np.array_equal(flows[0], flows[1], equal_nan=True)


# ------------------------------------- F-05: RQ patched in the wrong slot --


def _with_matlab_rq(organism: str):
    """The model with MATLAB's patch of the previous slot, for comparison."""
    base = type(get_organism(organism))

    class Original(base):
        def _respiration_quotient(self, state, prev, i):
            v, a = state.v, state.a
            RQ_Z = v.xCO2[prev] / 100 * (1 - v.xOGin[prev]) - a.xCGin * (1 - v.xO2[prev] / 100)
            RQ_N = v.xOGin[prev] * (1 - v.xCO2[prev] / 100) - v.xO2[prev] / 100 * (1 - a.xCGin)
            v.RQ[i] = RQ_Z / RQ_N if RQ_N != 0 else 1.0
            if v.RQ[prev] <= 0:
                v.RQ[prev] = 0.0001

    return Original()


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
@pytest.mark.parametrize("inoculated", [True, False])
def test_the_newest_rq_is_never_below_zero(organism, project, inoculated):
    """Checked after every step, where the Variable Pool reads it."""
    state, model = _state(
        organism, project, f_Inoc=float(inoculated), f_InocStart=float(inoculated)
    )
    for _ in range(400):
        run_steps(state, model, 1)
        assert state.v.RQ[state.idx] > 0, state.idx


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
@pytest.mark.parametrize("inoculated", [True, False])
def test_the_rq_fix_changes_no_number_the_model_computes_with(organism, project, inoculated):
    """Every series identical; RQ itself only in the newest slot."""
    runs = []
    for model in (get_organism(organism), _with_matlab_rq(organism)):
        state, model = _state(
            organism, project, model=model, f_Inoc=float(inoculated), f_InocStart=float(inoculated)
        )
        run_steps(state, model, 600)
        runs.append(state.trimmed())
    fixed, original = runs
    patched = int(np.sum(original["RQ"] == 1e-4))
    assert patched > 0, "the patch was exercised"
    for name in fixed:
        if name == "RQ":
            continue
        assert np.array_equal(fixed[name], original[name], equal_nan=True), name
    assert np.array_equal(fixed["RQ"][:-1], original["RQ"][:-1])


# ---------------------------------- F-10: manual feed left on by a pulse --

VARIABLES = {1: "cXL", 2: "cS1L", 61: "t"}
OPERATOR_SYMBOLS = {1: ">=", 2: "<=", 3: ">", 4: "<", 5: "="}


def _pulse_sequence(automaton_class=None):
    """A short manual phase, a pulse of 0.02 h on reservoir 1, then manual."""
    from biofermentation.control import (
        EndCondition,
        PhaseAutomaton,
        PhaseStatus,
        PhaseType,
        StartCondition,
    )
    from biofermentation.db.models import Condition, Phase

    def phase(process_id, typeID, hours, **kwargs):
        return Phase(
            processID=process_id,
            projectID=1,
            statusID=PhaseStatus.UPCOMING,
            typeID=typeID,
            name=f"Phase {process_id}",
            start=Condition(typeID=StartCondition.PREVIOUS_ENDED),
            end=Condition(typeID=EndCondition.TIMER, value=hours),
            **kwargs,
        )

    phases = [
        phase(1, PhaseType.MANUAL, 0.05),
        phase(2, PhaseType.PULSE_FEED, 0.02, reservoirID=1),
        phase(3, PhaseType.MANUAL, 1.0),
    ]
    cls = automaton_class or PhaseAutomaton
    return cls(phases, variable_names=VARIABLES, operator_symbols=OPERATOR_SYMBOLS)


def _with_matlab_pulse():
    """The automaton as MATLAB has it: the log says f_feed goes to 0, it stays."""
    from biofermentation.control import PhaseAutomaton

    class Original(PhaseAutomaton):
        def _pulse_feed(self, state, index):
            before = state.p.f_feed
            super()._pulse_feed(state, index)
            state.p.f_feed = before

    return _pulse_sequence(Original)


def _manual_feed_run(automaton, f_feed):
    state, model = _state(
        "escherichia_coli",
        716,
        f_Inoc=1.0,
        f_InocStart=1.0,
        f_feed=f_feed,
        Mode_feed=0.0,
        R_feed=1.0,
        FR1w=0.01,
    )
    run_steps(state, model, 200, phases=automaton)
    return state


def test_a_pulse_switches_the_manual_feed_off():
    automaton = _pulse_sequence()
    state = _manual_feed_run(automaton, 1.0)
    pulse, after = automaton.phases[1], automaton.phases[2]
    assert pulse.end.time is not None, "the pulse ran and ended"
    assert state.p.f_feed == 0.0
    t = np.asarray(state.v.t[: state.idx + 1])
    feed = np.asarray(state.v.FR1[: state.idx + 1])
    assert np.all(feed[1:][t[1:] < pulse.start.time] == pytest.approx(0.01)), "manual feed before"
    assert np.all(feed[t > after.start.time + 0.002] == 0.0), "and none after the pulse"
    assert any("f_feed changed from 1.0 to 0.0" in line for line in automaton.log)


def test_with_matlab_the_manual_feed_came_back_after_the_pulse():
    """The counter-check: the old behaviour, measured on the same run."""
    automaton = _with_matlab_pulse()
    state = _manual_feed_run(automaton, 1.0)
    after = automaton.phases[2]
    t = np.asarray(state.v.t[: state.idx + 1])
    feed = np.asarray(state.v.FR1[: state.idx + 1])
    assert state.p.f_feed == 1.0
    assert np.all(feed[t > after.start.time + 0.002] == pytest.approx(0.01))


def test_a_pulse_without_manual_feed_gives_the_old_numbers():
    runs = [_manual_feed_run(a, 0.0) for a in (_pulse_sequence(), _with_matlab_pulse())]
    assert np.nanmax(runs[0].v.FR1[: runs[0].idx + 1]) > 0, "the pulse did feed"
    assert _identical(*runs)


def test_during_the_pulse_the_switch_changes_nothing():
    """The model reads f_feed only without a feed phase: up to the end of the
    pulse the run with the manual feed on is the run with it off."""
    automaton = _pulse_sequence()
    on = _manual_feed_run(automaton, 1.0)
    off = _manual_feed_run(_pulse_sequence(), 0.0)
    end = int(np.searchsorted(np.asarray(on.v.t[: on.idx + 1]), automaton.phases[1].end.time))
    t0 = int(np.searchsorted(np.asarray(on.v.t[: on.idx + 1]), automaton.phases[1].start.time))
    assert np.array_equal(on.v.FR1[t0 + 1 : end], off.v.FR1[t0 + 1 : end])


# ------------------------- F-08: the main gas switch in Aeration and Gasmix --

GAS = ("FnG", "FnAIR", "FnO2", "FnN2", "FnCO2")


def _with_matlab_aeration(organism: str):
    """The model with MATLAB's aeration: Mode_pO2 2 and 3 return first."""
    base = type(get_organism(organism))

    class Original(base):
        def _aeration(self, state, prev, i):
            p, v = state.p, state.v
            if p.Mode_pO2 in (2, 3):
                return
            if p.f_aeration == 1:
                v.FnAIR[i] = p.FnAIRw if p.f_air == 1 else 0.0
                v.FnO2[i] = p.FnO2w if p.f_O2 == 1 else 0.0
                v.FnG[i] = v.FnAIR[i] + v.FnO2[i] + v.FnN2[i] + v.FnCO2[i]
            else:
                v.FnG[i] = 0.0

    return Original()


def _gas_switched_off(organism, project, mode, model=None):
    """300 steps with gas, then 100 with the main switch off."""
    state, model = _state(
        organism, project, model=model, f_Inoc=1.0, f_InocStart=1.0, Mode_pO2=float(mode)
    )
    run_steps(state, model, 300)
    switched = state.idx
    state.p.f_aeration = 0.0
    run_steps(state, model, 100)
    return state, switched


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
@pytest.mark.parametrize("mode", [2, 3])
def test_the_main_switch_shuts_the_gas_in_aeration_and_gasmix(organism, project, mode):
    """MATLAB let the controller's air and oxygen flow on with the switch off."""
    state, switched = _gas_switched_off(organism, project, mode)
    after = slice(switched + 1, state.idx + 1)
    for name in GAS:
        assert np.all(np.asarray(state.v[name][after]) == 0.0), name
    # With no gas the pO2 mode no longer matters to the oxygen transfer: the
    # run without gas in manual mode has the same kLa from the step after.
    manual, _ = _gas_switched_off(organism, project, 0)
    later = slice(switched + 2, state.idx + 1)
    assert np.allclose(state.v.kLa[later], manual.v.kLa[later], rtol=1e-12)


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
@pytest.mark.parametrize("mode", [2, 3])
def test_with_matlab_the_gas_flowed_on(organism, project, mode):
    """The counter-check, on the same run."""
    state, switched = _gas_switched_off(organism, project, mode, _with_matlab_aeration(organism))
    after = slice(switched + 1, state.idx + 1)
    assert np.nanmax(state.v.FnG[after]) > 0
    assert np.all(np.asarray(state.v.xOGin[after]) == 0.0), "and carried no oxygen"


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
@pytest.mark.parametrize("mode", [0, 1, 2, 3, 4])
def test_with_the_gas_on_every_mode_gives_the_old_numbers(organism, project, mode):
    runs = []
    for model in (get_organism(organism), _with_matlab_aeration(organism)):
        state, model = _state(
            organism, project, model=model, f_Inoc=1.0, f_InocStart=1.0, Mode_pO2=float(mode)
        )
        run_steps(state, model, 300)
        runs.append(state)
    assert _identical(*runs)


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
@pytest.mark.parametrize("mode", [0, 1, 4])
def test_with_the_gas_off_elsewhere_only_the_shown_flows_change(organism, project, mode):
    """Modes 0, 1, 4 always shut the total; air and oxygen were carried on."""
    fixed, switched = _gas_switched_off(organism, project, mode)
    old, _ = _gas_switched_off(organism, project, mode, _with_matlab_aeration(organism))
    a, b = fixed.trimmed(), old.trimmed()
    for name in a:
        if name in GAS:
            continue
        assert np.array_equal(a[name], b[name], equal_nan=True), name
    assert np.nanmax(b["FnAIR"][switched + 1 :]) > 0, "MATLAB showed air flowing"
    assert np.all(a["FnAIR"][switched + 1 :] == 0.0)

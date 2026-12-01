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
from matlab_arithmetic import MatlabEscherichiaColi, matlab_lag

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


# ---------------------------------- F-02: frozen measurements in E. coli --
#
# MATLAB's meas_transfer_function converted the step width to hours a second
# time, so every measured series of E. coli stood still at its initial value.
# Since 3.1.0 E. coli calls `sensor_lag` like Pichia; nothing in the model
# reads the measured series, so they are the only numbers that move.

MEASURED = {"pHLm": "pHL", "thetaLm": "thetaL", "pO2m": "pO2", "cS1Lm": "cS1L"}


def _uncapped_lag(current_value, previous_value, tau, dt):
    """`sensor_lag` as it stood before 3.1.0, without the cap at 1."""
    return previous_value + (dt / (tau / 3600.0)) * (current_value - previous_value)


def _measured_run(
    monkeypatch=None, lag=None, organism="escherichia_coli", project=716, seconds=2.0, steps=900
):
    if lag is not None:
        monkeypatch.setattr(f"biofermentation.organisms.{organism}.model.sensor_lag", lag)
    p = dict(load_phases(TEMPLATE_DB, project).p)
    p.update(f_Inoc=1.0, f_InocStart=1.0, deltatsec=seconds)
    model = get_organism(organism)
    state = build_state(p, model, dt=seconds / 3600)
    run_steps(state, model, steps)
    return state.trimmed()


def test_the_lags_differ_by_the_conversion_squared():
    """dt/3600/tau against dt*3600/tau — the factor is 3600^2, not 3600.

    The original divides where the units ask for a multiplication, so the two
    are two conversions apart, not one: 12 960 000. Written down because the
    obvious guess is wrong, and a wrong factor in a comment is worse than none.
    """
    from biofermentation.organisms.shared import sensor_lag

    dt = 2 / 3600  # hours, as the state carries it
    frozen = matlab_lag(current_value=10.0, previous_value=0.0, tau=60.0, dt=dt)
    moving = sensor_lag(current_value=10.0, previous_value=0.0, tau=60.0, dt=dt)

    assert frozen < 1e-7, "the original freezes the measurement"
    # tau = 60 s at dt = 2 s closes a thirtieth of the gap per step.
    assert moving == pytest.approx(10.0 / 30.0, rel=1e-12)
    assert moving / frozen == pytest.approx(3600.0**2, rel=1e-9)


def test_ecoli_measurements_follow_the_process():
    run = _measured_run()
    for measured, true in MEASURED.items():
        start, gap = run[measured][0], abs(run[true][-1] - run[measured][0])
        assert gap > 0, true
        # Thirty minutes against a lag of 100 s at most: the measurement has
        # gone nearly all the way. cS1L falls steadily and its sensor (100 s)
        # trails by slope times tau, 5.6 % of the gap here.
        assert abs(run[measured][-1] - run[true][-1]) < 0.1 * gap, measured
        assert run[measured][-1] != start


def test_with_matlab_the_ecoli_measurements_stood_still(monkeypatch):
    """The counter-check: the original arithmetic on the same run."""
    run = _measured_run(monkeypatch, matlab_lag)
    for measured, true in MEASURED.items():
        moved = np.max(np.abs(run[measured] - run[measured][0]))
        gap = np.max(np.abs(run[true] - run[measured][0]))
        # pO2 falls by 91 % and its sensor by 5e-06 of that.
        assert moved < 1e-4 * gap, measured


def test_the_lag_fix_moves_nothing_but_the_measured_series(monkeypatch):
    fixed = _measured_run()
    old = _measured_run(monkeypatch, matlab_lag)
    assert fixed.keys() == old.keys()
    for name in fixed:
        if name in MEASURED:
            assert not np.array_equal(fixed[name], old[name]), name
        else:
            assert np.array_equal(fixed[name], old[name], equal_nan=True), name


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
def test_the_cap_changes_nothing_at_the_shipped_step(monkeypatch, organism, project):
    """dt = 2 s against tau >= 20 s: the factor never reaches the cap."""
    capped = _measured_run(organism=organism, project=project, steps=300)
    uncapped = _measured_run(monkeypatch, _uncapped_lag, organism, project, steps=300)
    assert capped.keys() == uncapped.keys()
    assert all(np.array_equal(capped[n], uncapped[n], equal_nan=True) for n in capped)


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
def test_a_step_longer_than_tau_cannot_make_a_sensor_overshoot(organism, project):
    """Uncapped, Pichia's pHLm reached 1.6e+36 at dt = 60 s within two hours.

    With the factor at most 1 every measurement is a weighted mean of its
    initial value and earlier process values, so it stays between them.
    """
    run = _measured_run(organism=organism, project=project, seconds=60.0, steps=120)
    for measured, true in MEASURED.items():
        values, process = run[measured], run[true][:-1]
        low = min(values[0], np.nanmin(process))
        high = max(values[0], np.nanmax(process))
        assert np.all(np.isfinite(values)), measured
        assert np.all((values >= low - 1e-9) & (values <= high + 1e-9)), measured


# ------------------------------------ F-03: values read a step too late --
#
# MATLAB computed a value at idx and read it at idx - 1 in the next
# expression. Fixed where that mixed two steps in one formula: the P part of
# the E. coli feed controller and of the Pichia aeration controller (I and D
# read idx), and QCO2max and OTRmax in both organisms. QCO2max and OTRmax
# change the reference run; the reference tests put MATLAB's indices back
# through MatlabEscherichiaColi and still pass at their old tolerances, which
# is the proof that nothing else moved.


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
def test_the_transfer_capacities_read_the_step_they_are_computed_in(organism, project):
    state, model = _state(organism, project, f_Inoc=1.0, f_InocStart=1.0)
    for _ in range(200):
        run_steps(state, model, 1)
        i, p, v = state.idx, state.p, state.v
        assert v.QCO2max[i] == v.QO2max[i] * p.MCO2 / p.MO2
        assert v.OTRmax[i] == v.kLa[i] * state.a.cOLmax


def _with_matlab_capacities(organism: str):
    base = type(get_organism(organism))

    class Original(base):
        _transfer_capacities = MatlabEscherichiaColi._transfer_capacities

    return Original()


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
def test_with_matlab_the_capacities_trailed_by_a_step(organism, project):
    """The counter-check, and that the agitation loop makes it matter."""
    state, model = _state(
        organism, project, model=_with_matlab_capacities(organism), f_Inoc=1.0, f_InocStart=1.0
    )
    run_steps(state, model, 200)
    v, p, i = state.v, state.p, state.idx
    assert v.QCO2max[i] == v.QO2max[i - 1] * p.MCO2 / p.MO2
    fixed, _ = _state(organism, project, f_Inoc=1.0, f_InocStart=1.0)
    run_steps(fixed, get_organism(organism), 200)
    assert not np.array_equal(fixed.v.OTRmax[: i + 1], v.OTRmax[: i + 1])


def test_the_ecoli_feed_controller_reads_one_step():
    """P, I and D all from ce_feedR1[idx], as in every other E. coli loop."""
    state, model = _state(
        "escherichia_coli",
        716,
        f_Inoc=1.0,
        f_InocStart=1.0,
        f_feed=1.0,
        Mode_feed=1.0,
        R_feed=1.0,
        cS1L0=1.0,
        cS1Lw=2.0,
    )
    for _ in range(100):
        run_steps(state, model, 1)
        a, i = state.a, state.idx
        assert a.cP_feedR1 == a.ce_feedR1[i] * state.p.KP_feedR1
    assert np.max(np.abs(np.diff(state.a.ce_feedR1[: state.idx + 1]))) > 0, "the error moved"


def test_the_pichia_aeration_controller_reads_one_step():
    """pO2w = 80 %: the shipped 20 % leaves the controller at its stop."""
    state, model = _state(
        "pichia_pastoris", 519, f_Inoc=1.0, f_InocStart=1.0, Mode_pO2=2.0, pO2w=80.0
    )
    for _ in range(300):
        run_steps(state, model, 1)
        a, i = state.a, state.idx
        assert a.cP_aeration == a.ce_aeration[i] * state.p.KP_aeration
    assert np.max(np.abs(np.diff(state.a.ce_aeration[: state.idx + 1]))) > 0, "the error moved"


# --------------------------------- F-34: OTR clamped in the wrong slot --
#
# MATLAB clamped OTR(idx-1) at zero after computing OTR(idx), like the RQ of
# F-05. Every reader takes OTR[prev] after that point, so the computation is
# the same; only the newest stored value stood below zero until the next step.

# Pichia with agitation control: the newest OTR was negative in 355 of 3600
# steps, the most of any mode measured.
OTR_RUNS = [("escherichia_coli", 716, 1.0), ("pichia_pastoris", 519, 1.0)]


def _matlab_oxygen(organism: str):
    """The shipped model with MATLAB's oxygen arithmetic put back (F-37).

    F-34 is a fix inside that arithmetic: OTR[i] from values of the step
    before. Since 3.2.0 the stored OTR comes from the state the solver ends
    on (F-37) and is clamped there, so the comparison runs on both sides with
    the constants MATLAB passed the oxygen balance.
    """
    base = type(get_organism(organism))

    class MatlabOxygen(base):
        def _oxygen_exchange(self, state, prev):
            return None

    return MatlabOxygen


def _with_matlab_otr(organism: str):
    """The model with MATLAB's clamp of the previous slot, for comparison.

    Puts the unclamped value back into the newest slot after the step; the
    inputs of the formula are all values of the previous step, which the step
    does not touch.
    """
    base = _matlab_oxygen(organism)

    class Original(base):
        def _growth(self, state, prev, i, CHL):
            result = super()._growth(state, prev, i, CHL)
            v = state.v
            StO = v.OTRmax[prev] / v.QO2max[prev] if v.QO2max[prev] > 0 else 1e20
            drive = v.xOGin[prev] - v.xOL[prev]
            base_ = 1 + StO - (1 - v.RQ[prev]) * StO * v.xOL[prev]
            v.OTR[i] = (
                v.OTRmax[prev]
                * drive
                * 2
                / (base_ + np.sqrt(base_**2 - 4 * (1 - v.RQ[prev]) * StO * drive))
            )
            return result

    return Original()


@pytest.mark.parametrize(("organism", "project", "mode"), OTR_RUNS)
def test_the_newest_otr_is_never_below_zero(organism, project, mode):
    state, model = _state(organism, project, f_Inoc=1.0, f_InocStart=1.0, Mode_pO2=mode)
    for _ in range(600):
        run_steps(state, model, 1)
        assert state.v.OTR[state.idx] >= 0, state.idx


@pytest.mark.parametrize(("organism", "project", "mode"), OTR_RUNS)
def test_the_otr_fix_changes_no_number_the_model_computes_with(organism, project, mode):
    """Every series identical; OTR itself only in the newest slot."""
    runs, newest = [], []
    for model in (_matlab_oxygen(organism)(), _with_matlab_otr(organism)):
        state, model = _state(
            organism, project, model=model, f_Inoc=1.0, f_InocStart=1.0, Mode_pO2=mode
        )
        below = 0
        for _ in range(600):
            run_steps(state, model, 1)
            below += state.v.OTR[state.idx] < 0
        runs.append(state.trimmed())
        newest.append(below)
    fixed, original = runs
    assert newest[0] == 0 and newest[1] > 0, "the old clamp was exercised"
    for name in fixed:
        if name == "OTR":
            continue
        assert np.array_equal(fixed[name], original[name], equal_nan=True), name
    assert np.array_equal(fixed["OTR"][:-1], np.maximum(original["OTR"][:-1], 0.0))


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
def test_a_supersaturated_start_has_no_negative_otr(organism, project):
    """pO2 at the start above 100 %: MATLAB's first step clamped OTR[0]."""
    state, _ = _state(organism, project, pO20=150.0)
    assert state.v.OTR[0] == 0.0


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
def test_a_negative_otr_saved_by_an_older_version_is_clamped_before_use(organism, project):
    """3.0.x could store a negative newest OTR; reopened, the step clamps it."""
    state, model = _state(organism, project, f_Inoc=1.0, f_InocStart=1.0)
    run_steps(state, model, 100)
    saved = state.idx
    state.v.OTR[saved] = -0.5
    run_steps(state, model, 1)
    assert state.v.OTR[saved] == 0.0


# ------------------ F-35 and F-36: the liquid at its boiling point --
#
# F-35: MATLAB clamped thetaL(idx-1) at 100 °C after the ODE, when every
# reader had used it already, and the next step started from the unclamped
# value — the older MATLAB version clamped the new value, as meant. F-36: the
# vapour pressure took °C where the formula wants kelvin, 15.8 bar at 100 °C.
# A jacket at 150 °C is the way to get there: the shipped heating stops at
# 48 °C after four hours.

HOT_JACKET = dict(thetaD0=150.0, thetaDJ_WP=150.0, thetaL0=95.0)


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
def test_the_liquid_is_held_at_its_boiling_point(organism, project):
    state, model = _state(organism, project, **HOT_JACKET)
    for _ in range(100):
        run_steps(state, model, 1)
        assert state.v.thetaL[state.idx] <= 100.0, state.idx
    assert state.a.boiling_steps > 90, "it did boil"
    assert state.v.pG[state.idx] < 1.1e5, "at the vapour pressure of 100 °C"


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
def test_the_vapour_pressure_at_100_degrees_is_one_atmosphere(organism, project):
    """1.013 bar in the steam tables; the formula gives 1.039 with kelvin."""
    state, model = _state(organism, project, thetaL0=100.0)
    run_steps(state, model, 1)
    assert state.v.pG[1] == pytest.approx(1.01325e5, rel=0.03)


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
def test_a_start_above_boiling_is_a_start_at_boiling(organism, project):
    runs = []
    for start in (100.0, 105.0):
        state, model = _state(organism, project, f_Inoc=1.0, f_InocStart=1.0, thetaL0=start)
        run_steps(state, model, 100)
        runs.append(state)
    assert _identical(*runs)


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
def test_a_temperature_saved_above_boiling_is_held_before_use(organism, project):
    """3.0.x could store a value above 100 °C; reopened, the step holds it."""
    state, model = _state(organism, project, thetaL0=99.0)
    run_steps(state, model, 1)
    saved = state.idx
    state.v.thetaL[saved] = 110.0
    run_steps(state, model, 1)
    assert state.v.thetaL[saved] == 100.0
    assert state.v.pG[state.idx] < 1.1e5, "the pressure saw 100 °C, not 110"


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
def test_a_run_below_boiling_never_enters_the_boiling_branch(organism, project):
    """Below 100 °C the fixed lines are not reached, so nothing else moved.

    Measured as well: twelve runs over two hours (pO2 modes 0-4, closed-loop
    feeds) and both verification records are identical to the digit.
    """
    state, model = _state(organism, project, f_Inoc=1.0, f_InocStart=1.0)
    run_steps(state, model, 600)
    assert state.a.get("boiling_steps", 0) == 0
    assert np.nanmax(state.v.thetaL[: state.idx + 1]) < 100.0


# --------------------------- F-06: the Pichia stirrer integral in rpm --
#
# With anti-windup off, MATLAB clamped the normalised integral of the
# agitation controller to [0, NStmax] = [0, 1500]; in its own unit the range
# is [0, 1]. At the shipped setpoint of 20 % pO2 never falls below it and the
# upper bound never acts; at 115 % the integral reached 120 (from step 1661).


def _agitation(pO2w, steps):
    state, model = _state(
        "pichia_pastoris", 519, f_Inoc=1.0, f_InocStart=1.0, Mode_pO2=1.0, pO2w=pO2w
    )
    largest = 0.0
    for _ in range(steps):
        run_steps(state, model, 1)
        largest = max(largest, state.a.cI_agi)
        assert 0.0 <= state.a.cI_agi <= 1.0, state.idx
    return largest


def test_the_stirrer_integral_stays_in_its_own_unit():
    assert _agitation(115.0, 2400) == 1.0, "the upper bound acted"


def test_at_the_shipped_setpoint_the_upper_bound_never_acts():
    """Below 1 throughout, so the old bound of 1500 gave the same numbers."""
    assert _agitation(20.0, 3600) < 1.0


# ----------------------- F-11: cooling water beyond its maximum flow --
#
# In automatic temperature control the cooling flow is (yC/100)·mdotCmax·10.
# MATLAB never held it at mdotCmax: E. coli's only limit on yC is a lower one,
# Pichia's caps yC at 100 and the factor 10 comes after. Cooling from 37 to
# 30 °C asked for up to 8694 kg/h against 1500. The factor itself stays — it
# acts as part of the slave gain, and without it the loop holds worse.

COOL_DOWN = dict(thetaL0=37.0, thetaD0=37.0, thetaLw=30.0)


def _cooling(organism, project, steps, **parameters):
    state, model = _state(organism, project, f_Inoc=1.0, f_InocStart=1.0, **parameters)
    flows = []
    for _ in range(steps):
        run_steps(state, model, 1)
        flows.append(state.a.mdotC)
    return np.array(flows), float(state.p.mdotCmax)


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
def test_the_cooling_flow_stays_within_its_maximum(organism, project):
    flows, maximum = _cooling(organism, project, 600, **COOL_DOWN)
    assert flows.max() == maximum, "the limit acted"
    assert flows.min() >= 0.0


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
def test_in_a_normal_run_the_cooling_limit_never_acts(organism, project):
    """Below the maximum throughout, so the run is the old one to the digit.

    Measured as well: twelve two-hour runs and both verification records
    unchanged.
    """
    flows, maximum = _cooling(organism, project, 3600)
    assert flows.max() < maximum


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
def test_a_negative_cooling_gain_does_not_heat(organism, project):
    """MATLAB's comment names KP = -10; with it the flow would turn negative."""
    flows, _ = _cooling(organism, project, 300, KP_temp2c=-10.0, **COOL_DOWN)
    assert flows.min() >= 0.0


# ------------- F-37: OTR and OUR inside the oxygen balance (3.2.0) --
#
# MATLAB handed the balance of dissolved oxygen the OTR and OUR of the step
# before, as constants — OTR computed from cOL two steps back. An explicit
# transfer term with a two-step delay: it rings from kLa·Δt ≈ 0.25 and
# diverges from ≈ 1, in open loop. The solver now evaluates both at the cOL it
# is integrating. The tests run the stirrer at a fixed speed (Mode_pO2 = 0),
# so no controller takes part.


def _zigzags(values: np.ndarray) -> int:
    """Steps where the series turns round by more than 1 % of its range."""
    d = np.diff(values)
    big = np.abs(d[1:]) > 0.01 * max(float(np.nanmax(np.abs(values))), 1e-9)
    return int(((np.sign(d[1:]) != np.sign(d[:-1])) & big).sum())


def _open_loop(organism, project, dt_s, hours, model=None, **parameters):
    model = model or get_organism(organism)
    p = dict(load_phases(TEMPLATE_DB, project).p) | {
        "f_Inoc": 1.0,
        "f_InocStart": 1.0,
        "Mode_pO2": 0.0,
        "NStw": 1500.0,
        "deltatsec": float(dt_s),
    }
    p.update(parameters)
    state = build_state(p, model, dt=dt_s / 3600)
    run_steps(state, model, round(hours * 3600 / dt_s))
    n = state.idx + 1
    return {name: np.asarray(state.v[name][:n], float) for name in ("t", "pO2", "OUR")}


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
def test_the_exchange_gives_matlabs_rates_at_matlabs_concentration(organism, project):
    """Only the coupling changes: fed what MATLAB used, the exchange returns MATLAB's rates.

    Run with MATLAB's arithmetic, every step's OTR and OUR are recomputed from
    the exchange of that step at the concentrations MATLAB read — cOL two
    steps back for the transfer, one step back for the uptake.
    """
    from biofermentation.organisms.shared import oxygen_exchange

    state, model = _state(
        organism, project, model=_matlab_oxygen(organism)(), f_Inoc=1.0, f_InocStart=1.0
    )
    checked = 0
    for _ in range(300):
        run_steps(state, model, 1)
        v, a, i = state.v, state.a, state.idx
        prev = i - 1
        exchange = oxygen_exchange(state, prev)
        assert exchange.otr(v.xOL[prev] * a.cOLmax) == pytest.approx(v.OTR[i], rel=1e-12, abs=1e-15)
        assert exchange.our(v.cOL[prev], v.cXL[prev]) == pytest.approx(v.OUR[i], rel=1e-14)
        checked += v.OTR[i] > 0 and v.OUR[i] > 0
    assert checked > 200, "the rates were not trivially zero"


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
def test_the_oxygen_balance_holds_at_ten_seconds(organism, project):
    """Stirrer at its maximum, kLa·Δt above 1 at 10 s: MATLAB's balance diverges.

    Against the same run at 2 s, one hour, no controller.
    """
    deviations = {}
    for label, factory in (("fixed", lambda: None), ("matlab", _matlab_oxygen(organism))):
        fine = _open_loop(organism, project, 2, 1.0, model=factory())
        coarse = _open_loop(organism, project, 10, 1.0, model=factory())
        reference = np.interp(coarse["t"], fine["t"], fine["pO2"])
        deviations[label] = (
            float(np.max(np.abs(coarse["pO2"] - reference))),
            float(coarse["pO2"].max()),
            _zigzags(coarse["pO2"]),
        )
    # No bound on pO2 itself: project 519 aerates with pure oxygen added, its
    # equilibrium is 124.7 % (CLAUDE.md).
    deviation, _, zigzags = deviations["fixed"]
    assert deviation < 15.0 and zigzags <= 1, deviations
    assert deviations["matlab"][0] > 50.0, f"the old coupling diverges: {deviations}"


def test_oxygen_limitation_no_longer_chatters():
    """E. coli with the slowest stirrer runs into oxygen limitation.

    There OUR's sensitivity to cOL (OURmax/kO) is large enough that MATLAB's
    one-step-late uptake jumps from step to step at 5 s.
    """
    results = {}
    for label, factory in (("fixed", lambda: None), ("matlab", _matlab_oxygen("escherichia_coli"))):
        run = _open_loop("escherichia_coli", 716, 5, 3.0, model=factory(), NStw=450.0)
        results[label] = (_zigzags(run["OUR"]), _zigzags(run["pO2"]))
    assert results["fixed"] == (0, 0), results
    assert results["matlab"][0] > 50, f"the old coupling chatters: {results}"

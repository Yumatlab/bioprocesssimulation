"""Measurements for phase 0 of the controller tuning tool.

    python tools/tuning_phase0.py fork        a copied state runs like the original
    python tools/tuning_phase0.py steps       open-loop step tests, FOPDT fit, Δt
    python tools/tuning_phase0.py baseline    today's loops at Δt = 2, 5, 10 s
    python tools/tuning_phase0.py all

Plan: `Projektplan_Regleroptimierung.md`, phase 0. The questions it answers:

- Can the forecast copy a running simulation with `copy.deepcopy` — state and
  phase automaton — and get the same numbers as the original?
- Does a first-order-plus-dead-time model (gain K, time constant T, dead
  time L) describe each loop's plant, in the units the controller computes in?
- Does the apparent dead time grow with the step width by about Δt/2?
- Where do the loops stand today, and which of them are supply limited?

**Step tests are differences of two copies.** The culture grows, so a single
run with a step in it would mix the response to the step with the drift of
the process. Both copies are put into open loop at the same operating point;
one gets the step, the other does not, and their difference is the response.
The normalisation of the error and of the output is the one the controller
uses, so K comes out in the units a tuning rule needs.
"""

import argparse
import copy
import shutil
import sys
import tempfile
import warnings
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.optimize import curve_fit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from biofermentation.control.phases import PhaseAutomaton, PhaseStatus
from biofermentation.core.runner import build_state, run_steps
from biofermentation.db import create_project, load_phases
from biofermentation.organisms import discover_organisms, get_organism
from biofermentation.resources import resource_root

TEMPLATE = resource_root() / "SimulationAppDB_template.db"
ECOLI_PROJECT = 716
PICHIA_PROJECT = 519
#: modelTab row of "Pichia model (late stage)", the one operating point where
#: Pichia's methanol feed has something to do (see tools/tune_pichia.py).
PICHIA_LATE_STAGE = 2

DTS = (2, 5, 10)  # seconds

warnings.filterwarnings("ignore", category=RuntimeWarning)


# ----------------------------------------------------------------- setups --


def ecoli_parameters(dt_s: float, **extra) -> dict:
    p = dict(load_phases(TEMPLATE, ECOLI_PROJECT).p)
    return p | {"f_Inoc": 1.0, "f_InocStart": 1.0, "deltatsec": float(dt_s)} | extra


_LATE = {}


def pichia_parameters(dt_s: float, **extra) -> dict:
    if "p" not in _LATE:
        database = Path(tempfile.mkdtemp()) / "phase0.db"
        shutil.copy(TEMPLATE, database)
        project = create_project(database, "Phase 0", PICHIA_LATE_STAGE)
        _LATE["p"] = dict(load_phases(database, project).p)
    return _LATE["p"] | {"f_Inoc": 1.0, "f_InocStart": 1.0, "deltatsec": float(dt_s)} | extra


def start(organism: str, dt_s: float, hours: float, **extra):
    """A state run closed loop up to the operating point."""
    params = ecoli_parameters if organism == "escherichia_coli" else pichia_parameters
    model = get_organism(organism)
    dt = dt_s / 3600
    state = build_state(params(dt_s, **extra), model, dt=dt)
    run_steps(state, model, round(hours / dt))
    return state, model


# ------------------------------------------------------------------- fork --


def fork_check() -> None:
    """deepcopy of state and automaton, then both run on: bitwise the same?"""
    print("## Fork: copy.deepcopy of state and phase automaton\n")
    setup = load_phases(TEMPLATE, PICHIA_PROJECT)
    model = get_organism("pichia_pastoris")
    dt = 2 / 3600
    p = dict(setup.p) | {"f_Inoc": 1.0, "f_InocStart": 1.0}
    state = build_state(p, model, dt=dt)
    # 519 was saved with its fed batch running; reset every phase to upcoming so
    # the automaton has to switch phases after the copy, not before it.
    for phase in setup.phases:
        phase.statusID = PhaseStatus.UPCOMING
    automaton = PhaseAutomaton.from_setup(setup)
    run_steps(state, model, 180, phases=automaton)

    at_copy = [int(ph.statusID) for ph in automaton.phases]
    twin_state, twin_automaton = copy.deepcopy((state, automaton))
    # The original's arrays must not be shared with the copy.
    shared = [n for n in state.v if state.v[n] is twin_state.v[n]]
    shared += [
        n for n in state.a if isinstance(state.a[n], np.ndarray) and state.a[n] is twin_state.a[n]
    ]
    shared += ["phases"] if automaton.phases is twin_automaton.phases else []

    run_steps(state, model, 21600, phases=automaton)
    run_steps(twin_state, model, 21600, phases=twin_automaton)

    stop = state.idx + 1
    differing = [
        name
        for name in state.v
        if not np.array_equal(state.v[name][:stop], twin_state.v[name][:stop], equal_nan=True)
    ]
    statuses = [int(ph.statusID) for ph in automaton.phases]
    twin_statuses = [int(ph.statusID) for ph in twin_automaton.phases]
    print(f"- shared objects after the copy: {shared or 'none'}")
    print(f"- run 0.1 h, copy, both run 12 h more: {state.idx} vs {twin_state.idx} steps")
    print(f"- series that differ: {differing or 'none'} (of {len(state.v)})")
    print(f"- phase statuses at the copy: {at_copy}; after: {statuses} vs {twin_statuses}")
    print(f"- automaton log entries: {len(automaton.log)} vs {len(twin_automaton.log)}")
    import time

    t0 = time.perf_counter()
    for _ in range(20):
        copy.deepcopy((state, automaton))
    print(
        f"- deepcopy of a {state.v.t[state.idx]:.1f} h state: "
        f"{(time.perf_counter() - t0) / 20 * 1000:.1f} ms\n"
    )


# ------------------------------------------------------------- step tests --


@dataclass
class Loop:
    """One loop, put into open loop so its output can be stepped by hand."""

    name: str
    organism: str
    extra: dict  # parameters for the closed-loop run up to the operating point
    hours: float  # operating point
    measurement: str  # series in v
    y_scale: str  # how the controller normalises its error (callable name below)
    du: float  # step of the normalised output
    horizon: float  # hours

    def open(self, state):
        """Freeze the output at its present value, return it normalised."""
        return OPENERS[self.name](state, None)

    def step(self, state, u):
        OPENERS[self.name](state, u)


def _agi(state, u):
    p, v = state.p, state.v
    if u is None:
        p.Mode_pO2 = 0.0
        p.f_motor = 1.0
        p.NStw = float(v.NSt[state.idx])
        return p.NStw / p.NStmax
    p.NStw = u * p.NStmax


def _aeration(state, u):
    p, v = state.p, state.v
    if u is None:
        p.Mode_pO2 = 0.0
        p.f_air = 1.0
        p.f_O2 = 1.0
        p.FnAIRw = float(v.FnAIR[state.idx])
        p.FnO2w = float(v.FnO2[state.idx])
        # The controller's output is FnAIR/FnAIRmax plus the oxygen overflow.
        return p.FnAIRw / p.FnAIRmax + p.FnO2w / p.FnO2max
    p.FnAIRw = min(u, 1.0) * p.FnAIRmax
    p.FnO2w = max(u - 1.0, 0.0) * p.FnO2max


def _gasmix(state, u):
    p, v = state.p, state.v
    if u is None:
        p.Mode_pO2 = 0.0
        p.f_air = 1.0
        p.f_O2 = 1.0
        air, oxygen = float(v.FnAIR[state.idx]), float(v.FnO2[state.idx])
        p.FnAIRw, p.FnO2w = air, oxygen
        p.FnGw = air + oxygen
        return (air * p.xOAIR + oxygen) / (air + oxygen)
    p.FnAIRw = p.FnGw * (u - 1) / (p.xOAIR - 1)
    p.FnO2w = p.FnGw - p.FnAIRw


def _feed_po2(state, u):
    p, v = state.p, state.v
    if u is None:
        p.Mode_pO2 = 0.0
        p.f_feed = 1.0
        p.Mode_feed = 0.0
        p.R_feed = 1.0
        p.FR1w = float(v.FR1[state.idx])
        return p.FR1w / p.FR1max
    p.FR1w = u * p.FR1max


def _feed(n):
    def opener(state, u):
        p, v = state.p, state.v
        if u is None:
            p.Mode_feed = 0.0
            p[f"FR{n}w"] = float(v[f"FR{n}"][state.idx])
            return p[f"FR{n}w"] / p[f"FR{n}max"]
        p[f"FR{n}w"] = max(u, 0.0) * p[f"FR{n}max"]

    return opener


def _temperature(state, u):
    """The master of the cascade, with the slave left closed.

    The master's output is the jacket setpoint cP + cI + thetaDJ_WP. With its
    gains at zero the integral stands still, and thetaDJ_WP carries the rest,
    so stepping thetaDJ_WP steps the master's output and nothing else.
    """
    p, a = state.p, state.a
    if u is None:
        p.KP_temp1 = 0.0
        p.KI_temp1 = 0.0
        p.thetaDJ_WP = p.thetaDJ_WP + float(a.cP_Part)
        return p.thetaDJ_WP + float(a.cI_Part[state.idx])
    p.thetaDJ_WP = u - float(a.cI_Part[state.idx])


def _harvest(state, u):
    p = state.p
    if u is None:
        p.Mode_harvest = 0.0
        p.f_harvest = 1.0
        p.FHrelw = 0.0
        return 0.0
    p.FHrelw = u * 100


def _alkali(state, u):
    p = state.p
    if u is None:
        p.Mode_pH = 0.0
        p.f_alkali = 0.0
        p.f_acid = 0.0
        return 0.0
    p.f_alkali = 1.0 if u > 0 else 0.0


OPENERS = {
    "pO2 agitation": _agi,
    "pO2 aeration": _aeration,
    "pO2 gas mixing": _gasmix,
    "pO2 feed": _feed_po2,
    "feed R1": _feed(1),
    "feed R2": _feed(2),
    "temperature": _temperature,
    "liquid weight": _harvest,
    "pH (alkali pump)": _alkali,
}


def isolate(state, loop: Loop) -> None:
    """Hold every other loop's output where it is, for the length of a test.

    Left closed, the other loops answer the step too, and not smoothly: the
    stirrer heat goes with NSt cubed and the pH controller has a dead band,
    so the temperature response came out with steps in it that were neither
    the jacket nor the liquid.
    """
    p = state.p
    po2 = {1: "pO2 agitation", 2: "pO2 aeration", 3: "pO2 gas mixing", 4: "pO2 feed"}.get(
        int(p.Mode_pO2)
    )
    if po2 and po2 != loop.name:
        OPENERS[po2](state, None)
    if p.Mode_temp == 1 and loop.name != "temperature":
        _temperature(state, None)
    if p.Mode_pH == 1 and not loop.name.startswith("pH"):
        _alkali(state, None)
    if p.get("f_feed") == 1 and p.get("Mode_feed") == 1 and not loop.name.startswith("feed R"):
        _feed(int(p.R_feed))(state, None)


def y_normalised(loop: Loop, state, values: np.ndarray) -> np.ndarray:
    p = state.p
    scale = {
        "99": 99.0,
        "100": 100.0,
        "gasmix": 1 - p.xOAIR,
        "feedR1": p.cS1R1 * 0.2 - 0.01,
        "feedR2": p.get("cS2R2", np.nan) * 0.2 - 0.01,
        "temp": p.thetaLmaxgr - p.thetaLmingr,
        "lw": (p.VLmax - p.VLmin) * p.rhoL,
        "pH": p.pHLmaxgr - p.pHLmingr,
    }[loop.y_scale]
    return values / scale


LOOPS = [
    Loop("pO2 agitation", "escherichia_coli", {"Mode_pO2": 1.0}, 1.5, "pO2", "99", 0.05, 0.05),
    Loop("pO2 aeration", "escherichia_coli", {"Mode_pO2": 2.0}, 1.5, "pO2", "99", 0.05, 0.05),
    # At the shipped 20 % the gas mixing controller sits at its lower stop for
    # the whole batch — air alone already gives 33 to 42 %. 50 % puts it to
    # work.
    Loop(
        "pO2 gas mixing",
        "escherichia_coli",
        {"Mode_pO2": 3.0, "pO2w": 50.0},
        1.5,
        "pO2",
        "gasmix",
        0.02,
        0.05,
    ),
    Loop(
        "pO2 feed",
        "escherichia_coli",
        {"Mode_pO2": 4.0, "cS1L0": 0.5},
        1.5,
        "pO2",
        "100",
        0.05,
        0.1,
    ),
    Loop(
        "feed R1",
        "escherichia_coli",
        {"f_feed": 1.0, "Mode_feed": 1.0, "R_feed": 1.0, "cS1L0": 0.5},
        2.0,
        "cS1L",
        "feedR1",
        0.05,
        0.5,
    ),
    Loop("temperature", "escherichia_coli", {}, 1.5, "thetaL", "temp", 1.0, 1.0),
    Loop("liquid weight", "escherichia_coli", {}, 1.5, "VL", "lw", 0.1, 0.25),
    Loop("pH (alkali pump)", "escherichia_coli", {}, 1.5, "pHL", "pH", 1.0, 0.05),
    Loop(
        "pO2 agitation",
        "pichia_pastoris",
        # Without its D part: with it the stirrer bangs between its stops
        # and the operating point is one of them (see the bench output).
        {"Mode_pO2": 1.0, "pO2w": 60.0, "f_feed": 1.0, "Mode_feed": 1.0, "KD_agi": 0.0},
        1.0,
        "pO2",
        "99",
        0.05,
        0.05,
    ),
    Loop(
        "feed R2",
        "pichia_pastoris",
        {"f_feed": 1.0, "Mode_feed": 1.0},
        1.0,
        "cS2L",
        "feedR2",
        0.02,
        0.5,
    ),
    Loop("temperature", "pichia_pastoris", {}, 1.0, "thetaL", "temp", 1.0, 1.0),
]


def fopdt(t, K, T, L):
    s = np.clip(t - L, 0.0, None)
    return K * (1 - np.exp(-s / max(T, 1e-12)))


def integrating(t, k, T, L):
    """An integrator behind a first-order lag, with dead time."""
    s = np.clip(t - L, 0.0, None)
    T = max(T, 1e-12)
    return k * (s - T * (1 - np.exp(-s / T)))


def fit(t: np.ndarray, y: np.ndarray, du: float) -> dict:
    """Both models on the response per unit step; the better one wins."""
    y = y / du
    out = {}
    span = t[-1]
    guesses = {
        "fopdt": (
            fopdt,
            (y[-1] or 1e-6, span / 5, span / 50),
            ([-np.inf, 1e-9, 0], [np.inf, 10 * span, span]),
        ),
        "integrating": (
            integrating,
            ((y[-1] / span) or 1e-6, span / 10, span / 50),
            ([-np.inf, 1e-9, 0], [np.inf, 10 * span, span]),
        ),
    }
    for kind, (f, p0, bounds) in guesses.items():
        try:
            popt, _ = curve_fit(f, t, y, p0=p0, bounds=bounds, maxfev=20000)
        except (RuntimeError, ValueError):
            continue
        residual = y - f(t, *popt)
        total = np.sum((y - y.mean()) ** 2) or 1e-30
        out[kind] = (popt, 1 - np.sum(residual**2) / total)
    best = max(out, key=lambda k: out[k][1]) if out else None
    return {"models": out, "best": best}


def step_test(loop: Loop, dt_s: float, sign: float = 1.0) -> dict:
    """One step at one Δt, from the operating point reached at Δt = 2 s.

    The operating point is always run up at 2 s and Δt is changed on the
    copies, as the control window does it on a running process. Run up at
    5 or 10 s the loops arrive somewhere else (E. coli's stirrer at its
    minimum), and a comparison across Δt would compare operating points.
    """
    state, model = _operating_point(loop)
    base = copy.deepcopy(state)
    stepped = copy.deepcopy(state)
    for twin in (base, stepped):
        twin.dt = dt_s / 3600
        twin.p["deltatsec"] = float(dt_s)
    for twin in (base, stepped):
        isolate(twin, loop)
    u0 = loop.open(base)
    loop.open(stepped)
    du = sign * loop.du
    loop.step(stepped, u0 + du)
    i0 = state.idx
    n = round(loop.horizon / (dt_s / 3600))
    run_steps(base, model, n)
    run_steps(stepped, model, n)
    stop = base.idx + 1
    t = (np.asarray(base.v.t[i0:stop]) - base.v.t[i0]) * 3600  # seconds
    y0 = y_normalised(loop, base, np.asarray(base.v[loop.measurement][i0:stop], float))
    y1 = y_normalised(loop, stepped, np.asarray(stepped.v[loop.measurement][i0:stop], float))
    result = fit(t / 3600, y1 - y0, du)
    result.update(u0=u0, du=du, t=t, dy=y1 - y0, base=base)
    return result


def describe(result: dict) -> str:
    best = result["best"]
    if best is None:
        return "no fit"
    popt, r2 = result["models"][best]
    if best == "fopdt":
        K, T, L = popt
        return f"FOPDT  K={K:+.4g}  T={T * 3600:7.1f} s  L={L * 3600:6.1f} s  R²={r2:.4f}"
    k, T, L = popt
    return f"integr k'={k:+.4g}/h  T={T * 3600:7.1f} s  L={L * 3600:6.1f} s  R²={r2:.4f}"


_POINTS: dict = {}


def _operating_point(loop: Loop):
    key = (loop.organism, tuple(sorted(loop.extra.items())), loop.hours)
    if key not in _POINTS:
        _POINTS[key] = start(loop.organism, 2, loop.hours, **loop.extra)
    return _POINTS[key]


def steps() -> None:
    print("## Step tests, open loop, difference of two copies\n")
    print("K in the controller's own units: Δ(normalised error input) per Δ(output).")
    print("Time origin: the step the output is changed in.\n")
    for loop in LOOPS:
        print(
            f"### {loop.organism} — {loop.name} (operating point {loop.hours} h, step {loop.du:+g})"
        )
        Ls = []
        for dt_s in DTS:
            r = step_test(loop, dt_s)
            other = step_test(loop, dt_s, -1.0)
            text = describe(r)
            if r["best"]:
                Ls.append((dt_s, r["models"][r["best"]][0][2] * 3600))
            gain = lambda res: res["models"][res["best"]][0][0] if res["best"] else np.nan  # noqa: E731
            sym = gain(other) / gain(r) if gain(r) else np.nan
            print(f"- Δt={dt_s:>2} s  u0={r['u0']:.4g}  {text}  (-step/+step gain {sym:.3f})")
        if len(Ls) >= 2:
            slope = np.polyfit([d for d, _ in Ls], [L for _, L in Ls], 1)[0]
            print(f"- dead time grows by {slope:.2f}·Δt per Δt (rule of thumb: 0.5)")
        print()


# --------------------------------------------------------------- baseline --


def score(t, y, w, u, lo, hi):
    e = y - w
    dt = np.diff(t, prepend=t[0])
    return {
        "IAE": float(np.sum(np.abs(e) * dt)),
        "RMS": float(np.sqrt(np.mean(e**2))),
        "max": float(np.max(np.abs(e))),
        "travel": float(np.abs(np.diff(u)).sum()),
        "at_stop": float(np.mean((u <= lo + 1e-6) | (u >= hi - 1e-6)) * 100),
    }


#: The pO2 gains of "Escherichia model" in model_parameterTab.
TUNED = {
    "KP_agi": 1.0,
    "KI_agi": 60.0,
    "KD_agi": 0.002,
    "KP_aeration": 5.0,
    "KI_aeration": 500.0,
    "KD_aeration": 0.005,
    "KP_gasmix": 0.012,
    "KI_gasmix": 1.0,
    "KD_gasmix": 1e-5,
}

#: organism, extra, label, measurement, setpoint, the controller's output as
#: it computes it (normalised), and that output's stops.
BASELINE = [
    (
        "escherichia_coli",
        {"Mode_pO2": 1.0},
        "pO2 agitation",
        "pO2",
        "pO2w",
        lambda v, p: v.NSt / p.NStmax,
        (0.3, 1.0),
    ),
    # FnAIR stands at its maximum while the controller goes on through the
    # oxygen overflow; the output is both together.
    (
        "escherichia_coli",
        {"Mode_pO2": 2.0},
        "pO2 aeration",
        "pO2",
        "pO2w",
        lambda v, p: v.FnAIR / p.FnAIRmax + v.FnO2 / p.FnO2max,
        (0.3, 2.0),
    ),
    (
        "escherichia_coli",
        {"Mode_pO2": 3.0},
        "pO2 gas mixing",
        "pO2",
        "pO2w",
        lambda v, p: v.xOGin,
        (0.2094, 1.0),
    ),
    # Project 716 keeps the gains it was created with; the model carries the
    # ones tools/tune_po2.py found, and that is what a new project gets.
    (
        "escherichia_coli",
        {"Mode_pO2": 1.0} | TUNED,
        "pO2 agitation (model)",
        "pO2",
        "pO2w",
        lambda v, p: v.NSt / p.NStmax,
        (0.3, 1.0),
    ),
    (
        "escherichia_coli",
        {"Mode_pO2": 2.0} | TUNED,
        "pO2 aeration (model)",
        "pO2",
        "pO2w",
        lambda v, p: v.FnAIR / p.FnAIRmax + v.FnO2 / p.FnO2max,
        (0.3, 2.0),
    ),
    (
        "escherichia_coli",
        {"Mode_pO2": 3.0} | TUNED,
        "pO2 gas mixing (model)",
        "pO2",
        "pO2w",
        lambda v, p: v.xOGin,
        (0.2094, 1.0),
    ),
    (
        "escherichia_coli",
        {"Mode_pO2": 4.0, "cS1L0": 0.5},
        "pO2 feed",
        "pO2",
        "pO2w",
        lambda v, p: v.FR1 / p.FR1max,
        (0.0, 1.0),
    ),
    ("escherichia_coli", {}, "temperature", "thetaL", "thetaLw", lambda v, p: v.thetaD, None),
    # Two pumps: acid positive, alkali negative.
    (
        "escherichia_coli",
        {},
        "pH",
        "pHL",
        "pHw",
        lambda v, p: v.FT1 / p.FT1max - v.FT2 / p.FT2max,
        (-1.0, 1.0),
    ),
    (
        "escherichia_coli",
        {"f_feed": 1.0, "Mode_feed": 1.0, "cS1L0": 0.5},
        "feed R1",
        "cS1L",
        "cS1Lw",
        lambda v, p: v.FR1 / p.FR1max,
        (0.0, 1.0),
    ),
    (
        "pichia_pastoris",
        {"Mode_pO2": 1.0},
        "pO2 agitation",
        "pO2",
        "pO2w",
        lambda v, p: v.NSt / p.NStmax,
        (0.3, 1.0),
    ),
    (
        "pichia_pastoris",
        {"f_feed": 1.0, "Mode_feed": 1.0},
        "feed R2",
        "cS2L",
        "cS2Lw",
        lambda v, p: v.FR2 / p.FR2max,
        (0.0, 1.0),
    ),
    ("pichia_pastoris", {}, "temperature", "thetaL", "thetaLw", lambda v, p: v.thetaD, None),
    (
        "pichia_pastoris",
        {},
        "pH",
        "pHL",
        "pHw",
        lambda v, p: v.FT1 / p.FT1max - v.FT2 / p.FT2max,
        (-1.0, 1.0),
    ),
]


class _Series:
    def __init__(self, state, window):
        self._v, self._w = state.v, window

    def __getattr__(self, name):
        return np.asarray(self._v[name][self._w], float)


def baseline() -> None:
    print("## Baseline: shipped gains, 'carry on', 2 h after a 0.5 h start-up\n")
    print("Output normalised as the controller computes it; travel in those units.\n")
    print("| organism | loop | Δt | IAE [unit·h] | RMS | max abs(e) | travel | at stop [%] |")
    print("|---|---|---|---|---|---|---|---|")
    for organism, extra, label, meas, setp, output, stops in BASELINE:
        for dt_s in DTS:
            params = ecoli_parameters if organism == "escherichia_coli" else pichia_parameters
            model = get_organism(organism)
            dt = dt_s / 3600
            state = build_state(params(dt_s, **extra), model, dt=dt)
            run_steps(state, model, round(2.5 / dt))
            window = slice(round(0.5 / dt), state.idx + 1)
            series = _Series(state, window)
            u = output(series, state.p)
            low, high = stops if stops else (-np.inf, np.inf)
            s = score(series.t, getattr(series, meas), state.p[setp], u, low, high)
            print(
                f"| {organism.split('_')[0]} | {label} | {dt_s} s | {s['IAE']:.4g} "
                f"| {s['RMS']:.4g} | {s['max']:.4g} | {s['travel']:.4g} | {s['at_stop']:.0f} |"
            )
    print()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("what", choices=("fork", "steps", "baseline", "all"))
    args = parser.parse_args()
    discover_organisms()
    if args.what in ("fork", "all"):
        fork_check()
    if args.what in ("steps", "all"):
        steps()
    if args.what in ("baseline", "all"):
        baseline()


if __name__ == "__main__":
    main()

"""Step test, process model and a tuning rule (controller tuning, phase 3).

Plan: `Projektplan_Regleroptimierung.md`, K7. Controllers are not tuned from
nothing by trial: a step in the open loop gives the process gain K, time
constant T and dead time L, and a rule turns them into gains — here SIMC
(Skogestad 2003) with one knob, the closed-loop time constant τc, by default
τc = θ ("tight").

How it is measured, as in phase 0 (`tools/tuning_phase0.py`):

- **On copies, as a difference.** Two copies of the process, both with the
  loop opened at its present output; one gets the step. Their difference is
  the response, with the growth of the culture taken out. The process is
  never touched.
- **Without phases, the other loops held.** A phase starting in one copy and
  not the other, or another loop answering, would be measured as the plant.
- **In the controller's own units.** K is Δ(error input)/Δ(output) as the
  catalogue normalises them, so the gains come out in the units the code
  computes with (`KI` in 1/h, `KD` in h).
- **At the step width of the project.** What grows with Δt is the dead time,
  and the step test measures it there. The rule adds Δt/2 for the
  controller's hold (plan, phase 0 result 4) and the 3.6 s of the error
  filter every controller has.
- **Only where a form fits.** Below R² = 0.9 — in both directions — there is
  no proposal. Aeration in its oxygen overflow and gas mixing overshoot after
  a step; a rule for a first-order process would be applied to something
  that is not one.

Two process forms (phase 0): first order with dead time, and an integrator
behind a lag (feed, liquid weight). Both rules give a PI controller; the D
part is proposed off.
"""

import copy
import math
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from scipy.optimize import curve_fit

from ..core.forecast import run_blocks
from ..core.state import SimulationState
from ..organisms.base import OrganismModel
from .tuning import TunableLoop

# --------------------------------------------------------- opening loops --
#
# Each opener holds the loop's output where it is and returns it in the
# controller's units; called with a value it sets the output to it. The
# loop's mode goes to manual on the copy — the copy only.

Opener = Callable[[SimulationState, float | None], float]


def _agitation(state, u=None):
    p, v = state.p, state.v
    if u is None:
        p.Mode_pO2 = 0.0
        p.f_motor = 1.0
        p.NStw = float(v.NSt[state.idx])
        return p.NStw / p.NStmax
    p.NStw = u * p.NStmax
    return u


def _aeration(state, u=None):
    p, v = state.p, state.v
    if u is None:
        p.Mode_pO2 = 0.0
        p.f_air = p.f_O2 = 1.0
        p.FnAIRw = float(v.FnAIR[state.idx])
        p.FnO2w = float(v.FnO2[state.idx])
        return p.FnAIRw / p.FnAIRmax + p.FnO2w / p.FnO2max
    p.FnAIRw = min(u, 1.0) * p.FnAIRmax
    p.FnO2w = max(u - 1.0, 0.0) * p.FnO2max
    return u


def _gas_mixing(state, u=None):
    p, v = state.p, state.v
    if u is None:
        p.Mode_pO2 = 0.0
        p.f_air = p.f_O2 = 1.0
        air, oxygen = float(v.FnAIR[state.idx]), float(v.FnO2[state.idx])
        p.FnAIRw, p.FnO2w, p.FnGw = air, oxygen, air + oxygen
        return (air * p.xOAIR + oxygen) / (air + oxygen)
    p.FnAIRw = p.FnGw * (u - 1) / (p.xOAIR - 1)
    p.FnO2w = p.FnGw - p.FnAIRw
    return u


def _po2_feed(state, u=None):
    p, v = state.p, state.v
    if u is None:
        p.Mode_pO2 = 0.0
        p.f_feed = 1.0
        p.Mode_feed = 0.0
        p.R_feed = 1.0
        p.FR1w = float(v.FR1[state.idx])
        return p.FR1w / p.FR1max
    p.FR1w = u * p.FR1max
    return u


def _feed(n: int) -> Opener:
    def opener(state, u=None):
        p, v = state.p, state.v
        if u is None:
            p.Mode_feed = 0.0
            p[f"FR{n}w"] = float(v[f"FR{n}"][state.idx])
            return p[f"FR{n}w"] / p[f"FR{n}max"]
        p[f"FR{n}w"] = max(u, 0.0) * p[f"FR{n}max"]
        return u

    return opener


def _temperature(state, u=None):
    """The master, with the slave left closed: its gains to zero, the rest
    of its output carried by the working point, which the step then moves."""
    p, a = state.p, state.a
    if u is None:
        p.thetaDJ_WP = p.thetaDJ_WP + float(a.cP_Part)
        p.KP_temp1 = p.KI_temp1 = 0.0
        return p.thetaDJ_WP + float(a.cI_Part[state.idx])
    p.thetaDJ_WP = u - float(a.cI_Part[state.idx])
    return u


def _liquid_weight(state, u=None):
    p, v = state.p, state.v
    if u is None:
        p.Mode_harvest = 0.0
        p.f_harvest = 1.0
        p.FHrelw = float(v.FH[state.idx]) / p.FHmax * 100
        return p.FHrelw / 100
    p.FHrelw = max(u, 0.0) * 100
    return u


def _ph(state, u=None):
    """Held, not stepped: pumps off. pH gets no proposal (dead band)."""
    p = state.p
    if u is None:
        p.Mode_pH = 0.0
        p.f_alkali = p.f_acid = 0.0
        return 0.0
    raise ValueError("the pH loop is not step-tested")


OPENERS: dict[str, Opener] = {
    "pH": _ph,
    "Temperature": _temperature,
    "pO2 — agitation": _agitation,
    "pO2 — aeration": _aeration,
    "pO2 — gas mixing": _gas_mixing,
    "pO2 — feed": _po2_feed,
    "Liquid weight": _liquid_weight,
}

#: How long a step is watched [h] and how large it is (in the output's
#: units), per loop; from the time constants measured in phase 0.
TEST_HOURS = {
    "Temperature": 1.0,
    "pO2 — agitation": 0.05,
    "pO2 — aeration": 0.05,
    "pO2 — gas mixing": 0.05,
    "pO2 — feed": 0.1,
    "Liquid weight": 0.25,
    "Feed R": 0.5,
}
STEP_SIZE = {"Temperature": 1.0, "pO2 — gas mixing": 0.02}
DEFAULT_STEP = 0.05

#: Below this the response is taken to have neither form, and no proposal is
#: made: a rule applied to a poor fit pretends to an accuracy it has not.
MIN_FIT = 0.9
#: Below this largest answer (normalised) the output does not move the
#: measurement at this operating point.
MIN_ANSWER = 1e-6
#: Every controller filters its error with this time constant [h] before
#: using it (`pt1_filter`, 3.6 s); it is a lag in the loop like any other.
FILTER_T = 0.001


def opener_for(loop: TunableLoop) -> Opener:
    if loop.reservoir is not None:
        return _feed(loop.reservoir)
    return OPENERS[loop.name]


def _test_hours(loop: TunableLoop) -> float:
    return TEST_HOURS["Feed R" if loop.reservoir is not None else loop.name]


def hold_other_loops(state: SimulationState, loop: TunableLoop, loops) -> None:
    """Hold every other acting loop's output where it is."""
    for other in loops:
        if other.name != loop.name and other.acting(state.p, state.a)[0]:
            opener_for(other)(state)


# ------------------------------------------------------------- step test --


@dataclass(frozen=True)
class StepResponse:
    t: np.ndarray  # [h] from the step
    dy: np.ndarray  # difference of the normalised measurement, stepped - held
    u0: float
    du: float
    y0: float  # normalised measurement at the step
    dt: float  # [h]


def step_test(
    state: SimulationState,
    model: OrganismModel,
    loop: TunableLoop,
    *,
    loops=(),
    size: float | None = None,
    hours: float | None = None,
    direction: int = 0,
) -> StepResponse:
    """Step the loop's output on two copies; the process stays as it is.

    By default the step points away from the nearer stop, so that it fits
    within them; `direction` +-1 asks for one.
    """
    held, stepped = copy.deepcopy(state), copy.deepcopy(state)
    opener = opener_for(loop)
    for twin in (held, stepped):
        hold_other_loops(twin, loop, loops)
    u0 = opener(held)
    opener(stepped)

    low, high = loop.stops(dict(state.p))
    size = size if size is not None else STEP_SIZE.get(loop.name, DEFAULT_STEP)
    away_from_the_nearer_stop = size if (high - u0) >= (u0 - low) else -size
    du = math.copysign(size, direction) if direction else away_from_the_nearer_stop
    opener(stepped, u0 + du)

    start = state.idx
    steps = max(2, round((hours or _test_hours(loop)) / state.dt))
    run_blocks(held, model, None, steps)
    run_blocks(stepped, model, None, steps)

    window = slice(start, held.idx + 1)
    p = dict(state.p)
    scale = loop.error_scale(p) / loop.measured(p)
    t = np.asarray(held.v.t[window], float)
    y_held = np.asarray(held.v[loop.measurement][window], float) / scale
    y_stepped = np.asarray(stepped.v[loop.measurement][window], float) / scale
    return StepResponse(
        t=t - t[0],
        dy=y_stepped - y_held,
        u0=float(u0),
        du=float(du),
        y0=float(y_held[0]),
        dt=state.dt,
    )


# ----------------------------------------------------------------- models --


def first_order(t, K, T, L):
    s = np.clip(t - L, 0.0, None)
    return K * (1 - np.exp(-s / max(T, 1e-12)))


def integrating(t, k, T, L):
    """An integrator behind a first-order lag, with dead time."""
    s = np.clip(t - L, 0.0, None)
    T = max(T, 1e-12)
    return k * (s - T * (1 - np.exp(-s / T)))


@dataclass(frozen=True)
class Plant:
    form: str  # "first order" or "integrating"
    gain: float  # K, or k' [1/h] for an integrator
    T: float  # [h]
    L: float  # [h]
    r2: float


def fit(t: np.ndarray, dy: np.ndarray, du: float) -> Plant:
    """Both forms on the response per unit step; the better fit wins.

    A first-order fit whose time constant is far beyond the window is an
    integrator the window cannot tell from one, and is taken as such.
    """
    y = dy / du
    span = float(t[-1])
    candidates = {
        "first order": (
            first_order,
            (y[-1] or 1e-6, span / 5, span / 50),
            ([-np.inf, 1e-9, 0.0], [np.inf, 10 * span, span]),
        ),
        "integrating": (
            integrating,
            ((y[-1] / span) or 1e-6, span / 10, span / 50),
            ([-np.inf, 1e-9, 0.0], [np.inf, 10 * span, span]),
        ),
    }
    fitted = {}
    total = float(np.sum((y - y.mean()) ** 2)) or 1e-30
    for form, (function, guess, bounds) in candidates.items():
        try:
            popt, _ = curve_fit(function, t, y, p0=guess, bounds=bounds, maxfev=20000)
        except (RuntimeError, ValueError):
            continue
        r2 = 1 - float(np.sum((y - function(t, *popt)) ** 2)) / total
        fitted[form] = Plant(form, float(popt[0]), float(popt[1]), float(popt[2]), r2)
    if not fitted:
        raise ValueError("neither process form fits the step response")
    first = fitted.get("first order")
    if first is not None and 2 * span < first.T and "integrating" in fitted:
        return fitted["integrating"]
    return max(fitted.values(), key=lambda plant: plant.r2)


# ------------------------------------------------------------------ SIMC --


@dataclass(frozen=True)
class Suggestion:
    KP: float
    KI: float  # [1/h]
    KD: float  # [h]
    tau_c: float  # [h]
    theta: float  # [h], the dead time the rule used: L + Δt/2
    plant: Plant


def simc(plant: Plant, dt: float, tau_c: float | None = None, *, error_sign: int = 1) -> Suggestion:
    """SIMC PI settings (Skogestad 2003) in the controller's units.

    First order:  Kc = T / (K (τc + θ)),  τI = min(T, 4 (τc + θ)).
    Integrating:  Kc = 1 / (k' (τc + θ)), τI = 4 (τc + θ); the lag of the
    integrator is added to θ, as the half rule does for a small second
    time constant.
    KP = Kc, KI = Kc / τI, KD = 0. A loop whose error is measurement -
    setpoint (`error_sign` -1, the liquid weight) needs Kc the other way round.
    """
    theta = plant.L + dt / 2 + FILTER_T
    if plant.form == "integrating":
        theta += plant.T
    tau_c = theta if tau_c is None else tau_c
    if plant.form == "first order":
        kc = plant.T / (plant.gain * (tau_c + theta))
        tau_i = min(plant.T, 4 * (tau_c + theta))
    else:
        kc = 1 / (plant.gain * (tau_c + theta))
        tau_i = 4 * (tau_c + theta)
    kc *= error_sign
    return Suggestion(KP=kc, KI=kc / tau_i, KD=0.0, tau_c=tau_c, theta=theta, plant=plant)


# ---------------------------------------------------------------- suggest --


@dataclass(frozen=True)
class Refusal:
    """No proposal, and why — the most useful answer the tool can give for a
    loop that cannot reach its setpoint (plan, K3)."""

    reason: str
    plant: Plant | None = None


def reachable(plant: Plant, response: StepResponse, setpoint: float, low: float, high: float):
    """Whether the setpoint lies within what the output can reach.

    Linear from the step: y at a stop ≈ y0 + K (stop - u0). An integrator
    reaches anything in the direction its output can move.
    """
    if plant.form == "integrating":
        return True
    ends = [response.y0 + plant.gain * (stop - response.u0) for stop in (low, high)]
    return min(ends) <= setpoint <= max(ends)


def suggest(
    state: SimulationState,
    model: OrganismModel,
    loop: TunableLoop,
    *,
    loops=(),
    tau_c: float | None = None,
) -> Suggestion | Refusal:
    if not loop.proposal:
        return Refusal(loop.note)
    acting, why = loop.acting(state.p, state.a)
    if not acting:
        return Refusal(f"The loop does not act: {why}.")
    response = step_test(state, model, loop, loops=loops)
    if np.max(np.abs(response.dy)) < MIN_ANSWER:
        return Refusal(
            "The output does not move the measurement at this operating point; "
            "there is nothing to tune against."
        )
    plant = fit(response.t, response.dy, response.du)
    if plant.r2 < MIN_FIT:
        # Overflow regions and kinks answer differently in the two
        # directions; the other one may be clean.
        low, high = loop.stops(dict(state.p))
        if low <= response.u0 - response.du <= high:
            other = step_test(
                state, model, loop, loops=loops, direction=-int(np.sign(response.du))
            )
            other_plant = fit(other.t, other.dy, other.du)
            if other_plant.r2 > plant.r2:
                response, plant = other, other_plant
    if plant.r2 < MIN_FIT:
        return Refusal(
            "The step response has neither form a tuning rule knows (first order with "
            f"dead time, integrator): the best fit explains {plant.r2:.0%} of it. "
            "Tune with the sliders and the forecast.",
            plant,
        )
    p = dict(state.p)
    setpoint = float(p[loop.setpoint]) / loop.error_scale(p)  # same scale as the response
    low, high = loop.stops(p)
    if (
        math.isfinite(low)
        and math.isfinite(high)
        and not reachable(plant, response, setpoint, low, high)
    ):
        return Refusal(
            "The setpoint is out of reach: over the whole range of its output the "
            "loop does not get there, and no gains change that. Change the setpoint "
            "or what feeds the process (aeration, feed).",
            plant,
        )
    suggestion = simc(plant, state.dt, tau_c, error_sign=loop.error_sign)
    if any(g.part == "P" and math.copysign(1, suggestion.KP) != g.sign for g in loop.gains):
        return Refusal(
            "The process answers the step the other way round than the loop's gains "
            "assume; a proposal would invert the controller.",
            plant,
        )
    return suggestion

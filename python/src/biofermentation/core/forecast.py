"""A copy of the running process, computed ahead (controller tuning, phase 1).

Plan: `Projektplan_Regleroptimierung.md`. Trying gains on the running process
shows their effect once and only forwards — the biomass has grown, the
integral has wound up, and the next setting is measured on another process.
The forecast copies the state and the phase automaton instead, computes the
copy ahead with the gains in question, and leaves the process alone. Two
forecasts from the same copy, one with the old gains and one with the new,
lie on top of each other.

Two rules carry the whole tool, and both are tests:

- **A forecast never writes into the real state.** `fork` is a deep copy;
  measured in phase 0, nothing is shared, and 3.5 ms copy a 12-hour run.
- **With unchanged gains the forecast is the real run, to the bit.** The
  copy is computed block by block exactly as `SimulationRunner._run_block`
  computes the process: start condition, stop, `speedfactor` steps, end
  condition, stop. If this failed, the tool would show what would not happen.

No Qt here: the forecast is numbers, and the window that shows them runs it in
a thread of its own.
"""

import copy
import math
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from ..organisms.base import OrganismModel
from .state import SimulationState

#: Above this share of the horizon at a stop, a loop cannot reach its setpoint
#: and no gain changes that (plan, K3). Pichia's stirrer at the shipped 20 %
#: sits at its minimum the whole time.
AT_STOP_LIMIT = 80.0


@dataclass(frozen=True)
class Watch:
    """What a forecast records of one loop and how it scores it.

    `output` reads the controller's output from the state after a step, in the
    controller's own normalised units — the stirrer as NSt/NStmax, aeration as
    air plus oxygen overflow — so that `low` and `high` are the stops it
    clamps to. It reads the state, not the series afterwards: the
    temperature master's output is cP_Part + cI_Part + thetaDJ_WP, and
    cP_Part is overwritten every step. `control/tuning.py` builds one of
    these per loop of the catalogue.
    """

    setpoint: str  # parameter in p
    measurement: str  # series in v
    output: Callable[[SimulationState], float]
    low: float = -math.inf
    high: float = math.inf
    #: Multiplies the measurement into the setpoint's unit: the liquid weight
    #: is set in kg and measured as a volume (VL · rhoL).
    scale: float = 1.0


@dataclass(frozen=True)
class Scenario:
    """What excites the loop during the forecast (plan, K6).

    "carry on" leaves the process to its own disturbances: growth, feed,
    phases. "setpoint step" moves the setpoint by `step` at the start, the
    classic step response; without it a loop sitting calmly on its setpoint
    shows every setting as the same flat line.
    """

    kind: str = "carry on"  # or "setpoint step"
    step: float = 0.0

    def __post_init__(self):
        if self.kind not in ("carry on", "setpoint step"):
            raise ValueError(f"unknown scenario {self.kind!r}")


CARRY_ON = Scenario()


@dataclass(frozen=True)
class Metrics:
    """The numbers the window puts side by side, old against new.

    No single one of them is "optimal": less deviation costs travel. The
    tool shows them all and the operator decides (plan, K6).
    """

    iae: float  # integrated absolute error [unit of the measurement · h]
    max_error: float  # largest |error| [unit]
    overshoot: float  # beyond the setpoint in the direction of a step [unit]; 0 without one
    settling_time: float | None  # [h] until |error| stays within the band; None if never
    travel: float  # summed |change| of the normalised output
    at_stop: float  # share of the steps at a stop [%]

    @property
    def at_a_stop(self) -> bool:
        """The loop cannot reach its setpoint; gains change nothing (K3)."""
        return self.at_stop > AT_STOP_LIMIT


@dataclass
class Forecast:
    t: np.ndarray  # [h], from the step the forecast starts at
    setpoint: np.ndarray  # per step — a phase may change it on the way
    measurement: np.ndarray
    output: np.ndarray  # normalised, see Watch
    metrics: Metrics
    stopped: bool = False  # a stop phase ended the forecast early
    state: SimulationState | None = field(default=None, repr=False)


def fork(state: SimulationState, automaton=None):
    """A copy of the process to compute ahead: state and automaton together.

    One deepcopy of both, so that the automaton's phase list stays the one
    the copied state's feed switches belong to.
    """
    return copy.deepcopy((state, automaton))


def run_blocks(
    state: SimulationState,
    model: OrganismModel,
    automaton,
    blocks: int,
    *,
    speedfactor: int = 1,
    on_step: Callable[[SimulationState], None] | None = None,
) -> bool:
    """Compute `blocks` timer ticks as `SimulationRunner._run_block` does.

    Returns True if a stop phase ended the run. `run_steps` differs in one
    place: it does not look for a stop between the start condition and the
    steps.
    """
    for _ in range(blocks):
        if automaton is not None:
            automaton.check_start(state)
            if automaton.stop_requested:
                return True
        for _ in range(speedfactor):
            model.calculate_step(state)
            if on_step is not None:
                on_step(state)
        if automaton is not None:
            automaton.check_end(state)
            if automaton.stop_requested:
                return True
    return False


def forecast(
    state: SimulationState,
    model: OrganismModel,
    automaton,
    hours: float,
    watch: Watch,
    *,
    gains: dict[str, float] | None = None,
    scenario: Scenario = CARRY_ON,
    speedfactor: int = 1,
    band: float | None = None,
) -> Forecast:
    """Compute a copy of the process `hours` ahead with `gains` written over p.

    `gains` may hold any parameter, an anti-windup flag as well as a gain.
    `band` is the tolerance for the settling time in the unit of the
    measurement; by default the larger of 5 % of the setpoint step and 2 %
    of the setpoint. Narrower, the process's own disturbances keep it out of
    the band (E. coli's pO2 moves by 0.2 points every few minutes).
    """
    twin, twin_automaton = fork(state, automaton)
    for name, value in (gains or {}).items():
        twin.p[name] = float(value)
    if scenario.kind == "setpoint step":
        twin.p[watch.setpoint] = float(twin.p[watch.setpoint]) + scenario.step

    start = twin.idx
    setpoints = [float(twin.p[watch.setpoint])]
    outputs = [float(watch.output(twin))]

    def record(s: SimulationState) -> None:
        setpoints.append(float(s.p[watch.setpoint]))
        outputs.append(float(watch.output(s)))

    steps = max(1, round(hours / twin.dt))
    blocks = math.ceil(steps / max(1, speedfactor))
    stopped = run_blocks(
        twin, model, twin_automaton, blocks, speedfactor=max(1, speedfactor), on_step=record
    )

    window = slice(start, twin.idx + 1)
    t = np.asarray(twin.v.t[window], float)
    t = t - t[0]
    measurement = np.asarray(twin.v[watch.measurement][window], float) * watch.scale
    setpoint = np.asarray(setpoints, float)
    output = np.asarray(outputs, float)
    if band is None:
        band = max(0.05 * abs(scenario.step), 0.02 * abs(setpoint[0])) or 1e-9
    result = metrics(
        t,
        measurement,
        setpoint,
        output,
        low=watch.low,
        high=watch.high,
        band=band,
        direction=math.copysign(1.0, scenario.step) if scenario.step else 0.0,
    )
    return Forecast(t, setpoint, measurement, output, result, stopped, twin)


def metrics(
    t: np.ndarray,
    measurement: np.ndarray,
    setpoint: np.ndarray,
    output: np.ndarray,
    *,
    low: float = -math.inf,
    high: float = math.inf,
    band: float,
    direction: float = 0.0,
) -> Metrics:
    """Score one loop over a forecast. All series share the time axis t [h].

    The first sample is where the forecast starts: it carries the state the
    copy was made from and is no setting's doing, so the error integrals and
    the settling time start there but the stops count from the first step.
    """
    error = measurement - setpoint
    dt = np.diff(t)
    # Trapezoids: the measurement moves within a step, the setpoint does not.
    iae = float(np.sum((np.abs(error[1:]) + np.abs(error[:-1])) / 2 * dt))
    overshoot = float(max(np.max(direction * error), 0.0)) if direction else 0.0

    outside = np.abs(error) > band
    if not outside.any():
        settling: float | None = 0.0
    elif outside[-1]:
        settling = None
    else:
        settling = float(t[np.flatnonzero(outside)[-1] + 1])

    span = high - low if math.isfinite(high - low) else 1.0
    tolerance = 1e-6 * span
    moved = output[1:]
    at_stop = float(np.mean((moved <= low + tolerance) | (moved >= high - tolerance)) * 100)
    return Metrics(
        iae=iae,
        max_error=float(np.max(np.abs(error))),
        overshoot=overshoot,
        settling_time=settling,
        travel=float(np.abs(np.diff(output)).sum()),
        at_stop=at_stop if len(moved) else 0.0,
    )

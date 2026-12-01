"""The loops the tuning tool can set, and how its sliders map to gains.

Plan: `Projektplan_Regleroptimierung.md`, phase 2. `organisms/shared.py`
already names every loop for the Controllers tab (`CONTROL_LOOPS`); this adds
what tuning needs on top, and only that:

- **when a loop acts** — not only its mode: the closed-loop feed is skipped
  while an exponential or pulse feed runs, or while pO2 drives the feed;
- **how the controller normalises** its error and its output. A tuning rule
  needs the process gain in exactly these units, or its proposal is off by
  orders of magnitude (plan, K7): the agitation controller divides the error
  by 99, gas mixing by 1 - xOAIR, the feed by a fifth of the reservoir
  concentration. Both are written here as the models write them, and a test
  holds them against the source;
- **the gains with a fixed sign** (plan, K4): the pO2-driven feed has
  negative gains on purpose — much pO2 means the culture may be fed more — and
  a slider sets the magnitude only;
- **the anti-windup switch** of the loop, where it has one.

No loop is rebuilt here. The tool sets numbers that exist.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from ..core.forecast import Watch
from ..core.state import SimulationState

# ------------------------------------------------------------------ gains --


@dataclass(frozen=True)
class Gain:
    """One gain of a loop: its parameter, its part and its fixed sign.

    `typical` is the magnitude a slider is built around when the gain stands
    at zero, which has no logarithm: the value of the shipped E. coli model
    (a test holds them to model_parameterTab). Phase 3's proposal replaces it.
    """

    name: str
    part: str  # "P", "I", "D"
    sign: int = 1
    typical: float = 1.0


# --------------------------------------------------------------- sliders --

#: Plan, D5: ± 3 decades around the value, in steps of 0.05 decades (≈ 12 %).
DECADES = 3.0
STEP = 0.05


@dataclass(frozen=True)
class LogScale:
    """A slider over the magnitude of a gain, log10, around a centre.

    Zero has no position: a part that is switched off is a box next to the
    slider, not its left end (plan, K4). The sign is not on the slider
    either; it stays what the catalogue says.
    """

    centre: float  # a magnitude, > 0
    decades: float = DECADES
    step: float = STEP

    def __post_init__(self):
        if not self.centre > 0 or not math.isfinite(self.centre):
            raise ValueError(f"a log slider needs a positive centre, got {self.centre!r}")

    @property
    def positions(self) -> int:
        """Number of steps from end to end (the slider runs 0 … positions)."""
        return round(2 * self.decades / self.step)

    @property
    def _bottom(self) -> float:
        return math.log10(self.centre) - self.decades

    def position(self, magnitude: float) -> int:
        """The slider position nearest to a magnitude, clamped to the ends."""
        if not magnitude > 0:
            raise ValueError("zero is 'off', not a slider position")
        raw = (math.log10(magnitude) - self._bottom) / self.step
        return min(max(round(raw), 0), self.positions)

    def magnitude(self, position: int) -> float:
        return 10 ** (self._bottom + position * self.step)


def slider_for(value: float, gain: Gain) -> LogScale:
    """The scale a gain's slider is built on: around its value, or its typical one."""
    return LogScale(abs(value) if value != 0 else gain.typical)


def value_at(scale: LogScale, position: int, gain: Gain, *, on: bool = True) -> float:
    """The parameter value for a slider position — with the gain's own sign."""
    if not on:
        return 0.0
    return gain.sign * scale.magnitude(position)


# ------------------------------------------------------------------ loops --


def _feed_switches_off(a) -> bool:
    return bool(a.get("switch_exp", False)) or bool(a.get("switch_pulse", False))


@dataclass(frozen=True)
class TunableLoop:
    """One loop of the catalogue. `{n}` in a name stands for the reservoir."""

    name: str  # as in CONTROL_LOOPS
    mode_parameter: str
    mode_value: int
    setpoint: str
    measurement: str
    unit: str
    #: The denominator of the normalised error, as both models write it, and
    #: its value. The text is what the source test looks for.
    error: str  # key in a
    #: The error before it is normalised, as both models compute it. Every
    #: loop takes setpoint - measurement except the liquid weight, which takes
    #: measurement - setpoint (`error_sign` -1) and weighs the volume
    #: (`measurement_factor` rhoL).
    error_formula: str
    error_source: str
    error_scale: Callable[[dict], float]
    #: The controller's output in its own units, from the state after a
    #: step, the source line that writes it, and its stops.
    output: Callable[[SimulationState], float]
    output_source: str
    stops: Callable[[dict], tuple[float, float]]
    gains: tuple[Gain, ...]
    anti_windup: str = ""  # flag in p, empty if the loop has none
    #: Further gains the window offers next to the loop's own (plan, D4).
    extra_gains: tuple[Gain, ...] = ()
    #: False where a tuning rule does not apply; `note` says why.
    proposal: bool = True
    note: str = ""
    error_sign: int = 1
    measurement_factor: str = ""  # parameter that turns the measurement into the setpoint's unit
    reservoir: int | None = field(default=None)

    def resolve(self, n: int) -> "TunableLoop":
        """The loop for reservoir n: every `{n}` filled in."""

        def fill(text: str) -> str:
            return text.replace("{n}", str(n))

        return replace(
            self,
            name=fill(self.name),
            setpoint=fill(self.setpoint),
            measurement=fill(self.measurement),
            error=fill(self.error),
            error_formula=fill(self.error_formula),
            gains=tuple(replace(g, name=fill(g.name)) for g in self.gains),
            reservoir=n,
        )

    def acting(self, p: dict, a: dict) -> tuple[bool, str]:
        """Whether the loop computes the output right now, and if not why.

        A loop that does not act is shown grey with this reason instead of
        sliders that would pretend to an effect (plan, K5). The tool never
        switches the mode itself: that would be another process.
        """
        if float(p.get(self.mode_parameter, -1)) != self.mode_value:
            return False, f"{self.mode_parameter} is not {self.mode_value}"
        if self.name.startswith("Feed R"):
            if float(p.get("f_feed", 0)) != 1:
                return False, "the feed is switched off (f_feed)"
            if self.reservoir is not None and int(p.get("R_feed", 0)) != self.reservoir:
                return False, f"the feed runs on reservoir {int(p.get('R_feed', 0))}"
            if _feed_switches_off(a):
                return False, "an exponential or pulse feed phase drives the pump"
            if float(p.get("Mode_pO2", 0)) == 4:
                return False, "pO2 drives the feed (Mode_pO2 = 4)"
        if self.name == "pO2 — feed" and _feed_switches_off(a):
            return False, "an exponential or pulse feed phase drives the pump"
        return True, ""

    def measured(self, p: dict) -> float:
        """The factor from the measurement series to the setpoint's unit."""
        return float(p[self.measurement_factor]) if self.measurement_factor else 1.0

    def watch(self, p: dict) -> Watch:
        low, high = self.stops(p)
        return Watch(self.setpoint, self.measurement, self.output, low, high, self.measured(p))


def _per_reservoir(*_):
    raise TypeError("a loop with {n} has to be resolved for a reservoir first: feed_loop(n)")


def _v(name: str) -> Callable[[SimulationState], float]:
    return lambda s: float(s.v[name][s.idx])


PO2_ERROR = "(100 - 1)"

CATALOGUE: tuple[TunableLoop, ...] = (
    TunableLoop(
        name="pH",
        mode_parameter="Mode_pH",
        mode_value=1,
        setpoint="pHw",
        measurement="pHL",
        unit="",
        error="ce_pH",
        error_formula="epH = p.pHw - v.pHL[prev]",
        error_source="(p.pHLmaxgr - p.pHLmingr)",
        error_scale=lambda p: p["pHLmaxgr"] - p["pHLmingr"],
        # Acid positive, alkali negative: the two pumps of the split range.
        output=lambda s: s.v.FT1[s.idx] / s.p.FT1max - s.v.FT2[s.idx] / s.p.FT2max,
        output_source="v.FT1[i] = yT1 / 100 * p.FT1max",
        stops=lambda p: (-1.0, 1.0),
        gains=(Gain("KP_pH", "P", typical=10000.0),),
        proposal=False,
        note=(
            "A P controller with a dead band of ±0.1 — in effect it switches. "
            "A tuning rule for continuous controllers does not apply."
        ),
    ),
    TunableLoop(
        name="Temperature",
        mode_parameter="Mode_temp",
        mode_value=1,
        setpoint="thetaLw",
        measurement="thetaL",
        unit="°C",
        error="ce",
        error_formula="e = p.thetaLw - v.thetaL[prev]",
        error_source="(p.thetaLmaxgr - p.thetaLmingr)",
        error_scale=lambda p: p["thetaLmaxgr"] - p["thetaLmingr"],
        # The master's output: the jacket temperature it asks the slave for.
        output=lambda s: s.a.cP_Part + s.a.cI_Part[s.idx] + s.p.thetaDJ_WP,
        output_source="wDJ = a.cP_Part + a.cI_Part[i] + p.thetaDJ_WP",
        stops=lambda p: (-math.inf, math.inf),
        gains=(Gain("KP_temp1", "P", typical=8.0), Gain("KI_temp1", "I", typical=0.1)),
        extra_gains=(
            Gain("KP_temp2c", "P", typical=10.0),
            Gain("KP_temp2h", "P", typical=0.01),
        ),
        note="A cascade: the master sets the jacket, the split-range slave holds it.",
    ),
    TunableLoop(
        name="pO2 — agitation",
        mode_parameter="Mode_pO2",
        mode_value=1,
        setpoint="pO2w",
        measurement="pO2",
        unit="%",
        error="ce_agi",
        error_formula="cEagi = p.pO2w - v.pO2[prev]",
        error_source=PO2_ERROR,
        error_scale=lambda p: 100 - 1,
        output=lambda s: s.v.NSt[s.idx] / s.p.NStmax,
        output_source="v.NSt[i] = yNSt * p.NStmax",
        stops=lambda p: (0.3, 1.0),
        gains=(
            Gain("KP_agi", "P", typical=1.0),
            Gain("KI_agi", "I", typical=60.0),
            Gain("KD_agi", "D", typical=0.002),
        ),
        anti_windup="f_awpO2",
    ),
    TunableLoop(
        name="pO2 — aeration",
        mode_parameter="Mode_pO2",
        mode_value=2,
        setpoint="pO2w",
        measurement="pO2",
        unit="%",
        error="ce_aeration",
        error_formula="cEaeration = p.pO2w - v.pO2[prev]",
        error_source=PO2_ERROR,
        error_scale=lambda p: 100 - 1,
        # Air up to its maximum, then oxygen on top: 0.3 … 2.
        output=lambda s: s.v.FnAIR[s.idx] / s.p.FnAIRmax + s.v.FnO2[s.idx] / s.p.FnO2max,
        output_source="v.FnAIR[i] = yaeration / 100 * p.FnAIRmax",
        stops=lambda p: (0.3, 2.0),
        gains=(
            Gain("KP_aeration", "P", typical=5.0),
            Gain("KI_aeration", "I", typical=500.0),
            Gain("KD_aeration", "D", typical=0.005),
        ),
        anti_windup="f_awpO2",
    ),
    TunableLoop(
        name="pO2 — gas mixing",
        mode_parameter="Mode_pO2",
        mode_value=3,
        setpoint="pO2w",
        measurement="pO2",
        unit="%",
        error="ce_gasmix",
        error_formula="cEgasmix = p.pO2w - v.pO2[prev]",
        error_source="(1 - p.xOAIR)",
        error_scale=lambda p: 1 - p["xOAIR"],
        output=_v("xOGin"),
        output_source="xOGinw = ygasmix / 100",
        stops=lambda p: (p["xOAIR"], 1.0),
        gains=(
            Gain("KP_gasmix", "P", typical=0.012),
            Gain("KI_gasmix", "I", typical=1.0),
            Gain("KD_gasmix", "D", typical=1e-5),
        ),
        anti_windup="f_awpO2",
    ),
    TunableLoop(
        name="pO2 — feed",
        mode_parameter="Mode_pO2",
        mode_value=4,
        setpoint="pO2w",
        measurement="pO2",
        unit="%",
        error="ce_feedpO2",
        error_formula="cEfeedpO2 = p.pO2w - v.pO2[prev]",
        error_source="(100 - 0)",
        error_scale=lambda p: 100 - 0,
        output=lambda s: s.v.FR1[s.idx] / s.p.FR1max,
        output_source="v.FR1[i] = a.yfeedpO2 / 100 * p.FR1max",
        stops=lambda p: (0.0, 1.0),
        # Negative on purpose: pO2 above its setpoint means the culture has
        # oxygen to spare and may be fed more.
        gains=(
            Gain("KP_feedpO2", "P", sign=-1, typical=2.0),
            Gain("KI_feedpO2", "I", sign=-1, typical=15.0),
            Gain("KD_feedpO2", "D", sign=-1, typical=0.009),
        ),
        anti_windup="f_awpO2",
    ),
    TunableLoop(
        name="Liquid weight",
        mode_parameter="Mode_harvest",
        mode_value=1,
        setpoint="LWw",
        measurement="VL",
        unit="kg",
        error="ce_LW",
        error_formula="cELW = v.VL[prev] * p.rhoL - p.LWw",
        error_source="(p.VLmax * p.rhoL - p.VLmin * p.rhoL)",
        error_scale=lambda p: p["VLmax"] * p["rhoL"] - p["VLmin"] * p["rhoL"],
        output=lambda s: s.v.FH[s.idx] / s.p.FHmax,
        output_source="v.FH[i] = yLW / 100 * p.FHmax",
        stops=lambda p: (0.0, 1.0),
        gains=(
            Gain("KP_LW", "P", typical=10.0),
            Gain("KI_LW", "I", typical=0.3),
            Gain("KD_LW", "D", typical=1.0),
        ),
        anti_windup="f_awLW",
        error_sign=-1,
        measurement_factor="rhoL",
    ),
    TunableLoop(
        name="Feed R{n}",
        mode_parameter="Mode_feed",
        mode_value=1,
        setpoint="cS{n}Lw",
        measurement="cS{n}L",
        unit="g/l",
        error="ce_feedR{n}",
        error_formula="cEfeedR = cSLw - cSL",
        # cSLwmax = cS{n}R{n} · 0.2, cSLwmin = 0.01 two lines above.
        error_source="(cSLwmax - cSLwmin)",
        error_scale=_per_reservoir,
        output=_per_reservoir,
        output_source='v[f"FR{n}"][i] = p[f"FR{n}max"] * yFR',
        stops=lambda p: (0.0, 1.0),
        gains=(
            Gain("KP_feedR{n}", "P", typical=15.0),
            Gain("KI_feedR{n}", "I", typical=500.0),
            Gain("KD_feedR{n}", "D", typical=0.02),
        ),
        anti_windup="f_awfeed",
        note="Strongly non-linear: a set of gains fits its operating point.",
    ),
)


def feed_loop(n: int) -> TunableLoop:
    """The closed-loop feed on reservoir n, with its scale and output filled in."""
    template = next(loop for loop in CATALOGUE if loop.name == "Feed R{n}")
    return replace(
        template.resolve(n),
        error_scale=lambda p: p[f"cS{n}R{n}"] * 0.2 - 0.01,
        output=lambda s: s.v[f"FR{n}"][s.idx] / s.p[f"FR{n}max"],
    )


def loops_for(reservoirs: int) -> list[TunableLoop]:
    """Every loop of an organism with this many reservoirs, `{n}` resolved."""
    loops = [loop for loop in CATALOGUE if "{n}" not in loop.name]
    loops += [feed_loop(n) for n in range(1, reservoirs + 1)]
    return loops


def acting_loops(p: dict, a: dict, reservoirs: int) -> list[TunableLoop]:
    """The loops that compute their output right now."""
    return [loop for loop in loops_for(reservoirs) if loop.acting(p, a)[0]]

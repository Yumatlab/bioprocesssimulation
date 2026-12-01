"""The tuning tool on the loops it was built for (plan, phase 6).

    python tools/tuning_cases.py            Pichia and E. coli at Δt = 2, 5, 10 s

What the window does, without the window: at an operating point, a step test
and SIMC's proposal (τc = θ), then the forecast of the next two hours with
the gains the process has against the proposal. "Fine tuning" is done the way
somebody would at the sliders, but reproducibly: τc = θ, 2θ, 4θ, and the
setting with the smallest integrated error whose output travel stays within
twice that of the current gains.

Scenarios as in tools/tune_pichia.py: Pichia is the late-stage model (the
one configuration where its methanol feed has work to do), with its pO2
setpoint at 60 % — at the shipped 20 % the stirrer sits at its minimum and
the tool says so. E. coli is project 716 with the pO2 gains of the model.
"""

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from biofermentation.control.identification import Refusal, suggest
from biofermentation.control.tuning import loops_for
from biofermentation.core.forecast import forecast
from biofermentation.core.runner import build_state, run_steps
from biofermentation.db import create_project, load_phases
from biofermentation.organisms import discover_organisms, get_organism
from biofermentation.resources import resource_root

PICHIA_LATE_STAGE = 2
ECOLI_PROJECT = 716
ECOLI_MODEL_GAINS = {
    "KP_agi": 1.0, "KI_agi": 60.0, "KD_agi": 0.002,
    "KP_aeration": 5.0, "KI_aeration": 500.0, "KD_aeration": 0.005,
    "KP_gasmix": 0.012, "KI_gasmix": 1.0, "KD_gasmix": 1e-5,
}  # fmt: skip

CASES = {
    "pichia_pastoris": [
        ("Temperature", {}),
        ("pO2 — agitation", {"pO2w": 60.0, "f_feed": 1.0, "Mode_feed": 1.0}),
        ("pO2 — agitation", {}),  # the shipped 20 %
        ("Feed R2", {"f_feed": 1.0, "Mode_feed": 1.0}),
    ],
    "escherichia_coli": [
        ("pO2 — agitation", {"Mode_pO2": 1.0}),
        ("pO2 — aeration", {"Mode_pO2": 2.0}),
        ("pO2 — gas mixing", {"Mode_pO2": 3.0, "pO2w": 50.0}),
        ("Temperature", {}),
    ],
}

HOURS_TO_OPERATING_POINT = {"pichia_pastoris": 1.0, "escherichia_coli": 1.5}
#: E. coli's glucose runs out about three hours in, and pO2 climbs to 97 %
#: whatever the controller does: an hour, from 1.5 h, stays in the batch.
FORECAST_HOURS = {"pichia_pastoris": 2.0, "escherichia_coli": 1.0}


def _pichia_parameters() -> dict:
    database = Path(tempfile.mkdtemp()) / "cases.db"
    shutil.copy(resource_root() / "SimulationAppDB_template.db", database)
    return dict(load_phases(database, create_project(database, "Cases", PICHIA_LATE_STAGE)).p)


def operating_point(organism: str, dt_s: float, extra: dict):
    if organism == "pichia_pastoris":
        p = _pichia_parameters()
    else:
        p = dict(load_phases(resource_root() / "SimulationAppDB_template.db", ECOLI_PROJECT).p)
        p |= ECOLI_MODEL_GAINS
    p |= {"f_Inoc": 1.0, "f_InocStart": 1.0, "deltatsec": float(dt_s)} | extra
    model = get_organism(organism)
    state = build_state(p, model, dt=dt_s / 3600)
    run_steps(state, model, round(HOURS_TO_OPERATING_POINT[organism] * 3600 / dt_s))
    return state, model


def gains_of(loop, suggestion) -> dict:
    parts = {"P": suggestion.KP, "I": suggestion.KI, "D": suggestion.KD}
    return {gain.name: parts[gain.part] for gain in loop.gains}


def rms(result) -> float:
    return float(np.sqrt(np.mean((result.measurement - result.setpoint) ** 2)))


def run_case(organism: str, name: str, extra: dict, dt_s: float) -> str:
    state, model = operating_point(organism, dt_s, extra)
    loops = loops_for(model.metadata.n_reservoirs)
    loop = next(entry for entry in loops if entry.name == name)
    acting, why = loop.acting(state.p, state.a)
    setpoint = f" at {extra['pO2w']:g} %" if "pO2w" in extra else ""
    label = f"| {organism.split('_')[0]} | {name}{setpoint} | {dt_s:.0f} s"
    if not acting:
        return f"{label} | not acting: {why} |||||"
    watch = loop.watch(dict(state.p))
    current = forecast(state, model, None, FORECAST_HOURS[organism], watch)
    tight = suggest(state, model, loop, loops=loops)
    if isinstance(tight, Refusal):
        reason = tight.reason.split(":")[0].split(";")[0]
        return (
            f"{label} | — | RMS {rms(current):.3g}, at stop {current.metrics.at_stop:.0f} % "
            f"| no proposal: {reason} |||"
        )
    tried = []
    for factor in (1, 2, 4):
        s = (
            tight
            if factor == 1
            else suggest(state, model, loop, loops=loops, tau_c=factor * tight.theta)
        )
        if isinstance(s, Refusal):
            continue
        result = forecast(
            state, model, None, FORECAST_HOURS[organism], watch, gains=gains_of(loop, s)
        )
        tried.append((factor, s, result))
    within = [
        entry
        for entry in tried
        if entry[2].metrics.travel <= 2 * max(current.metrics.travel, 1e-12)
    ] or tried
    factor, best, result = min(within, key=lambda entry: entry[2].metrics.iae)
    plant = tight.plant
    _, _, first = tried[0]
    gains = ", ".join(
        f"{g.name} {v:.3g}" for g, v in zip(loop.gains, gains_of(loop, best).values(), strict=True)
    )
    now = ", ".join(f"{state.p[g.name]:.3g}" for g in loop.gains)
    return (
        f"{label} | {plant.form[:5]} K {plant.gain:.3g}, T {plant.T * 3600:.0f} s, "
        f"L {plant.L * 3600:.0f} s, R² {plant.r2:.3f} "
        f"| now ({now}): RMS {rms(current):.3g}, travel {current.metrics.travel:.3g} "
        f"| τc=θ: RMS {rms(first):.3g}, travel {first.metrics.travel:.3g} "
        f"| τc={factor}θ ({gains}): RMS {rms(result):.3g}, travel {result.metrics.travel:.3g} "
        f"| {result.metrics.at_stop:.0f} % |"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dt", type=float, nargs="*", default=[2, 5, 10])
    args = parser.parse_args()
    discover_organisms()
    print("| organism | loop | Δt | process | current gains | proposal τc = θ | chosen | at stop |")
    print("|---|---|---|---|---|---|---|---|")
    for organism, cases in CASES.items():
        for name, extra in cases:
            for dt_s in args.dt:
                print(run_case(organism, name, extra, dt_s), flush=True)


if __name__ == "__main__":
    main()

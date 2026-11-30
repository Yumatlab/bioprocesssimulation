"""What a run needs beyond its stored series to go on where it stopped (F-12).

The database keeps parameters and time series. A step also reads `a`: the
integrators, filters and outputs of every controller, the time of
inoculation, flags — and MATLAB never stored any of it. A reopened project
therefore started every controller from zero: measured on project 716, the
agitation integrator went from 0.219 to 0, the stirrer from 469 to 1276 rpm.

`snapshot` takes all of it at the step that is saved, `restore` puts it back
onto the resumed state. With it a saved and reopened run computes the same
numbers as one that never stopped.

What is in a snapshot:

- every number, flag and text in `a`, except what belongs to the session
  rather than the run (`NOT_RUN_STATE`);
- of every controller series in `a` its last two values — Pichia's loops
  read idx - 2;
- the newest value of every series in `v`. On restore only those are used
  that the database did not bring back: variable_handlingTab leaves some
  series unstored (F-13), among them the ODE states xO2 and xCO2.

A snapshot belongs to one step and says which (`t`). It is applied only if
that is the step the resumed state ends on; otherwise it is ignored, and the
run resumes as before, with its controllers at zero.
"""

import math

import numpy as np

from .state import SimulationState

FORMAT = 1

#: Kept in `a` but not part of the run: the installation's anti-windup veto is
#: set by the control window from settings.yaml, the rest is bookkeeping about
#: the session itself.
NOT_RUN_STATE = frozenset(
    {
        "antiwindup_allowed",
        "carried_forward",
        "restarted_variables",
        "skipped_variables",
        "restored_state",
    }
)


def _plain(value):
    """A JSON-ready number, flag or text; None for anything else."""
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        return float(value)
    if isinstance(value, str):
        return value
    return None


def snapshot(state: SimulationState) -> dict:
    """The state of the run at its newest step, as plain data."""
    i = state.idx
    scalars, series = {}, {}
    for name, value in state.a.items():
        if name in NOT_RUN_STATE:
            continue
        if isinstance(value, np.ndarray):
            if value.ndim == 1 and value.size > i:
                series[name] = [float(value[i - 1]) if i > 0 else None, float(value[i])]
            continue
        plain = _plain(value)
        if plain is not None:
            scalars[name] = plain
    newest = {
        name: float(values[i])
        for name, values in state.v.items()
        if isinstance(values, np.ndarray) and values.size > i
    }
    return {
        "format": FORMAT,
        "step": i,
        "t": float(state.v.t[i]),
        "a": scalars,
        "a_series": series,
        "v": newest,
    }


def restore(state: SimulationState, saved: dict | None) -> bool:
    """Put a snapshot back onto a resumed state. True if it was applied.

    Not applied when it is of another format or of another step than the
    one the state ends on — a snapshot of step 900 on series that end at 600
    would hand the controllers a future they have not been through.
    """
    if not saved or saved.get("format") != FORMAT:
        return False
    i = state.idx
    t = state.v.get("t")
    if t is None or not math.isclose(float(t[i]), float(saved["t"]), rel_tol=0, abs_tol=1e-12):
        return False

    for name, value in saved["a"].items():
        state.a[name] = value
    for name, (before, newest) in saved["a_series"].items():
        values = state.a.get(name)
        if not isinstance(values, np.ndarray):
            state.aux_series(name, 0.0)
            values = state.a[name]
        values[i] = np.nan if newest is None else newest
        if i > 0 and before is not None:
            values[i - 1] = before
    for name, newest in saved["v"].items():
        values = state.v.get(name)
        if isinstance(values, np.ndarray) and values.size > i and np.isnan(values[i]):
            values[i] = newest
    return True

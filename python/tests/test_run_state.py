"""F-12: a saved and reopened run goes on as if it had never stopped.

The database keeps parameters and series; a step also reads the controller
states in `a`, which MATLAB never stored. Measured on project 716 (Δt 2 s,
one hour, save, reopen, one hour more) without them: the agitation
integrator 0.257 -> 0, the stirrer 1425 -> 450 rpm at the end, pO2 RMS of
the second hour 5.92 -> 9.06. With the run state of core/run_state.py the
second hour is identical to the digit.
"""

import shutil
import sqlite3
from pathlib import Path

import numpy as np
import pytest

from biofermentation.core.run_state import snapshot
from biofermentation.core.runner import load_project_state, run_steps
from biofermentation.db import delete_project, load_run_state, save_project
from biofermentation.db.models import VariableSeries
from biofermentation.organisms import discover_organisms

REPO_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_DB = REPO_ROOT / "src" / "biofermentation" / "resources" / "SimulationAppDB_template.db"
ORGANISMS = [("escherichia_coli", 716), ("pichia_pastoris", 519)]
DT = 2 / 3600


@pytest.fixture(scope="module", autouse=True)
def _registry():
    discover_organisms()


@pytest.fixture
def fresh_db(tmp_path):
    """The template with no stored run, so every project starts at step 0."""
    db = tmp_path / "SimulationAppDB.db"
    shutil.copy(TEMPLATE_DB, db)
    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("DELETE FROM timeTab")
    return db


def _started(db, project, steps):
    state, model = load_project_state(db, project, dt=DT)
    state.p["f_Inoc"] = 1.0
    state.p["f_InocStart"] = 1.0
    run_steps(state, model, steps)
    return state, model


def _save(db, project, state, *, with_state=True, every=1):
    trimmed = state.trimmed()
    save_project(
        db,
        project,
        p=dict(state.p),
        series=VariableSeries(t=trimmed["t"], v=trimmed, real_t=[""] * (state.idx + 1)),
        storage_interval=every,
        run_state=snapshot(state) if with_state else None,
    )


@pytest.mark.parametrize(("organism", "project"), ORGANISMS)
def test_a_reopened_run_goes_on_as_if_it_had_never_stopped(fresh_db, organism, project):
    state, model = _started(fresh_db, project, 600)
    saved = state.idx
    _save(fresh_db, project, state)

    resumed, again = load_project_state(fresh_db, project, dt=DT)
    assert resumed.a.restored_state is True
    assert resumed.a.restarted_variables == [], "the unstored ODE states came back too"
    run_steps(resumed, again, 600)
    run_steps(state, model, 600)

    ours, theirs = state.trimmed(), resumed.trimmed()
    for name in ours:
        assert np.array_equal(ours[name][saved:], theirs[name][saved:], equal_nan=True), name


def test_without_a_run_state_the_controllers_start_from_zero(fresh_db):
    """The counter-check, and what a project saved before 3.1.0 does."""
    state, _ = _started(fresh_db, 716, 1800)
    assert state.a.cI_agi > 0.2
    _save(fresh_db, 716, state, with_state=False)

    resumed, _ = load_project_state(fresh_db, 716, dt=DT)
    assert resumed.a.restored_state is False
    assert resumed.a.cI_agi == 0.0
    assert resumed.a.restarted_variables == [], "every series is stored since F-13"
    assert resumed.a.inoc_occ == 1, "the inoculation is still read from the biomass"


def test_a_run_state_of_another_step_is_not_applied(fresh_db):
    """Series that end at 300 do not take the controllers of step 600."""
    state, model = _started(fresh_db, 716, 300)
    _save(fresh_db, 716, state, with_state=False)
    run_steps(state, model, 300)
    save_project(fresh_db, 716, run_state=snapshot(state))  # no series: they end at 300

    resumed, _ = load_project_state(fresh_db, 716, dt=DT)
    assert resumed.idx == 300
    assert resumed.a.restored_state is False


def test_a_database_without_the_table_has_no_run_state(fresh_db):
    assert load_run_state(fresh_db, 716) is None


def test_saving_again_replaces_the_run_state(fresh_db):
    state, model = _started(fresh_db, 716, 100)
    _save(fresh_db, 716, state)
    run_steps(state, model, 100)
    _save(fresh_db, 716, state)
    with sqlite3.connect(fresh_db) as conn:
        rows = conn.execute("SELECT COUNT(*) FROM run_stateTab WHERE projectID = 716").fetchone()
    assert rows[0] == 1
    assert load_run_state(fresh_db, 716)["step"] == 200


def test_deleting_a_project_deletes_its_run_state(fresh_db):
    state, _ = _started(fresh_db, 716, 50)
    _save(fresh_db, 716, state)
    delete_project(fresh_db, 716)
    with sqlite3.connect(fresh_db) as conn:
        rows = conn.execute("SELECT COUNT(*) FROM run_stateTab").fetchone()
    assert rows[0] == 0


def test_a_thinned_save_still_restores_the_controllers(fresh_db):
    """Every tenth step stored: the last computed step is always among them."""
    state, _ = _started(fresh_db, 716, 605)
    _save(fresh_db, 716, state, every=10)
    resumed, _ = load_project_state(fresh_db, 716, dt=DT)
    assert resumed.a.restored_state is True
    assert resumed.a.cI_agi == state.a.cI_agi
    assert resumed.a.ce_agi[resumed.idx] == state.a.ce_agi[state.idx]

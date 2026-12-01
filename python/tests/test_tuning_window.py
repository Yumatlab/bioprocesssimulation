"""The controller tuning window (plan, phase 4)."""

import copy
import shutil
import threading
import time
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication

from biofermentation.control import PhaseAutomaton
from biofermentation.control.identification import Suggestion
from biofermentation.core.runner import build_state, load_project_state, run_steps
from biofermentation.core.simulation_runner import SimulationRunner
from biofermentation.db import load_phases
from biofermentation.gui.windows import ControlWindow
from biofermentation.gui.windows.tuning import GainRow, Scheduler, TuningWindow
from biofermentation.organisms import discover_organisms, get_organism

REPO_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_DB = REPO_ROOT / "src" / "biofermentation" / "resources" / "SimulationAppDB_template.db"
TUNED = {"KP_agi": 1.0, "KI_agi": 60.0, "KD_agi": 0.002}


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def runner(qapp):
    """E. coli 716 an hour and a half in, pO2 by agitation, a runner on it."""
    discover_organisms()
    p = dict(load_phases(TEMPLATE_DB, 716).p) | {"f_Inoc": 1.0, "f_InocStart": 1.0} | TUNED
    model = get_organism("escherichia_coli")
    state = build_state(p, model, dt=2 / 3600)
    run_steps(state, model, 2700)
    return SimulationRunner(model, state, interval_ms=1)


@pytest.fixture
def window(runner):
    tool = TuningWindow(runner, 1, "pO2 — agitation", threaded=False)
    tool.horizon_box.setCurrentIndex(0)  # 15 min: the tests need shape, not length
    yield tool
    tool.close()


def _row(tool, name) -> GainRow:
    return next(row for row in tool.rows if row.gain.name == name)


# --------------------------------------------------------------- compute --


def test_the_window_opens_on_a_forecast(window):
    old, new = window.last_forecasts
    assert len(old.t) == len(new.t) > 100
    assert window.metric_labels["iae"][0].text() != "—"


def test_moving_a_slider_recomputes_once_on_release(window):
    row = _row(window, "KP_agi")
    before = len(window.forecasts.started)
    row.slider.setSliderDown(True)
    for position in range(row.slider.value(), row.slider.value() + 10):
        row.slider.setValue(position)
    assert len(window.forecasts.started) == before, "nothing while dragging"
    assert row.number.text() != "", "the number follows the slider"
    row.slider.setSliderDown(False)  # emits sliderReleased
    assert len(window.forecasts.started) == before + 1


def test_a_keyboard_step_is_a_decision(window):
    row = _row(window, "KI_agi")
    before = len(window.forecasts.started)
    row.slider.setValue(row.slider.value() + 1)
    assert len(window.forecasts.started) == before + 1


def test_an_older_request_is_dropped_for_a_newer_one(qapp):
    """While one job runs, a newer request replaces the waiting one."""
    scheduler = Scheduler(threaded=True)
    release = threading.Event()
    delivered = []
    scheduler.done.connect(lambda request, result: delivered.append((request, result)))

    first = scheduler.submit(lambda: (release.wait(5), "first")[1])
    second = scheduler.submit(lambda: "second")
    third = scheduler.submit(lambda: "third")
    release.set()

    deadline = time.monotonic() + 5
    while not delivered and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.005)
    while scheduler.busy and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.005)
    qapp.processEvents()

    assert scheduler.started == [first, third], "the second never ran"
    assert delivered == [(third, "third")], "the first, overtaken, was dropped"
    assert second not in scheduler.started


def test_the_old_curve_and_the_new_curve_start_at_the_same_point(window):
    row = _row(window, "KP_agi")
    row.number.setText("3")
    row.number.editingFinished.emit()
    old, new = window.last_forecasts
    assert old.t[0] == new.t[0] == 0.0
    assert old.measurement[0] == new.measurement[0]
    assert old.output[0] == new.output[0]
    assert not np.array_equal(old.output, new.output), "and then they part"


def test_the_window_never_writes_into_the_process(window, runner):
    before = copy.deepcopy(runner.state)
    _row(window, "KP_agi").number.setText("4")
    _row(window, "KP_agi").number.editingFinished.emit()
    _row(window, "KD_agi").off.setChecked(True)
    window.anti_windup.setChecked(True)
    window.scenario_box.setCurrentIndex(1)
    window.request_suggestion()
    state = runner.state
    assert state.idx == before.idx
    assert dict(state.p) == dict(before.p)
    for name in state.v:
        assert np.array_equal(state.v[name], before.v[name], equal_nan=True), name


# ------------------------------------------------------------- gain rows --


def test_off_is_a_box_not_the_end_of_the_slider(window):
    row = _row(window, "KD_agi")
    row.off.setChecked(True)
    assert row.value() == 0.0 and not row.slider.isEnabled()
    assert window.candidate()["KD_agi"] == 0.0
    row.off.setChecked(False)
    assert row.value() == pytest.approx(0.002, rel=0.13)


def test_a_number_beyond_the_slider_re_centres_it(window):
    row = _row(window, "KP_agi")
    row.number.setText("50000")
    row.number.editingFinished.emit()
    assert row.value() == 50000.0
    assert row.scale.centre == 50000.0


def test_the_sign_stays_negative(runner):
    runner.state.p["Mode_pO2"] = 4.0
    tool = TuningWindow(runner, 1, "pO2 — feed", threaded=False)
    row = _row(tool, "KP_feedpO2")
    assert row.sign_label.text() == "\N{MINUS SIGN}"
    row.slider.setValue(row.slider.maximum())
    assert row.value() < 0
    tool.close()


# --------------------------------------------------------------- loops --


def test_an_inactive_loop_is_shown_grey_with_its_reason(window):
    window.set_loop("pO2 — aeration")  # 716 runs agitation
    assert window.state_label.property("acting") is False
    assert "Mode_pO2 is not 2" in window.state_label.text()
    assert not window.gain_box.isEnabled()
    assert not window.suggest_button.isEnabled()
    assert window.recompute() is None, "nothing to forecast"
    item = window.loop_box.model().item(window.loop_box.findData("pO2 — aeration"))
    assert "Mode_pO2 is not 2" in item.toolTip()


def test_ph_offers_its_gain_but_no_proposal(window):
    window.set_loop("pH")
    assert window.gain_box.isEnabled()
    assert not window.suggest_button.isEnabled()
    assert "dead band" in window.state_label.text()


# ------------------------------------------------------------- proposal --


def test_the_suggestion_fills_the_sliders(window):
    window.request_suggestion()
    suggestion = window.last_suggestion
    assert isinstance(suggestion, Suggestion)
    assert _row(window, "KP_agi").value() == pytest.approx(suggestion.KP, rel=0.13)
    assert _row(window, "KI_agi").value() == pytest.approx(suggestion.KI, rel=0.13)
    assert _row(window, "KD_agi").value() == 0.0
    assert "fit R²" in window.plant_label.text()


def test_a_refusal_says_why(qapp):
    """Pichia at 20 %: the slowest stirrer already gives more oxygen."""
    discover_organisms()
    p = dict(load_phases(TEMPLATE_DB, 519).p) | {
        "f_Inoc": 1.0,
        "f_InocStart": 1.0,
        "Mode_pO2": 1.0,
    }
    model = get_organism("pichia_pastoris")
    state = build_state(p, model, dt=2 / 3600)
    run_steps(state, model, 1800)
    tool = TuningWindow(SimulationRunner(model, state, interval_ms=1), 2, threaded=False)
    tool.set_loop("pO2 — agitation")
    tool.request_suggestion()
    assert "out of reach" in tool.plant_label.text()
    assert "with either setting" in tool.hint_label.text()
    tool.close()


def test_reset_brings_back_the_process_values(window, runner):
    row = _row(window, "KP_agi")
    row.number.setText("7")
    row.number.editingFinished.emit()
    window.reset()
    assert _row(window, "KP_agi").value() == runner.state.p.KP_agi


# --------------------------------------------------- the control window --


@pytest.fixture
def control(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(TuningWindow, "THREADED", False)
    db = tmp_path / "SimulationAppDB.db"
    shutil.copy(TEMPLATE_DB, db)
    discover_organisms()
    setup = load_phases(db, 716)
    state, organism = load_project_state(db, 716, dt=2 / 3600)
    runner = SimulationRunner(
        organism, state, phases=PhaseAutomaton.from_setup(setup), interval_ms=1
    )
    window = ControlWindow(setup, runner, db)
    yield window
    window.close()


def test_the_tune_button_opens_the_tool_on_its_loop(control):
    panel = next(p for p in control.controller_view.panels if p.loop.name == "Temperature")
    panel.tune_button.click()
    tool = control.tuning_window
    assert tool is not None and tool.loop.name == "Temperature"
    # A second button brings the same window to the other loop.
    other = next(p for p in control.controller_view.panels if p.loop.name == "pH")
    other.tune_button.click()
    assert control.tuning_window is tool and tool.loop.name == "pH"


def test_the_settings_menu_has_the_tool(control):
    from PySide6.QtGui import QAction

    action = next(a for a in control.findChildren(QAction) if a.text() == "Tune controllers…")
    action.trigger()
    assert control.tuning_window is not None


# ------------------------------------------------- phase 5: taking it over --


def test_applying_is_the_same_as_setting_the_gains_by_hand(qapp, tmp_path, monkeypatch):
    """Two windows on the same project: one applies the tool's setting, the other
    sets the same gains through the ordinary path. Both then run alike, to the bit."""
    monkeypatch.setattr(TuningWindow, "THREADED", False)
    runs = []
    for how in ("tool", "by hand"):
        db = tmp_path / how / "SimulationAppDB.db"
        db.parent.mkdir()
        shutil.copy(TEMPLATE_DB, db)
        discover_organisms()
        setup = load_phases(db, 716)
        state, organism = load_project_state(db, 716, dt=2 / 3600)
        state.p.update({"f_Inoc": 1.0, "f_InocStart": 1.0})
        runner = SimulationRunner(
            organism, state, phases=PhaseAutomaton.from_setup(setup), interval_ms=1
        )
        control = ControlWindow(setup, runner, db)
        run_steps(state, organism, 900)
        values = {"KP_agi": 0.5, "KI_agi": 100.0, "KD_agi": 0.0, "f_awpO2": 1.0}
        if how == "tool":
            tool = control.open_tuning("pO2 — agitation")
            for name, value in values.items():
                if name.startswith("K"):
                    row = _row(tool, name)
                    row.set_value(value)
            tool.anti_windup.setChecked(True)
            assert tool.candidate() == values
            tool.apply_button.click()
        else:
            for name, value in values.items():
                control._set_parameter(name, value)
        run_steps(state, organism, 900)
        runs.append(state.trimmed())
        control.close()
    tool_run, hand_run = runs
    for name in tool_run:
        assert np.array_equal(tool_run[name], hand_run[name], equal_nan=True), name


def test_applying_is_logged_as_a_parameter_change(control):
    from biofermentation.gui.widgets.log_view import OPERATION_EVENT, PARAMETER_EVENT

    tool = control.open_tuning("pO2 — agitation")
    _row(tool, "KP_agi").set_value(0.25)
    tool.apply_button.click()
    assert control.runner.state.p.KP_agi == 0.25
    entries = control.log_view.entries
    assert any(
        e.event_type == PARAMETER_EVENT and "KP_agi" in e.message and "0.25" in e.message
        for e in entries
    )
    assert any(e.event_type == OPERATION_EVENT and "tuning applied" in e.message for e in entries)
    # Unchanged gains are not written, and so not logged.
    assert not any("KI_agi" in e.message for e in entries if e.event_type == PARAMETER_EVENT)
    # The sliders now stand where the process does.
    assert _row(tool, "KP_agi").value() == 0.25


def test_storing_as_model_default_reaches_new_projects_not_old_ones(control, monkeypatch):
    from biofermentation.db import create_project

    asked = []
    monkeypatch.setattr(
        control, "_ask_store_model_default", lambda loop, values: asked.append(values) or True
    )
    before = dict(control.runner.state.p)
    tool = control.open_tuning("pO2 — agitation")
    _row(tool, "KP_agi").set_value(0.3)
    tool.store_button.click()

    assert asked and asked[0]["KP_agi"] == pytest.approx(0.3)
    assert dict(control.runner.state.p) == before, "the running project is untouched"
    assert load_phases(control.db_path, 716).p["KP_agi"] == before["KP_agi"], "its stored copy too"
    new = create_project(control.db_path, "After tuning", control.setup.info.modelID)
    assert load_phases(control.db_path, new).p["KP_agi"] == pytest.approx(0.3)


def test_storing_asks_first_and_does_nothing_on_no(control, monkeypatch):
    from biofermentation.db import create_project

    monkeypatch.setattr(control, "_ask_store_model_default", lambda loop, values: False)
    tool = control.open_tuning("pO2 — agitation")
    _row(tool, "KP_agi").set_value(0.3)
    tool.store_button.click()
    new = create_project(control.db_path, "Unchanged", control.setup.info.modelID)
    assert load_phases(control.db_path, new).p["KP_agi"] != pytest.approx(0.3)


def test_an_inactive_loop_cannot_be_applied(control):
    tool = control.open_tuning("pO2 — aeration")
    assert not tool.apply_button.isEnabled() and not tool.store_button.isEnabled()


# ------------------------------------------------------------- the switch --


def test_the_tuning_switch_is_on_by_default_and_survives_the_file(tmp_path):
    from biofermentation.gui.settings import Settings, load_settings, save_settings

    assert Settings().controller_tuning is True
    path = tmp_path / "settings.yaml"
    save_settings(Settings(controller_tuning=False), path)
    settings, problem = load_settings(path)
    assert problem == "" and settings.controller_tuning is False
    assert "controller_tuning" in path.read_text(encoding="utf-8")


def test_the_settings_dialog_carries_the_tuning_switch(qapp, tmp_path):
    from biofermentation.gui.dialogs.settings import SettingsDialog

    dialog = SettingsDialog(path=tmp_path / "settings.yaml")
    assert dialog.tuning_box.isChecked()
    dialog.tuning_box.setChecked(False)
    assert dialog.settings().controller_tuning is False


def test_switched_off_there_is_no_way_to_the_tool(qapp, tmp_path, monkeypatch):
    from biofermentation.gui.settings import Settings
    from biofermentation.gui.windows import control_app

    monkeypatch.setattr(
        control_app, "load_settings", lambda: (Settings(controller_tuning=False), "")
    )
    db = tmp_path / "SimulationAppDB.db"
    shutil.copy(TEMPLATE_DB, db)
    discover_organisms()
    setup = load_phases(db, 716)
    state, organism = load_project_state(db, 716, dt=2 / 3600)
    window = ControlWindow(setup, SimulationRunner(organism, state, interval_ms=1), db)
    assert "Tune controllers…" not in window.actions_by_name
    assert all(panel.tune_button.isHidden() for panel in window.controller_view.panels)
    assert window.open_tuning("pO2 — agitation") is None
    assert window.tuning_window is None
    window.close()


def test_a_stop_reached_only_with_the_sliders_is_called_too_strong():
    """Not 'out of reach': the current gains never touch a stop."""
    from biofermentation.core.forecast import Metrics
    from biofermentation.gui.windows.tuning import at_stop_hints

    calm = Metrics(0.1, 0.5, 0.0, 0.1, 0.02, 0.0)
    banging = Metrics(0.2, 1.0, 0.0, None, 2.0, 100.0)
    assert "too strong" in at_stop_hints(calm, banging)[0]
    assert "either setting" in at_stop_hints(banging, banging)[0]
    assert at_stop_hints(calm, calm) == []


def test_overshoot_and_settling_belong_to_a_step(window):
    window.scenario_box.setCurrentIndex(0)
    assert window.metric_labels["settling_time"][0].text() == "—"
    window.scenario_box.setCurrentIndex(1)
    assert window.metric_labels["settling_time"][0].text() != "—"

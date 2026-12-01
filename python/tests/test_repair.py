"""Data repair of the damage the MATLAB create and delete paths left.

Not schema repair — that is migrate_schema.sql. These are rows that a
half-finished transaction left in a state the application cannot use.
"""

import shutil
import sqlite3
from pathlib import Path

import pytest

from biofermentation.db.repair import (
    find_broken_projects,
    find_corrupted_project_parameters,
    find_duplicate_model_defaults,
    repair,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_DB = REPO_ROOT / "src" / "biofermentation" / "resources" / "SimulationAppDB_template.db"

# Projects whose parameters are missing entirely, plus 732 with 42 of 250.
BROKEN = {707, 708, 709, 711, 712, 714, 715, 732, 733}
# Projects that are complete and must survive any repair.
INTACT = {519, 520, 716, 725, 727}


#: The three parameters the strays sat on, with the parameter whose value and
#: description they carried and the value the project should have had.
STRAYS = (
    ("yXpOgr", "kS2tox", "Methanol toxicity concentration [5%v/v]", 40.0, 1.773),
    ("yCpO", "kappatox", "Slope of toxicity turn on function", 15.0, 1.375),
    ("qOpXm", "qXpXtox", "Methanol death rate", 0.5, 0.0117),
)


@pytest.fixture
def db_copy(tmp_path: Path) -> Path:
    """A copy of the template with the parameter damage put back.

    The template carried it until it was repaired. A test that relies on a
    fixture being broken stops testing anything the moment the fixture is
    fixed, so the damage is made here instead — from the description of it in
    the module docstring of db/repair.py, not from whatever happens to be in
    the file.
    """
    target = tmp_path / "SimulationAppDB.db"
    shutil.copy(TEMPLATE_DB, target)

    with sqlite3.connect(target) as conn:
        pichia = conn.execute(
            "SELECT organismID FROM organismTab WHERE name = 'Pichia pastoris'"
        ).fetchone()[0]
        for name, _, description, value, _ in STRAYS:
            parameter = conn.execute(
                "SELECT parameterID FROM parameterTab WHERE name = ?", (name,)
            ).fetchone()[0]
            # The misfiled second row, as MATLAB left it.
            conn.execute(
                "INSERT INTO default_modelTab (organismID, parameterID, value, description) "
                "VALUES (?, ?, ?, ?)",
                (pichia, parameter, value, description),
            )
            # And the value it carried into the projects created from it.
            conn.execute(
                """
                UPDATE project_parameterTab SET value = ?
                 WHERE parameterID = ?
                   AND projectID IN (SELECT projectID FROM projectTab WHERE organismID = ?)
                """,
                (value, parameter, pichia),
            )
    return target


def test_the_fixture_really_is_damaged(db_copy: Path):
    """Otherwise every test below would pass against a clean database."""
    assert len(find_duplicate_model_defaults(db_copy)) == len(STRAYS)
    assert find_corrupted_project_parameters(db_copy)


def _count(db_path: Path, sql: str, params: tuple = ()) -> int:
    with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as conn:
        return conn.execute(sql, params).fetchone()[0]


def test_the_half_written_projects_are_found(db_copy: Path):
    found = {row["projectID"] for row in find_broken_projects(db_copy)}
    assert found == BROKEN


def test_project_732_is_the_interrupted_write(db_copy: Path):
    """42 rows, contiguous, ending on the highest id ever assigned.

    MATLAB was writing 250 of them. The expectation is 253 today because
    `tmax` has since been dropped and the four anti-windup switches added —
    the 42 that were written are history and do not change, what they are
    measured against does.

    The contiguity is the evidence, which is why `add_flags` leaves the nine
    half-created projects alone: four rows with today's ids appended here
    would put a gap in the one record of what the MATLAB path did.
    """
    row = next(r for r in find_broken_projects(db_copy) if r["projectID"] == 732)
    assert (row["parameters"], row["expected"]) == (42, 254)  # without f_FR1 (F-09)

    with sqlite3.connect(f"file:{db_copy}?mode=ro", uri=True) as conn:
        lo, hi, n = conn.execute(
            "SELECT MIN(project_parameterID), MAX(project_parameterID), COUNT(*) "
            "FROM project_parameterTab WHERE projectID = 732"
        ).fetchone()
        intruders = conn.execute(
            "SELECT COUNT(*) FROM project_parameterTab "
            "WHERE projectID != 732 AND project_parameterID BETWEEN ? AND ?",
            (lo, hi),
        ).fetchone()[0]
    assert hi - lo + 1 == n, "an interrupted write leaves no gaps"
    # Not "nothing was written afterwards" — this application writes to that
    # table too, and `add_flags` already has. What cannot change is that these
    # 42 rows are one unbroken run belonging to one project: a write that was
    # cut off partway, with nothing of anyone else's between its first row and
    # its last.
    assert intruders == 0, "the interrupted write is one unbroken block"


def test_the_stray_defaults_are_found(db_copy: Path):
    strays = find_duplicate_model_defaults(db_copy)
    assert {row["name"] for row in strays} == {"yXpOgr", "yCpO", "qOpXm"}
    # Each stray carries the value of the parameter its description names.
    with sqlite3.connect(f"file:{db_copy}?mode=ro", uri=True) as conn:
        for row in strays:
            owner = conn.execute(
                "SELECT d.value FROM default_modelTab d JOIN parameterTab p "
                "USING (parameterID) WHERE p.name = ? AND d.organismID = ?",
                (row["belongs_to"], row["organismID"]),
            ).fetchone()[0]
            assert row["value"] == owner, f"{row['name']} holds {row['belongs_to']}'s value"


def test_corrupted_project_values_are_found(db_copy: Path):
    found = find_corrupted_project_parameters(db_copy)
    assert {row["projectID"] for row in found} == {519, 520}
    assert {row["name"] for row in found} == {"yXpOgr", "yCpO", "qOpXm"}


def test_a_dry_run_changes_nothing(db_copy: Path):
    before = _count(db_copy, "SELECT COUNT(*) FROM projectTab")
    report = repair(db_copy, dry_run=True)
    assert report["applied"] is False
    assert _count(db_copy, "SELECT COUNT(*) FROM projectTab") == before


def test_a_broken_project_is_only_removed_when_asked_for(db_copy: Path):
    """It is unopenable, but it is also the only record of what the MATLAB
    create path did."""
    before = _count(db_copy, "SELECT COUNT(*) FROM projectTab")
    report = repair(db_copy, dry_run=False)

    assert report["broken_projects"], "the fixture proves nothing otherwise"
    assert report["removed_projects"] is False
    assert _count(db_copy, "SELECT COUNT(*) FROM projectTab") == before


def test_repair_removes_only_the_unusable_projects(db_copy: Path):
    repair(db_copy, dry_run=False, remove_broken_projects=True)
    with sqlite3.connect(f"file:{db_copy}?mode=ro", uri=True) as conn:
        remaining = {row[0] for row in conn.execute("SELECT projectID FROM projectTab")}
    assert remaining == INTACT


def test_repair_cascades_instead_of_deleting_by_hand(db_copy: Path):
    """The defect being repaired was a manual cascade with foreign keys off."""
    assert _count(db_copy, "SELECT COUNT(*) FROM project_parameterTab WHERE projectID = 732") == 42
    repair(db_copy, dry_run=False, remove_broken_projects=True)
    assert _count(db_copy, "SELECT COUNT(*) FROM project_parameterTab WHERE projectID = 732") == 0


def test_repair_restores_the_three_parameter_values(db_copy: Path):
    repair(db_copy, dry_run=False)
    with sqlite3.connect(f"file:{db_copy}?mode=ro", uri=True) as conn:
        values = dict(
            conn.execute(
                "SELECT p.name, pp.value FROM project_parameterTab pp "
                "JOIN parameterTab p USING (parameterID) "
                "WHERE pp.projectID = 519 AND p.name IN ('yXpOgr','yCpO','qOpXm')"
            )
        )
    assert values == pytest.approx({"yXpOgr": 1.773, "yCpO": 1.375, "qOpXm": 0.0117})


def test_operator_settings_are_left_alone(db_copy: Path):
    """Only the three known names are touched; NStw is somebody's decision."""
    before = _count(
        db_copy,
        "SELECT pp.value FROM project_parameterTab pp JOIN parameterTab p "
        "USING (parameterID) WHERE pp.projectID = 519 AND p.name = 'NStw'",
    )
    repair(db_copy, dry_run=False)
    after = _count(
        db_copy,
        "SELECT pp.value FROM project_parameterTab pp JOIN parameterTab p "
        "USING (parameterID) WHERE pp.projectID = 519 AND p.name = 'NStw'",
    )
    assert before == after == 1000


def test_a_repaired_database_is_clean_and_stays_clean(db_copy: Path):
    repair(db_copy, dry_run=False, remove_broken_projects=True)

    with sqlite3.connect(f"file:{db_copy}?mode=ro", uri=True) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert list(conn.execute("PRAGMA foreign_key_check")) == []
        assert conn.execute("PRAGMA freelist_count").fetchone()[0] == 0

    second = repair(db_copy, dry_run=True)
    assert second["broken_projects"] == []
    assert second["stray_defaults"] == []
    assert second["corrupted_parameters"] == []


def test_the_repaired_database_still_runs_both_models(db_copy: Path):
    from biofermentation.core.runner import run_simulation
    from biofermentation.db import load_phases

    repair(db_copy, dry_run=False)
    for project, organism in ((716, "escherichia_coli"), (519, "pichia_pastoris")):
        p = dict(load_phases(db_copy, project).p) | {"f_Inoc": 1.0, "f_InocStart": 1.0}
        state = run_simulation(organism, p, 20)
        assert state.idx == 20
        assert state.v.cXL[20] > 0


# ------------------------------------------------- parameters nobody reads --


def test_the_template_carries_no_parameter_nothing_reads():
    """tmax is gone from the shipped database; the list is empty from here on."""
    from biofermentation.db.repair import find_dead_parameters

    assert find_dead_parameters(TEMPLATE_DB) == []


def test_a_dead_parameter_is_removed_everywhere_it_sat(tmp_path):
    """Put it back the way the template carried it, then take it out again."""
    import sqlite3

    from biofermentation.db.repair import find_dead_parameters, remove_dead_parameters

    target = tmp_path / "SimulationAppDB.db"
    shutil.copy(TEMPLATE_DB, target)
    with sqlite3.connect(target) as conn:
        conn.execute(
            "INSERT INTO parameterTab (parameterID, categoryID, name, tex, unit, tex_unit, "
            "type, internal_order, external_order) VALUES (231, 15, 'tmax', 't_{max}', 'h', "
            "'h', 'editfield', 3, 1503)"
        )
        conn.execute(
            "INSERT INTO default_modelTab (organismID, parameterID, value, description) "
            "VALUES (1, 231, 5.0, 'Time limit for cultivation')"
        )
        conn.execute(
            "INSERT INTO project_parameterTab (projectID, parameterID, value) "
            "VALUES (716, 231, 5.0)"
        )

    assert find_dead_parameters(target)[0]["name"] == "tmax"
    report = remove_dead_parameters(target, dry_run=False)
    assert report["rows"] == 3
    assert find_dead_parameters(target) == []

    # And again: a parameter that is already gone is not an error.
    assert remove_dead_parameters(target, dry_run=False)["rows"] == 0


def test_a_dry_run_removes_nothing(tmp_path):
    import sqlite3

    from biofermentation.db.repair import remove_dead_parameters

    target = tmp_path / "SimulationAppDB.db"
    shutil.copy(TEMPLATE_DB, target)
    with sqlite3.connect(target) as conn:
        conn.execute(
            "INSERT INTO parameterTab (parameterID, categoryID, name) VALUES (231, 15, 'tmax')"
        )
    report = remove_dead_parameters(target)
    assert report["applied"] is False
    assert report["parameters"][0]["name"] == "tmax"
    with sqlite3.connect(target) as conn:
        assert (
            conn.execute("SELECT COUNT(*) FROM parameterTab WHERE name = 'tmax'").fetchone()[0] == 1
        )


def test_the_reference_run_keeps_its_record_of_tmax():
    """The reference CSVs are what the MATLAB run had, not what this database
    should have. They are evidence and stay as they are — the comparison
    builds its state from them and never asks the database."""
    reference = REPO_ROOT / "tests" / "reference_data" / "ecoli_reference_p.csv"
    assert "tmax" in reference.read_text(encoding="utf-8")


def test_the_pichia_feed_gains_are_no_longer_the_oxygen_controller_s(db_copy: Path):
    """The three stored values were, digit for digit, the pO2 feed gains.

    Negative is right there — a high pO2 means the culture can take more
    substrate — and wrong on a substrate loop, whose error is
    `cS2Lw - cS2L`: too little methanol then gives a negative output and a
    pump that stays shut. Measured before the correction: the pump at its stop
    for 100 % of an eight-hour run.
    """
    from biofermentation.db.connection import get_connection
    from biofermentation.db.repair import PICHIA_FEED_GAINS, correct_pichia_feed_gains

    # The template ships corrected, so the fixture is turned back first.
    with get_connection(db_copy) as conn:
        for name, (shipped, _measured) in PICHIA_FEED_GAINS.items():
            conn.execute(
                "UPDATE default_modelTab SET value = ? WHERE parameterID = "
                "(SELECT parameterID FROM parameterTab WHERE name = ?)",
                (shipped, name),
            )

    found = correct_pichia_feed_gains(db_copy)
    assert set(found["changed"]) == set(PICHIA_FEED_GAINS)
    assert found["rows"] == 0, "a dry run writes nothing"

    applied = correct_pichia_feed_gains(db_copy, dry_run=False)
    assert applied["rows"] > 0
    assert correct_pichia_feed_gains(db_copy, dry_run=False)["changed"] == {}, "idempotent"

    with get_connection(db_copy, readonly=True) as conn:
        values = {
            row["name"]: row["value"]
            for row in conn.execute(
                "SELECT p.name, d.value FROM default_modelTab d "
                "JOIN parameterTab p ON p.parameterID = d.parameterID "
                "WHERE p.name LIKE '%_feedR2'"
            )
        }
    assert values == {name: measured for name, (_, measured) in PICHIA_FEED_GAINS.items()}


def test_a_tuned_gain_of_somebody_else_is_left_alone(db_copy: Path):
    """Only a value still standing at the shipped number is replaced."""
    from biofermentation.db.connection import get_connection
    from biofermentation.db.repair import correct_pichia_feed_gains

    def kp(table: str) -> list[float]:
        with get_connection(db_copy, readonly=True) as conn:
            return [
                row[0]
                for row in conn.execute(
                    f"SELECT value FROM {table} WHERE parameterID = "
                    "(SELECT parameterID FROM parameterTab WHERE name = 'KP_feedR2')"
                )
            ]

    with get_connection(db_copy) as conn:
        for table in ("default_modelTab", "model_parameterTab", "project_parameterTab"):
            conn.execute(
                f"UPDATE {table} SET value = -0.5 WHERE parameterID = "
                "(SELECT parameterID FROM parameterTab WHERE name = 'KP_feedR2')",
            )
    found = correct_pichia_feed_gains(db_copy, dry_run=False)
    # Checked on the values themselves, not on the report: since the projects
    # are corrected too, KP_feedR2 may well be listed for another row.
    assert "KP_feedR2" not in found["changed"]
    for table in ("default_modelTab", "model_parameterTab", "project_parameterTab"):
        assert set(kp(table)) == {-0.5}, table


def _feed_gains(db: Path, table: str, column: str) -> dict:
    from biofermentation.db.connection import get_connection

    with get_connection(db, readonly=True) as conn:
        rows = conn.execute(
            f"SELECT t.{column}, p.name, t.value FROM {table} t "
            "JOIN parameterTab p ON p.parameterID = t.parameterID "
            "WHERE p.name IN ('KP_feedR2', 'KI_feedR2', 'KD_feedR2')"
        ).fetchall()
    found: dict = {}
    for owner, name, value in rows:
        found.setdefault(owner, {})[name] = value
    return found


def _as_shipped(db: Path, *tables: str) -> None:
    """Put the inverted gains back where the shipped data had them.

    The template is corrected since 18.11.2026 (FEHLER.md, F-01); these tests
    are about what the correction does to a database that is not.
    """
    from biofermentation.db.connection import get_connection
    from biofermentation.db.repair import PICHIA_FEED_GAINS

    with get_connection(db) as conn:
        for table in tables:
            for name, (shipped, _) in PICHIA_FEED_GAINS.items():
                owners = {
                    "project_parameterTab": "projectID IN (519, 520)",
                    "model_parameterTab": "modelID IN (SELECT m.modelID FROM modelTab m "
                    "JOIN organismTab o ON o.organismID = m.organismID "
                    "WHERE o.name LIKE 'Pichia%')",
                    "default_modelTab": "organismID IN (SELECT organismID FROM organismTab "
                    "WHERE name LIKE 'Pichia%')",
                }[table]
                conn.execute(
                    f"UPDATE {table} SET value = ? WHERE parameterID = "
                    f"(SELECT parameterID FROM parameterTab WHERE name = ?) AND {owners}",
                    (shipped, name),
                )


def test_projects_without_a_recording_are_corrected_too(db_copy: Path):
    """519 and 520 shipped with -2/-15/-0.009 and have no stored series."""
    from biofermentation.db.repair import PICHIA_FEED_GAINS, correct_pichia_feed_gains

    _as_shipped(db_copy, "project_parameterTab")
    wrong = {name: shipped for name, (shipped, _) in PICHIA_FEED_GAINS.items()}
    right = {name: measured for name, (_, measured) in PICHIA_FEED_GAINS.items()}
    projects = _feed_gains(db_copy, "project_parameterTab", "projectID")
    assert projects[519] == projects[520] == wrong

    found = correct_pichia_feed_gains(db_copy)
    assert sorted(found["projects"]) == [519, 520]
    assert found["kept"] == []
    correct_pichia_feed_gains(db_copy, dry_run=False)
    projects = _feed_gains(db_copy, "project_parameterTab", "projectID")
    assert projects[519] == projects[520] == right


def test_a_project_with_a_recording_keeps_its_values(db_copy: Path):
    """Its stored run was computed with them; the report names it."""
    from biofermentation.db.connection import get_connection
    from biofermentation.db.repair import PICHIA_FEED_GAINS, correct_pichia_feed_gains

    _as_shipped(db_copy, "project_parameterTab")
    with get_connection(db_copy) as conn:
        conn.execute(
            "INSERT INTO timeTab (projectID, datetime, process_time) VALUES (520, '', 0.0)"
        )
    found = correct_pichia_feed_gains(db_copy, dry_run=False)
    assert found["projects"] == [519]
    assert [project_id for project_id, _ in found["kept"]] == [520]
    projects = _feed_gains(db_copy, "project_parameterTab", "projectID")
    assert projects[520] == {name: shipped for name, (shipped, _) in PICHIA_FEED_GAINS.items()}


def test_wrong_models_are_found_when_the_defaults_are_already_right(db_copy: Path):
    """The user's database: defaults never corrected there, models wrong too —
    and a database where only the models are wrong must not be missed."""
    from biofermentation.db.connection import get_connection
    from biofermentation.db.repair import PICHIA_FEED_GAINS, correct_pichia_feed_gains

    with get_connection(db_copy) as conn:
        for name, (shipped, _) in PICHIA_FEED_GAINS.items():
            conn.execute(
                "UPDATE model_parameterTab SET value = ? WHERE parameterID = "
                "(SELECT parameterID FROM parameterTab WHERE name = ?) AND modelID IN "
                "(SELECT modelID FROM modelTab m JOIN organismTab o"
                " ON o.organismID = m.organismID WHERE o.name LIKE 'Pichia%')",
                (shipped, name),
            )
    found = correct_pichia_feed_gains(db_copy)
    assert found["tables"]["default_modelTab"] == 0
    assert found["tables"]["model_parameterTab"] > 0
    correct_pichia_feed_gains(db_copy, dry_run=False)
    right = {name: measured for name, (_, measured) in PICHIA_FEED_GAINS.items()}
    for gains in _feed_gains(db_copy, "model_parameterTab", "modelID").values():
        assert gains == right


def test_every_anti_windup_flag_carries_a_description(db_copy: Path):
    """A parameter without one shows its bare name in the tooltip.

    They were added without any — `add_flags` wrote name, TeX and value — so
    `f_awpO2` stood in the dialog explaining nothing. The text is written into
    all three tables that keep a copy, and filled in on a database that
    already has the rows.
    """
    from biofermentation.db.connection import get_connection
    from biofermentation.db.repair import ANTI_WINDUP_PARAMETERS, DESCRIBED_TABLES, add_flags

    with get_connection(db_copy) as conn:
        for table in DESCRIBED_TABLES:
            conn.execute(
                f"UPDATE {table} SET description = NULL WHERE parameterID IN "
                "(SELECT parameterID FROM parameterTab WHERE name LIKE 'f_aw%')"
            )

    found = add_flags(db_copy)
    assert found["added"] == [], "the parameters themselves are there"
    assert found["described"] > 0, "but the text is missing"

    applied = add_flags(db_copy, dry_run=False)
    assert applied["rows"] == found["described"]
    assert add_flags(db_copy, dry_run=False)["described"] == 0, "idempotent"

    expected = {entry["name"]: entry["description"] for entry in ANTI_WINDUP_PARAMETERS}
    with get_connection(db_copy, readonly=True) as conn:
        for table in DESCRIBED_TABLES:
            rows = conn.execute(
                f"SELECT p.name, d.description FROM {table} d "
                "JOIN parameterTab p ON p.parameterID = d.parameterID "
                "WHERE p.name LIKE 'f_aw%'"
            ).fetchall()
            assert rows, table
            for row in rows:
                assert row["description"] == expected[row["name"]], f"{table}: {row['name']}"


# ------------------------------------------------ at application start --


def test_the_start_corrects_an_older_database_once_with_a_copy(db_copy: Path, qapp):
    """What a user's database gets on its next start (FEHLER.md, F-01)."""
    from biofermentation.gui.app import _correct_known_errors, corrected_gains_note

    # As the user's database had them: defaults, models and a project.
    _as_shipped(db_copy, "default_modelTab", "model_parameterTab", "project_parameterTab")
    first = _correct_known_errors(db_copy)
    assert first["applied"] and first["rows"] > 0
    assert sorted(first["projects"]) == [519, 520]
    copy = db_copy.with_suffix(".pre-correction.db")
    assert copy.is_file()
    copy.unlink()

    second = _correct_known_errors(db_copy)
    assert second["changed"] == {}
    assert not copy.exists(), "nothing to change, no copy"
    assert "KP_feedR2 -2 → 1" in corrected_gains_note()


@pytest.fixture(scope="session")
def qapp():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_the_template_ships_with_no_inverted_feed_gain_anywhere(db_copy: Path):
    """F-01 corrected in defaults, models and the shipped projects alike."""
    from biofermentation.db.repair import correct_pichia_feed_gains

    found = correct_pichia_feed_gains(db_copy)
    assert found["changed"] == {}
    assert found["kept"] == []


def test_the_application_removes_the_dead_feed_switches_at_start(tmp_path):
    """F-09: f_FR1 to f_FR3 sat in a visible category and switched nothing.

    A user's database is a copy taken before the template lost them; the
    application drops them at start, with a copy first, and once.
    """
    import sqlite3

    from biofermentation.db.repair import find_dead_parameters
    from biofermentation.gui.app import _remove_dead_parameters

    target = tmp_path / "SimulationAppDB.db"
    shutil.copy(TEMPLATE_DB, target)
    with sqlite3.connect(target) as conn:
        conn.execute(
            "INSERT INTO parameterTab (parameterID, categoryID, name, tex, unit, tex_unit, "
            "type, internal_order, external_order) VALUES (112, 8, 'f_FR1', 'f_{FR1}', '', "
            "'', 'switch', 16, 816)"
        )
        conn.execute(
            "INSERT INTO project_parameterTab (projectID, parameterID, value) VALUES (716, 112, 0)"
        )

    assert _remove_dead_parameters(target) == ["f_FR1"]
    assert find_dead_parameters(target) == []
    assert target.with_suffix(".pre-cleanup.db").is_file()
    assert _remove_dead_parameters(target) == [], "and nothing a second time"


def test_nothing_reads_the_dead_parameters():
    """The claim the list rests on, checked against the source tree."""
    import re

    from biofermentation.db.repair import DEAD_PARAMETERS

    source = REPO_ROOT / "src" / "biofermentation"
    readers = {
        name: [
            path.relative_to(source).as_posix()
            for path in source.rglob("*.py")
            if path.name not in {"repair.py", "app.py"}
            and re.search(rf"\b{name}\b", path.read_text(encoding="utf-8"))
        ]
        for name in DEAD_PARAMETERS
    }
    assert readers == {name: [] for name in DEAD_PARAMETERS}


def test_an_older_database_learns_the_series_its_models_compute(tmp_path):
    """F-13: the application corrects variable_handlingTab at start, once."""
    import sqlite3

    from biofermentation.db.additions import complete_variable_handling
    from biofermentation.gui.app import _complete_variables

    target = tmp_path / "SimulationAppDB.db"
    shutil.copy(TEMPLATE_DB, target)
    # Back to the state the template was shipped in before 3.1.0.
    with sqlite3.connect(target) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(
            "DELETE FROM variableTab WHERE name IN "
            "('xO2', 'xCO2', 'xCGin', 'OTRmax', 'OURmax', 'pO2w')"
        )
        conn.execute(
            "DELETE FROM variable_handlingTab WHERE organismID = 1 AND variableID = "
            "(SELECT variableID FROM variableTab WHERE name = 'QS1in')"
        )
        conn.execute(
            "INSERT INTO variable_handlingTab (organismID, variableID, visible, upload_rate, "
            "initial_assignment) SELECT 1, variableID, 0, 'never', '0' FROM variableTab "
            "WHERE name = 'qS2pX'"
        )

    report = _complete_variables(target)
    assert sorted(report["variables"]) == sorted(
        ["xO2", "xCO2", "xCGin", "OTRmax", "OURmax", "pO2w"]
    )
    assert ("Escherichia coli", "QS1in") in report["assigned"]
    assert report["unassigned"] == [("Escherichia coli", "qS2pX")]
    assert _complete_variables(target) == {}, "and nothing a second time"
    assert complete_variable_handling(TEMPLATE_DB)["rows"] == 0
    assert not complete_variable_handling(TEMPLATE_DB)["assigned"], "the template is complete"


def test_an_older_database_gets_a_liquid_weight_setpoint_the_vessel_can_hold(tmp_path):
    """F-16: 14 kg in vessels of 11 l; corrected to 10 kg where it still stands.

    Defaults, models and projects without a recording; a project with stored
    series keeps its value, and a value somebody set is left alone.
    """
    import sqlite3

    from biofermentation.db.repair import correct_liquid_weight_setpoint
    from biofermentation.gui.app import _correct_known_errors

    target = tmp_path / "SimulationAppDB.db"
    shutil.copy(TEMPLATE_DB, target)
    with sqlite3.connect(target) as conn:
        lw = conn.execute("SELECT parameterID FROM parameterTab WHERE name = 'LWw'").fetchone()[0]
        for table in ("default_modelTab", "model_parameterTab", "project_parameterTab"):
            conn.execute(f"UPDATE {table} SET value = 14.0 WHERE parameterID = ?", (lw,))
        conn.execute(
            "UPDATE project_parameterTab SET value = 12.0 "
            "WHERE parameterID = ? AND projectID = 725",
            (lw,),
        )
        conn.execute("INSERT INTO timeTab (projectID, process_time) VALUES (727, 0.0)")

    report = _correct_known_errors(target)
    assert sorted(report["liquid_weight_projects"]) == [519, 520, 716, 732]
    assert target.with_suffix(".pre-correction.db").is_file()
    with sqlite3.connect(target) as conn:
        values = dict(
            conn.execute(
                "SELECT projectID, value FROM project_parameterTab WHERE parameterID = ?", (lw,)
            )
        )
        defaults = {
            row[0]
            for table in ("default_modelTab", "model_parameterTab")
            for row in conn.execute(f"SELECT value FROM {table} WHERE parameterID = ?", (lw,))
        }
    assert values == {519: 10.0, 520: 10.0, 716: 10.0, 725: 12.0, 727: 14.0, 732: 10.0}
    assert defaults == {10.0}
    assert correct_liquid_weight_setpoint(target)["kept"] == [727], "the recorded one"
    assert not any(correct_liquid_weight_setpoint(target)["tables"].values())


def _temperature_gains(conn, table: str, column: str) -> dict:
    """{owner: (KP_temp1, KI_temp1)} for one of the three parameter tables."""
    rows = conn.execute(
        f"SELECT t.{column}, p.name, t.value FROM {table} t JOIN parameterTab p "
        "USING (parameterID) WHERE p.name IN ('KP_temp1', 'KI_temp1')"
    )
    found: dict = {}
    for owner, name, value in rows:
        found.setdefault(owner, {})[name] = value
    return {owner: (v["KP_temp1"], v["KI_temp1"]) for owner, v in found.items()}


def test_an_older_database_gets_pichia_temperature_gains_that_hold_the_setpoint(tmp_path):
    """F-38: defaults and models only; every project keeps its gains.

    A model somebody tuned is left alone, E. coli is not touched, and a
    second start changes nothing.
    """
    from biofermentation.db.repair import (
        PICHIA_TEMPERATURE_GAINS,
        correct_pichia_temperature_gains,
    )
    from biofermentation.gui.app import _correct_known_errors

    target = tmp_path / "SimulationAppDB.db"
    shutil.copy(TEMPLATE_DB, target)
    with sqlite3.connect(target) as conn:
        for name, (shipped, _) in PICHIA_TEMPERATURE_GAINS.items():
            for table in ("default_modelTab", "model_parameterTab"):
                conn.execute(
                    f"UPDATE {table} SET value = ? WHERE parameterID ="
                    " (SELECT parameterID FROM parameterTab WHERE name = ?)",
                    (shipped, name),
                )
        conn.execute(  # model 5 ("Pichia pastoris") tuned by somebody
            "UPDATE model_parameterTab SET value = 20.0 WHERE modelID = 5 AND parameterID ="
            " (SELECT parameterID FROM parameterTab WHERE name = 'KP_temp1')"
        )

    report = _correct_known_errors(target)
    assert report["temperature_gains"] == PICHIA_TEMPERATURE_GAINS
    assert target.with_suffix(".pre-correction.db").is_file()
    with sqlite3.connect(target) as conn:
        defaults = _temperature_gains(conn, "default_modelTab", "organismID")
        models = _temperature_gains(conn, "model_parameterTab", "modelID")
        projects = _temperature_gains(conn, "project_parameterTab", "projectID")
    assert defaults == {1: (8.0, 0.1), 2: (130.0, 1000.0)}
    assert models == {1: (8.0, 0.1), 2: (130.0, 1000.0), 5: (20.0, 1000.0)}
    assert set(projects.values()) == {(8.0, 0.1)}, "projects keep theirs"
    assert correct_pichia_temperature_gains(target)["changed"] == {}


def test_a_new_pichia_project_holds_its_temperature(tmp_path):
    """F-38: what the corrected defaults are for.

    A project made from the late-stage model holds 30 °C; with the gains it
    had, the same project ends 1.5 K above (counter-check).
    """
    import numpy as np

    from biofermentation.core.runner import build_state, run_steps
    from biofermentation.db import create_project, load_phases
    from biofermentation.db.repair import PICHIA_TEMPERATURE_GAINS
    from biofermentation.organisms import discover_organisms, get_organism

    discover_organisms()
    target = tmp_path / "SimulationAppDB.db"
    shutil.copy(TEMPLATE_DB, target)
    p = dict(load_phases(target, create_project(target, "F-38", 2)).p)
    assert (p["KP_temp1"], p["KI_temp1"]) == (130.0, 1000.0)
    p |= {"f_Inoc": 1.0, "f_InocStart": 1.0}
    model = get_organism("pichia_pastoris")

    def end_temperature(gains: dict) -> float:
        state = build_state(p | gains, model, dt=2 / 3600)
        run_steps(state, model, 1800)  # one hour
        return float(np.asarray(state.v.thetaL)[state.idx])

    assert end_temperature({}) == pytest.approx(p["thetaLw"], abs=0.05)
    shipped = {name: shipped for name, (shipped, _) in PICHIA_TEMPERATURE_GAINS.items()}
    assert end_temperature(shipped) > p["thetaLw"] + 1.0


def test_aaf_is_labelled_as_the_activity_it_is(tmp_path):
    """F-17: "added antifoam [l]" was a dimensionless activity all along.

    It enters kLa as (1 - AAF) and the foam decay as AAF/tauF0 [1/h]; neither
    makes sense for litres. An older database is relabelled at start.
    """
    import sqlite3

    from biofermentation.gui.app import _complete_variables

    target = tmp_path / "SimulationAppDB.db"
    shutil.copy(TEMPLATE_DB, target)
    with sqlite3.connect(target) as conn:
        conn.execute(
            "UPDATE variableTab SET longtex = 'added antifoam', unit = 'l', tex_unit = 'l',"
            " description = NULL WHERE name = 'AAF'"
        )
    _complete_variables(target)
    with sqlite3.connect(target) as conn:
        label = conn.execute("SELECT longtex, unit FROM variableTab WHERE name = 'AAF'").fetchone()
    assert label == ("antifoam activity", "-")

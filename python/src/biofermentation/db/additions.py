"""Things the model gained after the databases were made.

A user's database is a copy of the template taken when they first ran the
program, so it does not know a parameter or a variable that was introduced
later. The functions here add them — the way `repair.add_flags` added the
anti-windup switches: one transaction, idempotent, a dry run by default.

The antifoam reservoir (16.11.2026)
-----------------------------------
The original model has no volume for antifoam: `AAF` is an activity that
decays, the dosing has no pump rate, and the vessel on the flow sheet could
show no level. Two parameters and two series give it one, named after the
acid and alkali vessels (T1, T2):

    VT30    volume of the antifoam reservoir at t = 0      [l]
    FT3max  rate of the antifoam pump                      [l/h]
    VT3     volume left in the reservoir                   [l]
    FT3     flow of the antifoam pump                      [l/h]

A database without them still runs: the models read both parameters with a
default of 0, which means no pump and no level.
"""

import sqlite3
from pathlib import Path

from .connection import get_connection
from .repair import find_broken_projects

#: Category of the reservoir volumes and pump rates of the vessel.
INSTRUMENTATION = "Instrumentation"

ANTIFOAM_PARAMETERS = (
    {
        "name": "VT30",
        "tex": "V_{T30}",
        "unit": "l",
        "tex_unit": "l",
        "value": 0.5,
        "description": "Antifoam reservoir volume at t = 0 h",
    },
    {
        "name": "FT3max",
        "tex": "F_{T3max}",
        "unit": "l/h",
        "tex_unit": "lh^{-1}",
        "value": 0.1,
        "description": "Pump rate of the antifoam pump",
    },
)

ANTIFOAM_VARIABLES = (
    {
        "name": "VT3",
        "tex": "V_{T3}",
        "unit": "l",
        "tex_unit": "l",
        "description": "Antifoam reservoir volume",
        "initial": "app.p.VT30",
    },
    {
        "name": "FT3",
        "tex": "F_{T3}",
        "unit": "l/h",
        "tex_unit": "lh^{-1}",
        "description": "Pump rate antifoam",
        "initial": "0",
    },
)


def _missing(conn: sqlite3.Connection, table: str, entries: tuple[dict, ...]) -> list[dict]:
    """The entries whose name the table does not hold yet."""
    return [
        entry
        for entry in entries
        if conn.execute(
            f"SELECT COUNT(*) FROM {table} WHERE name = ?", (entry["name"],)
        ).fetchone()[0]
        == 0
    ]


def add_antifoam_reservoir(db_path: Path | str, *, dry_run: bool = True) -> dict:
    """Add the antifoam reservoir's parameters and series to a database.

    Every bioreactor, every model and every whole project gets the two
    parameters with their default values; every organism gets the two series.
    Half-created projects are left alone, for the reason `add_flags` gives.
    Running it again changes nothing.
    """
    report = {"parameters": [], "variables": [], "rows": 0, "applied": not dry_run}
    with get_connection(db_path, readonly=True) as conn:
        parameters = _missing(conn, "parameterTab", ANTIFOAM_PARAMETERS)
        variables = _missing(conn, "variableTab", ANTIFOAM_VARIABLES)
        category = conn.execute(
            "SELECT categoryID FROM categoryTab WHERE name = ?", (INSTRUMENTATION,)
        ).fetchone()
        if category is None:
            raise LookupError(f"the database has no {INSTRUMENTATION!r} category")
        category_id = category["categoryID"]
    report["parameters"] = [entry["name"] for entry in parameters]
    report["variables"] = [entry["name"] for entry in variables]
    if dry_run or not (parameters or variables):
        return report

    broken = {row["projectID"] for row in find_broken_projects(db_path)}
    with get_connection(db_path) as conn:
        bioreactors = [
            r["bioreactorID"] for r in conn.execute("SELECT bioreactorID FROM bioreactorTab")
        ]
        models = [r["modelID"] for r in conn.execute("SELECT modelID FROM modelTab")]
        organisms = [r["organismID"] for r in conn.execute("SELECT organismID FROM organismTab")]
        projects = [
            r["projectID"]
            for r in conn.execute("SELECT projectID FROM projectTab")
            if r["projectID"] not in broken
        ]

        next_id = (conn.execute("SELECT MAX(parameterID) FROM parameterTab").fetchone()[0] or 0) + 1
        order = (
            conn.execute(
                "SELECT MAX(internal_order) FROM parameterTab WHERE categoryID = ?", (category_id,)
            ).fetchone()[0]
            or 0
        )
        for entry in parameters:
            order += 1
            conn.execute(
                "INSERT INTO parameterTab (parameterID, categoryID, name, tex, unit,"
                " tex_unit, type, internal_order, external_order)"
                " VALUES (?, ?, ?, ?, ?, ?, 'editfield', ?, ?)",
                (
                    next_id,
                    category_id,
                    entry["name"],
                    entry["tex"],
                    entry["unit"],
                    entry["tex_unit"],
                    order,
                    category_id * 100 + order,
                ),
            )
            report["rows"] += 1
            values = (next_id, entry["value"], entry["description"])
            for table, column, owners in (
                ("default_bioreactorTab", "bioreactorID", bioreactors),
                ("model_parameterTab", "modelID", models),
                ("project_parameterTab", "projectID", projects),
            ):
                for owner in owners:
                    conn.execute(
                        f"INSERT INTO {table} ({column}, parameterID, value, description)"
                        " VALUES (?, ?, ?, ?)",
                        (owner, *values),
                    )
                    report["rows"] += 1
            next_id += 1

        next_id = (conn.execute("SELECT MAX(variableID) FROM variableTab").fetchone()[0] or 0) + 1
        for entry in variables:
            conn.execute(
                "INSERT INTO variableTab (variableID, name, shorttex, longtex, unit,"
                " tex_unit, description) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    next_id,
                    entry["name"],
                    entry["tex"],
                    entry["tex"],
                    entry["unit"],
                    entry["tex_unit"],
                    entry["description"],
                ),
            )
            report["rows"] += 1
            for organism in organisms:
                conn.execute(
                    "INSERT INTO variable_handlingTab (organismID, variableID, visible,"
                    " upload_rate, initial_assignment) VALUES (?, ?, 1, 'cyclic', ?)",
                    (organism, next_id, entry["initial"]),
                )
                report["rows"] += 1
            next_id += 1

        violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise RuntimeError(
            f"adding the antifoam reservoir left foreign key violations: {violations}"
        )
    return report


# ----------------------------------------- the series the models compute --
#
# F-13 in FEHLER.md (fixed in 3.1.0). variable_handlingTab decides which
# series are written to dataTab, and it did not match the models: six series
# both models compute had no row in variableTab at all — among them the ODE
# states xO2 and xCO2 — E. coli's QS1in had a row but no assignment, and
# E. coli was assigned nineteen series only Pichia computes. What has no
# assignment is never stored: it was missing from plot, table and export, and
# a resumed run restarted it (since F-12 the run state carries its newest
# value, but not its history).

#: Rows variableTab lacked. `initial` is what the model starts the series at
#: (organisms/shared.py), in the notation of the other rows.
MODEL_VARIABLES = (
    {
        "name": "xO2",
        "tex": "x_{O2}",
        "unit": "%",
        "tex_unit": "\\%",
        "description": "O2 fraction of the offgas (ODE state)",
        "initial": "app.p.xOAIR*100",
    },
    {
        "name": "xCO2",
        "tex": "x_{CO2}",
        "unit": "%",
        "tex_unit": "\\%",
        "description": "CO2 fraction of the offgas (ODE state)",
        "initial": "app.p.xCAIR*100",
    },
    {
        "name": "xCGin",
        "tex": "x_{CGin}",
        "unit": "-",
        "tex_unit": "-",
        "description": "CO2 fraction of the inlet gas",
        "initial": "app.p.xCGcal",
    },
    {
        "name": "OTRmax",
        "tex": "OTR_{max}",
        "unit": "g/(lh)",
        "tex_unit": "g(lh)^{-1}",
        "description": "Largest oxygen transfer rate of the step",
        "initial": "app.a.kLa0*app.a.cOLmax",
    },
    {
        "name": "OURmax",
        "tex": "OUR_{max}",
        "unit": "g/(lh)",
        "tex_unit": "g(lh)^{-1}",
        "description": "Largest oxygen uptake rate of the culture",
        "initial": "0",
    },
    {
        "name": "pO2w",
        "tex": "pO_{2w}",
        "unit": "%",
        "tex_unit": "\\%",
        "description": "pO2 setpoint",
        "initial": "app.p.pO2w",
    },
)

#: Per model (organismTab.function_file): series the model computes that its
#: organism must be assigned, and series it is assigned but never computes.
#: Measured by running each model, and kept true by
#: test_the_database_knows_every_variable_the_models_compute.
ASSIGNED_SERIES = {
    "Escherichia_coli": {
        "add": ("OTRmax", "OURmax", "QS1in", "pO2w", "xCGin", "xCO2", "xO2"),
        "remove": (
            "FR2", "FR3", "VR2", "VR2in", "VR3", "VR3in", "cP1X",
            "qP1pX", "qP1pXact", "qP1pXback", "qP1pXind", "qP1pXscript",
            "qP1pXscriptw", "qP1pXtrans",
            "qS2pX", "qS2pXact", "qS2pXind", "qS2pXscript", "qS2pXtrans",
        ),
    },
    "Pichia_pastoris": {
        "add": ("OTRmax", "OURmax", "pO2w", "xCGin", "xCO2", "xO2"),
        "remove": ("VR3", "VR3in"),
    },
}  # fmt: skip


def complete_variable_handling(db_path: Path | str, *, dry_run: bool = True) -> dict:
    """Make every organism store the series its model computes, and no other.

    Adds what variableTab lacks, assigns each organism the series its model
    computes and takes away those it never does — for every organism whose
    function file names one of the shipped models, so an organism copied
    from one is corrected too. Stored data is not touched: a series nobody
    computes has no rows in dataTab, and dataTab hangs on variableTab, not on
    the assignment. One transaction, idempotent, a dry run by default.
    """
    report = {"variables": [], "assigned": [], "unassigned": [], "rows": 0}
    report["applied"] = not dry_run
    with get_connection(db_path, readonly=True) as conn:
        missing = _missing(conn, "variableTab", MODEL_VARIABLES)
        organisms = [
            (row["organismID"], row["name"], ASSIGNED_SERIES[row["function_file"]])
            for row in conn.execute("SELECT organismID, name, function_file FROM organismTab")
            if row["function_file"] in ASSIGNED_SERIES
        ]
        ids = {row["name"]: row["variableID"] for row in conn.execute(
            "SELECT variableID, name FROM variableTab"
        )}  # fmt: skip
        held = {
            organism: {
                row["variableID"]
                for row in conn.execute(
                    "SELECT variableID FROM variable_handlingTab WHERE organismID = ?",
                    (organism,),
                )
            }
            for organism, _, _ in organisms
        }
    report["variables"] = [entry["name"] for entry in missing]
    initial = {entry["name"]: entry["initial"] for entry in MODEL_VARIABLES}
    # E. coli has one reservoir; Pichia's row adds the second.
    initial["QS1in"] = "(app.v.FR1(end)*app.p.cS1R1)/app.v.VL(end)"
    for organism, name, series in organisms:
        for variable in series["add"]:
            if variable not in ids or ids[variable] not in held[organism]:
                report["assigned"].append((name, variable))
        for variable in series["remove"]:
            if variable in ids and ids[variable] in held[organism]:
                report["unassigned"].append((name, variable))
    if dry_run or not (missing or report["assigned"] or report["unassigned"]):
        return report

    with get_connection(db_path) as conn:
        next_id = (conn.execute("SELECT MAX(variableID) FROM variableTab").fetchone()[0] or 0) + 1
        for entry in missing:
            conn.execute(
                "INSERT INTO variableTab (variableID, name, shorttex, longtex, unit,"
                " tex_unit, description) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    next_id,
                    entry["name"],
                    entry["tex"],
                    entry["tex"],
                    entry["unit"],
                    entry["tex_unit"],
                    entry["description"],
                ),
            )
            ids[entry["name"]] = next_id
            report["rows"] += 1
            next_id += 1
        names = {organism: name for organism, name, _ in organisms}
        by_name = {name: organism for organism, name in names.items()}
        for name, variable in report["assigned"]:
            conn.execute(
                "INSERT INTO variable_handlingTab (organismID, variableID, visible,"
                " upload_rate, initial_assignment) VALUES (?, ?, 1, 'cyclic', ?)",
                (by_name[name], ids[variable], initial.get(variable, "0")),
            )
            report["rows"] += 1
        for name, variable in report["unassigned"]:
            report["rows"] += conn.execute(
                "DELETE FROM variable_handlingTab WHERE organismID = ? AND variableID = ?",
                (by_name[name], ids[variable]),
            ).rowcount
        violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise RuntimeError(f"completing the variables left foreign key violations: {violations}")
    return report


# -------------------------------------------------- labels that misled --
#
# F-17 in FEHLER.md (fixed in 3.1.0). AAF was labelled "added antifoam" in
# litres. It is the antifoam *activity*, dimensionless: it lowers kLa by the
# factor (1 - AAF) and speeds up the decay of foam as AAF/tauF0 [1/h] — both
# only make sense for a pure number — and it decays as the cells adsorb it,
# dAAF/dt = -cXL/KAF·AAF + AAFin. The dosing term AAFtast·VAF^(TON/Ttast) is
# the model's assumption that each further addition acts less ("Activity
# decline due to antifoam addition", VAF = 0.975), not an emptying reservoir;
# the reservoir's volume is VT3 since 16.11.2026.

VARIABLE_LABELS = {
    "AAF": {
        "longtex": "antifoam activity",
        "unit": "-",
        "tex_unit": "-",
        "description": "Antifoam activity, dimensionless; lowers kLa by the factor (1 - AAF)",
    },
}


def correct_variable_labels(db_path: Path | str, *, dry_run: bool = True) -> dict:
    """Give variables the label and unit of what they are. Idempotent."""
    report = {"corrected": [], "applied": not dry_run}
    with get_connection(db_path, readonly=True) as conn:
        for name, label in VARIABLE_LABELS.items():
            row = conn.execute(
                "SELECT longtex, unit, tex_unit, description FROM variableTab WHERE name = ?",
                (name,),
            ).fetchone()
            if row is not None and any(row[key] != value for key, value in label.items()):
                report["corrected"].append(name)
    if dry_run or not report["corrected"]:
        return report
    with get_connection(db_path) as conn:
        for name in report["corrected"]:
            label = VARIABLE_LABELS[name]
            conn.execute(
                "UPDATE variableTab SET longtex = ?, unit = ?, tex_unit = ?, description = ?"
                " WHERE name = ?",
                (label["longtex"], label["unit"], label["tex_unit"], label["description"], name),
            )
    return report

# Changelog

What each version brought. Differences from the MATLAB application, and why,
are in [`docs/changes_from_matlab.md`](docs/changes_from_matlab.md); known
errors and their state in [`FEHLER.md`](FEHLER.md).

Version numbers: the third digit is a release of the same verified
translation, the second a step that changes what a run computes.

---

## 3.2.0 — 2026-12-01

The controller tuning tool, and the errors found while building it
(`Projektplan_Regleroptimierung.md`): F-37 while measuring the loops in
phase 0, F-38 with the tool itself. Each fix is recorded in
`docs/changes_from_matlab.md` with its measured effect.

### Added

- **Controller tuning tool** (Settings → Tune controllers…, or Tune… under a
  loop on the Controllers tab). Gains on log sliders, a forecast of the
  running process with the current gains against the sliders, numbers side
  by side, and a proposal from a step test (SIMC) — or the reason there is
  none. It computes on copies and never writes into the process; Apply is an
  ordinary, logged parameter change, Save as model default reaches new
  projects only. Can be switched off in the settings. Measured: Pichia's
  temperature loop, whose integral time was 80 h, holds 30.0 °C with the
  proposal instead of 31.5 °C.

### Fixed (errors inherited from MATLAB)

- **F-37** Oxygen transfer and uptake follow the dissolved oxygen within a
  step. MATLAB handed the oxygen balance the rates of the step before, which
  made it diverge from a step width of about 6 s even without a controller
  (pO2 up to 800 % at 30 s) and made the uptake jump near oxygen limitation
  even at 2 s. Now the oxygen loops behave the same at 2, 5 and 10 s, and the
  gains found at 2 s still hold at 5 s (agitation: pO2 RMS 0.25 instead of
  9.4). *Pichia*'s stirrer no longer jumps between its limits. The
  *E. coli* verification record of 3.0.1 stays reproducible; the shipped
  model now differs from MATLAB in the oxygen loop (pO2 by up to 4
  percentage points over the compared window). A run takes 6 to 11 % longer.
- **F-38** *Pichia*'s temperature controller reaches its setpoint. The
  master of the cascade had an integral time of 80 h, inherited from the
  MATLAB database, and the broth stayed at 31.5 °C against 30 °C. New
  *Pichia* projects get `KP_temp1` = 130 and `KI_temp1` = 1000 1/h, found
  with the tuning tool: 30.00 °C, and setpoint steps of 10 to 12 K within
  1 K of overshoot. Existing projects keep their gains; *E. coli*, which runs
  at the jacket's working point, keeps its own. A database from before is
  corrected at start, with a copy.

## 3.1.0 — 2026-11-30

Fixing errors inherited from MATLAB (`FEHLER.md`, section 2). Each fix is
recorded in `docs/changes_from_matlab.md` with its measured effect. The
*E. coli* comparison with MATLAB may differ where an error is fixed; the
verified state before that is version 3.0.1.

### Fixed (errors inherited from MATLAB)

- **F-07** Antifoam now doses after an inoculation at the start; before, the
  switch did nothing in that case (MATLAB tested the *time* of inoculation
  against 0). Measured: kLa and pO2 lower as intended; runs inoculated later
  unchanged to the bit.
- **F-04** Acid and alkali pump each held by their own limit in automatic pH
  control (MATLAB had them crossed). No effect on any shipped data, whose
  limits are equal.

- **F-05** The respiratory quotient is corrected in the step that computed
  it, not one step later; the newest value is no longer shown at zero or
  below. The computation is unchanged to the bit.
- **F-10** A pulse feed switches the manual feed off when it starts, as
  the original's log line said it did; before, a manual feed came back by
  itself after the pulse.
- **F-08** The main gas switch shuts the gas in every pO2 mode; in
  *aeration* and *gasmix* the controller's air and oxygen used to flow on.
  The aeration valve on the PCS sheet is no longer locked in these modes, and
  gas standing in front of the shut valve is drawn as standing, not flowing.

- **F-34** The oxygen transfer rate is clamped at zero in the step that
  computed it, not one step later, as F-05 did for the RQ: the newest value
  no longer stands below zero (*Pichia* with agitation control: 355 of 3600
  steps). The computation is unchanged to the bit.

- **F-35** The liquid is held at 100 °C in the step that reaches it, as the
  older MATLAB version did; the current one clamped the step before, after
  everything had used it, and went on computing from the unclamped value
  (a jacket at 150 °C took the liquid to 127 °C). The log says so again.
  Not reachable with the shipped heating; below 100 °C nothing changes.
- **F-36** The vapour pressure at the boiling point takes the temperature in
  kelvin: 1.04 bar at 100 °C instead of 15.8.

- **F-12** A saved project keeps the state of its controllers. Reopened, it
  goes on exactly where it stopped — measured identical to the digit against
  a run that never stopped. Before, every controller started from zero
  (*E. coli*: stirrer 1425 → 450 rpm, pO2 RMS 5.92 → 9.06 in the hour after).
  New table `run_stateTab`, created by the first save; carried in project
  exports. A project saved by an earlier version resumes as before, and the
  log says so.

- **F-06** *Pichia*'s stirrer controller, anti-windup off: its integral is
  clamped to [0, 1], the range of its own unit; MATLAB used 1500 (rpm), so
  above a reachable setpoint the integral could run up to 120. At the shipped
  setpoint nothing changes.

- **F-09** The switches `f_FR1` to `f_FR3` are gone: nothing read them, yet
  the parameter dialog offered them. They are removed from a user's database
  at start, with a copy first.

- **F-11** The cooling water flow in automatic temperature control is held
  at its maximum; cooling from 37 to 30 °C used to ask for 5.8 times it. The
  factor 10 of the original stays, as part of the controller gain. In a normal
  run the limit is never reached.

- **F-13, F-15** Every series a model computes is stored, and none it does
  not: the offgas fractions `xO2` and `xCO2` (states of the model), the inlet
  CO2 fraction, the largest transfer and uptake rates and the pO2 setpoint
  are in plot, table and export now, and *E. coli* no longer carries 19
  *Pichia* series. An older database is corrected at start; stored values
  are not touched. A step stores about 12 % more values.

- **F-14** A project with a phase that starts when a variable falls *below* a
  value can be saved; before, the save failed on a foreign key and nothing of
  the session was kept. The table is corrected at start, with a copy first.

- **F-16** The liquid weight setpoint is 10 kg instead of 14 in vessels that
  hold 11 l; with automatic harvest the vessel no longer fills past its
  maximum. Projects without a recorded run are corrected at start, with a
  copy first; recorded ones keep their value.

- **F-17** `AAF` is labelled as what it is: the antifoam activity,
  dimensionless — not "added antifoam" in litres. Plot, data table, export
  and Variable Pool; nothing computed changes.

These seventeen leave the *E. coli* verification record of 3.0.1 unchanged to
the digit.

- **F-02** The measured values of *E. coli* (pH, temperature, pO2, glucose)
  follow the process with their sensor lag; before, they stood at their
  initial value for the whole run. Nothing in the model reads them, so only
  these four series change — and in the verification record exactly these
  four now differ from MATLAB, on purpose.
- **F-03** Four places that computed a value and read the previous step's
  in the next formula now read their own step: the P part of the *E. coli*
  feed controller and of the *Pichia* aeration controller, and the CO2
  supply and largest oxygen transfer of both organisms. The oxygen loop
  answers a step earlier (pO2 RMS with agitation 8.65 → 8.18). This changes
  the *E. coli* reference run as a whole; the reference tests compare the
  model with MATLAB's arithmetic put back in the two methods the fixes live
  in (`tests/matlab_arithmetic.py`), which gives the 3.0.1 record to the
  digit, and the tolerances stay as they were.

### Fixed (errors of the port)

- **F-33** The sensor lag no longer diverges when the step width exceeds
  twice its time constant (*Pichia* at Δt = 60 s: pH measurement 1.6e+36).
  At the shipped Δt = 2 s nothing changes.

### Unchanged

- **F-32** PySide6 stays below 6.12. Re-measured with 6.12.0, still the
  newest version: every test passes and the interpreter still crashes on
  exit (exit code 139); with 6.11.3 the suite ends with exit code 0.

Planned next: the controller tuning tool (`Projektplan_Regleroptimierung.md`).

---

## 3.0.1 — 2026-11-18

**Closes the verified translation.** The last version in which the *E. coli*
model reproduces MATLAB's arithmetic, its errors included; the verification
record of this version is measured in `docs/verification_escherichia_coli.md`
("Record for version 3.0.1").

### Added

- **PCS tab**: the plant as an operable flow sheet — valves and pumps switch
  the same flags as the control panels, lines show what flows and how much,
  vessels their level, the reactor with double jacket, stirrer, sparger,
  bubbles, broth colour and its pH, pO₂ and temperature beside it.
- **Detachable tabs**: any tab of the control window can be taken out into a
  window of its own and brought back.
- **Process templates**: save the phases of a process under a name for the
  model, load them into another project, appending or replacing the phases
  that have not started. Switchable in Settings for courses.
- **Data limit**: a run pauses at 90 % of 5 million stored values and stops at
  99 %, measured from what reopening a project costs.
- **Antifoam reservoir**: the antifoam bottle has a level (display only).
- **Plot**: "Extend t max with the run".
- **Documentation**: `docs/changes_from_matlab.md`, `FEHLER.md`, this file;
  `tools/verification_record.py`.

### Changed

- Liquid-weight controller: no harvest below the setpoint (requested
  deviation from MATLAB).
- Plot: y-axes with a negative part keep zero on a tick and their ticks in
  line with the other axes; tick labels with the decimals the value needs;
  the time axis ends at *t* max unless it may grow.
- Cooling and heating shown in g/h on the flow sheet.
- `tools/make_launcher.py` writes to `/Applications` by default, where a
  Finder shortcut points.

### Fixed

- *Pichia*: the inverted feed gains of reservoir 2 are corrected in projects
  and older databases too, at start-up, with a backup copy (F-01).
- Deleting an upcoming phase restarted the running one (F-30).
- Flow readings that had no unit (harvest flow).
- PySide6 limited to below 6.12: version 6.12.0 crashes the interpreter
  when windows are destroyed (FEHLER.md, F-32). Found by the CI after all
  tests had passed.

---

## 3.0.0 — 2026-09-17

The Python port of the MATLAB application 2.2: line-by-line translation,
verified against MATLAB for *E. coli*, with the corrections listed under 3.0.0
in `docs/changes_from_matlab.md`. Installers for Windows and macOS.

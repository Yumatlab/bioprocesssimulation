# Changes from the MATLAB version

This document lists every place where the Python application deliberately
behaves differently from the MATLAB application it was translated from
(version 2.2), and says **why**. It is written so that a change can be traced
without reading the code: what MATLAB did, what the Python version does, the
reason, and what it changes in the numbers.

What this document does **not** list: anything that only looks different (a
new window, a renamed button) and changes nothing in a run or in the stored
data. Those are in section 6, briefly, and in the manual.

| Version | What it is |
|---|---|
| **3.0.0** | The translation. Line by line, verified against MATLAB for *E. coli* (see `verification_escherichia_coli.md`), with the corrections of sections 1–4 that are marked 3.0.0. |
| **3.0.1** | The same verified translation, plus the changes marked 3.0.1. **The last version in which the *E. coli* model reproduces MATLAB's arithmetic exactly**, including MATLAB's own errors. The verification record of this version is in `verification_escherichia_coli.md`, section "Record for version 3.0.1". |
| **3.1.0** | Fixes errors inherited from MATLAB (list: `FEHLER.md`). From here on, the *E. coli* comparison with MATLAB may differ where an error was fixed — on purpose, and each such fix is added below with its effect. |
| **3.2.0** | Continues with the errors found while preparing the controller tuning tool (`Projektplan_Regleroptimierung.md`, phase 0): F-37, the oxygen balance; and F-38, *Pichia*'s temperature gains, found with the tool itself. |

How to read the entries: **MATLAB** is what the original does, **Now** what
the Python version does, **Why** the reason, **Effect** what it changes, and
whether that was measured or only read in the code.

---

## 1. Changes to what a run computes

### 1.1 Gas supply: four errors in the aeration — 3.0.0

All four lie outside the verified window (the reference run uses
`Mode_pO2` = 1 with `f_O2` = 1 and never enters these branches). The
comparison with MATLAB stayed identical after each of them — measured.

1. **Oxygen flow mixed a current setpoint with a previous flow.** MATLAB:
   `FnO2 = FnGw - FnAIR(previdx)`. At 100 % oxygen demand the air flow goes to
   zero and oxygen becomes `FnGw - FnGw` = 0 — the gas runs out at the moment
   it is needed most (measured: 27 of 2000 steps). On the way there the flow
   turns negative (−9 l/min for *Pichia*) and the inlet oxygen fraction leaves
   [0, 1]. The MATLAB source carries the comment `% HIER NOCHMAL CHECKEN` at
   exactly this line. **Now:** `FnAIR(idx)`.
2. **Pichia summed the total gas flow from the previous step**, *E. coli*
   from the current one, and the inlet fraction then divided the current
   components by the old sum — measured down to 0.079 where 0.209 (air) is
   the lowest possible value. **Now:** *Pichia* sums like *E. coli*.
3. **Division by zero.** *E. coli* checked `FnG(previdx) > 0` and then divided
   by `FnG(idx)`; a step without gas gave 0/0. **Now:** the index that is
   divided by is checked.
4. **Switching off pure oxygen switched off the air.** In *E. coli* the
   `else` branch of `f_O2` wrote `FnAIR(idx) = 0` instead of `FnO2(idx) = 0`.
   Measured result: air and oxygen both zero next to a total gas flow of
   7.5 l/min fed by nothing, inlet oxygen 0, OTR negative, pO2 falling to 0
   while the screen showed the reactor as aerated. **Now:** the right flow.

**Why:** each is a plain programming error with a measured, wrong result.
**Effect:** none in the verified window; outside it, gas flows and pO2 are
physically possible again. Tests: the inlet mixture stays within
[`xOAIR`, 1], no flow is negative, `FnG` is always the sum of its parts.

### 1.2 Sensor lag of *Pichia* — 3.0.0

**MATLAB:** the first-order lag of a measurement (`meas_transfer_function`)
converts the step width from seconds to hours although it already is in
hours. Each step then closes 2.6·10⁻⁹ of the gap between true and measured
value: **every measured quantity stays at its starting value.**
**Now:** *Pichia* uses `sensor_lag`, the same formula with one conversion
(1/30 per step at τ = 60 s and Δt = 2 s). *E. coli* kept the MATLAB formula
in 3.0.x and follows in 3.1.0 (section 1.15).
**Why:** *Pichia*'s closed-loop methanol feed is the only controller in the
application that reads a *measured* value; on a frozen measurement it
regulates nothing and the culture dies of methanol toxicity (measured).
*Pichia* is not verified against MATLAB, so nothing verified is lost.
**Effect (measured):** the measured methanol follows the true value (1.086
against 1.092 g/l) and the feed loop works.

### 1.3 Anti-windup, switchable per controller — 3.0.0

**MATLAB:** the integrators of the controllers keep integrating while the
output is stuck at its limit (windup). *Pichia*'s stirrer controller has a
clamp meant as anti-windup, but in the wrong unit: it limits a normalised
value (0…1) with the stirrer speed in rpm. The upper limit can never act, the
lower one always does — the integral can never become negative, and a
stirrer that has been driven up never comes down again.
**Now:** a switch per controller (`f_awpO2`, `f_awLW`, `f_awfeed`) in the
controller dialogs, default **off** = exactly MATLAB. On, the integrator
stops while the output is at a limit and the error pushes further out. For
*Pichia*'s stirrer the switch replaces the wrong clamp.
**Why:** windup is the most common reason a controller overshoots for a long
time; students should be able to see and switch it.
**Effect (measured):** off — identical to MATLAB. *Pichia*, project 519,
stirrer mode: pO2 ends at 108.7 % with the original clamp and at 78.3 % with
the switch on. *E. coli*, project 716: pO2 29.8 → 32.1 %. (Since 3.2.0 the
*Pichia* runs both end at 78.2 %: the difference came from the ringing oxygen
balance of F-37, whose dips the derivative answered — section 1.23. The
switch still replaces the clamp, see `tests/test_organisms.py`.)

### 1.4 *Pichia*: feed gains of reservoir 2 had the wrong sign — 3.0.0 / 3.0.1

**MATLAB database:** `KP/KI/KD_feedR2` = −2 / −15 / −0.009, digit for digit
the gains of the pO2 feed controller. There a negative sign is right (high
pO2 means the culture can take more substrate); on a substrate loop, whose
error is `setpoint − concentration`, it reverses the controller: too little
methanol gives a negative output and a pump that stays shut.
**Now:** 1 / 5 / 0.005, found by measurement (`tools/tune_pichia.py`).
**3.0.0:** corrected in the shipped organism defaults and models.
**3.0.1:** also in projects and in databases created before the correction —
at application start, with a backup copy, only where the value is still the
wrong one, and never in a project that has a stored run (its recording was
computed with the old values). A corrected project says so in its log.
**Why:** measured before: the pump at its stop for 100 % of an eight-hour run.
**Effect (measured):** methanol held at 1.38 g/l against 1.5, pump never at a
stop, biomass 21.0 instead of falling to 17.4 g/l.

### 1.5 *Pichia*: three default parameters carried other parameters' values — 3.0.0

**MATLAB database:** the default set of *Pichia* listed `yXpOgr`, `yCpO` and
`qOpXm` twice; the second row carried value *and* description of the methanol
toxicity parameters. Projects created from it computed with `yXpOgr` = 40
instead of 1.773, `yCpO` = 15 instead of 1.375, `qOpXm` = 0.5 instead of
0.0117.
**Now:** repaired (`db/repair.py`); the project values restored from the
model set, which was correct throughout.
**Effect:** roughly three times the oxygen uptake before; the pO2 of 1000 %
seen earlier came from this.

### 1.6 Liquid-weight controller: no harvest below the setpoint — 3.0.1

**MATLAB:** in automatic mode the integral part kept the harvest pump running
after the weight had fallen below its setpoint, until the integral had
unwound.
**Now:** at or below the setpoint nothing leaves the reactor and the
integral starts from zero again.
**Why:** requested by the author — harvesting below the setpoint empties the
reactor further than intended.
**Effect:** none in manual mode or in the reference run (`Mode_harvest` = 0).
Test: without the change the harvest test fails.

### 1.7 Equality in phase conditions — 3.0.0

**MATLAB:** the condition "=" is stored as `=`, but the code compares with
`==` — an equality condition never fired.
**Now:** both spellings are understood.

### 1.8 No stored zero for "not measured" — 3.0.0

**MATLAB:** unused slots of a time series were written to the database as 0
— "not measured" became a measured zero.
**Now:** values that were not computed are not written; they come back as
"no value".

### 1.9 Antifoam reservoir — 3.0.1 (addition)

**MATLAB:** antifoam has no volume; `AAF` is an effect that decays.
**Now:** two parameters (`VT30`, `FT3max`) and two series (`VT3`, `FT3`)
give the antifoam bottle a level that empties at the pump rate while dosing.
**Effect:** display only — the antifoam effect does not read the reservoir,
the volume does not enter the reactor. Measured: every other series
identical.

### 1.10 Antifoam after an inoculation at time 0 — 3.1.0 (F-07)

**MATLAB:** antifoam is dosed only while `ToI != 0`, meant as "the culture
is inoculated". But `ToI` is the *time* of inoculation, and a culture
inoculated at the start (`f_InocStart`, or switched on in the very first
step) has `ToI` = 0. Its antifoam never dosed, whatever the switch said.
**Now:** the condition is the inoculation flag `inoc_occ`, which says exactly
"inoculated". The time since inoculation is computed as before.
**Why:** the switch did nothing in the most common way a run is started.
**Effect (measured, 2 h, inoculated at the start, antifoam on):**

| | `AAF` max. | mean kLa | pO2 at 2 h | antifoam bottle at 2 h |
|---|---:|---:|---:|---:|
| *E. coli* 716, before | 0 | 146.9 h⁻¹ | 29.8 % | 0.5 l |
| *E. coli* 716, now | 0.352 | 141.2 h⁻¹ | 20.3 % | 0.30 l |
| *Pichia* 519, before | 0 | 613.3 h⁻¹ | 113.9 % | 0.5 l |
| *Pichia* 519, now | 0.352 | 505.9 h⁻¹ | 98.1 % | 0.30 l |

The antifoam now lowers kLa and with it the oxygen transfer, as intended.
**Unchanged:** every run inoculated later than the start — there `ToI` > 0
and the two conditions are the same question. A test runs both conditions
side by side with an inoculation in the run and requires identical results.
The *E. coli* reference run has antifoam off; its verification record is
unchanged to the digit.

### 1.11 Each pH pump held by its own limit — 3.1.0 (F-04)

**MATLAB:** in automatic pH control the acid rate was scaled with `FT2max`,
the limit of the **alkali** pump, and the alkali rate with `FT1max`, the
limit of the acid pump. Manual mode had them right.
**Now:** each pump with its own limit, in both organisms.
**Why:** a plain swap; with two different pumps the acid pump would have
been held by the alkali pump's limit and the other way round.
**Effect:** none on any shipped data — every vessel has equal limits
(BIOSTAT ED 0.5/0.5 l/h, BIOSTAT B 1.0/1.0 l/h, the reference run
0.5/0.5), so the numbers are identical; the verification record is unchanged
to the digit. With different limits, each pump now follows its own: tested
by changing only the *other* pump's limit and requiring the working pump's
flow to stay identical — with the crossed limits it did not.

### 1.12 The respiratory quotient is corrected where it is computed — 3.1.0 (F-05)

**MATLAB:** the carbon balance divides by RQ, so a value of zero or below is
replaced by 0.0001 — but in the *previous* step's slot, at the start of the
next step. Until then the newest stored value stood at zero or below.
**Now:** the value is replaced in the step that computed it.
**Why:** what the computation used and what was shown differed. The
Variable Pool, the plot and a save made right after a step all read the
newest value — one the model never computed with.
**Effect (measured):** none on the computation. The only reader of RQ runs
after the correction and reads the previous step, so it gets the same number
either way; every series of a 600-step run is identical with the old and the
new code, RQ itself everywhere but the newest slot. How often it mattered:
in 2 h, 57 steps (*E. coli* 716) and 139 steps (*Pichia* 519) of an
inoculated run, almost every step of a run without culture. The verification
record is unchanged to the digit.

### 1.13 A pulse feed switches the manual feed off — 3.1.0 (F-10)

**MATLAB:** when a pulse feed phase starts, the log says "f_feed changed from
1 to 0", but the value is never assigned (`ParameterChangedFcn` only writes
the log line). A manual feed that was on before the pulse came back by itself
once the pulse had ended.
**Now:** the manual feed is switched off when the pulse starts, and the log
says so — only if it was on.
**Why:** the log line states what was meant, and a log that reports a change
that did not happen is wrong either way; of the two ways to make it true,
this is the one the author of the original wrote down.
**Effect (measured):** during the pulse none — the model reads `f_feed` only
without a feed phase. After it: *E. coli* 716 with a manual feed of 0.01 l/h,
a pulse of 0.02 h at 0.05 h, run to 0.11 h — 0.4 ml fed after the pulse with
the old code, none now. Without a manual feed before the pulse the run is
identical to the old code. The verification record is unchanged to the
digit (its run has no pulse).

### 1.14 The main gas switch shuts the gas in every pO2 mode — 3.1.0 (F-08)

**MATLAB:** in pO2 modes *aeration* and *gasmix* the aeration routine
returned before it looked at the main switch `f_aeration`. The controller
went on writing air and oxygen, and the switch reached only nitrogen and
CO2 — which it left unwritten, so the total became NaN, the inlet oxygen
fraction `xOGin` fell to 0 and `carry_forward` put the controller's total
back. In the other modes the total went to 0, but air and oxygen kept their
last values the same way.
**Now:** with the main switch off every gas line is 0 in every mode. The
controller still computes in *aeration* and *gasmix*, as it does whenever its
output sits at a stop.
**Why:** a switch that shuts the gas in three modes and not in two is not a
switch, and the record showed gas flowing — with a kLa computed from it —
that carried no oxygen. The PCS tab had to lock the valve in these two modes
for that reason; the lock is gone.
**Effect (measured):** 300 steps with gas, then 100 with the switch off
(*E. coli* 716, *Pichia* 519). Before, in *aeration*/*gasmix*: *E. coli*
15.8/6.0 l/min recorded, kLa 111/70 h⁻¹; *Pichia* 6.0 l/min, kLa 376 h⁻¹ —
now 0 l/min and the 2.5 h⁻¹ of the surface, as in every other mode. pO2
while the gas is off is the same to the digit: the oxygen balance saw
`xOGin` = 0 before too. What changes is the step after switching back on —
kLa is computed from the previous step's gas flow, which is now 0, so the
gas acts one step later, as it always did in the other modes. With the gas
on, every mode computes the same numbers as before; with it off in modes 0,
1 and 4 only the recorded component flows change. The verification record is
unchanged to the digit.

### 1.15 The measurements of *E. coli* follow the process — 3.1.0 (F-02)

**MATLAB:** the error of section 1.2 in *E. coli*: `pHLm`, `thetaLm`,
`pO2m` and `cS1Lm` stayed at their starting values for the whole run. No
controller of *E. coli* reads them, so the run itself did not notice; plots,
the data table, exports and phase conditions on a measured value did.
**Now:** *E. coli* calls `sensor_lag` like *Pichia*. `sensor_lag` itself
caps its step factor at 1: an explicit step overshoots once Δt exceeds τ and
diverges beyond 2 τ. With the cap, at Δt ≥ τ the sensor shows the process
value of the step before.
**Why:** a measurement that never moves is not a measurement. The cap is an
error of the port, not of MATLAB (`FEHLER.md`, F-33): *Pichia* has used the
uncapped formula since 3.0.0, and at Δt = 60 s its `pHLm` (τ = 20 s) reached
1.6·10³⁶ within two hours (measured).
**Effect (measured):** *E. coli* 716, inoculated, two hours at Δt = 2, 30
and 60 s: only the four measured series change; every other series is the
same to the digit. After half an hour at 2 s the measurement is close to the
process: `pHLm` 6.600 against `pHL` 6.605, `pO2m` 9.08 against 9.03 %;
`cS1Lm` trails the falling substrate by its 100 s lag (8.93 against 8.87 g/l).
*Pichia* 519 at the shipped Δt = 2 s: identical to the digit (the factor is
at most 0.1). At 30 and 60 s the cap acts on `pHLm`, `thetaLm` and `pO2m`
(τ = 20/20/25 s) and nothing else moves; the feed loop reads `cS2Lm`
(τ = 600 s), which the cap does not reach.
**Verification:** the four measured quantities no longer agree with the
MATLAB run, which recorded them frozen — over steps 0–903 now up to
1.2·10⁻¹ (`pHLm`), 1.8·10⁻³ (`thetaLm`), 9.1·10⁻¹ (`pO2m`) and 8.8·10⁻²
(`cS1Lm`) relative, against 10⁻¹¹ in 3.0.1. Every other quantity of the
record is unchanged to the digit. The reference test never compared the
measured quantities; the record of the translation is measured from
`tests/matlab_arithmetic.py`, which puts the original arithmetic back (see
section 1.16).

### 1.16 Values read in the step they are computed in — 3.1.0 (F-03)

**MATLAB:** in four places a value is computed at `idx` and read at `idx-1`
in the next expression, next to values of `idx` — one formula mixing two
steps:

- the P part of the *E. coli* feed controller read the control error of the
  previous step, its I and D part that of this step;
- the P part of the *Pichia* aeration controller, the same;
- `QCO2max`, the CO2 supply, was derived from the previous step's O2 supply
  `QO2max`, one line after this step's had been computed (both organisms);
- `OTRmax` multiplied the previous step's kLa with this step's oxygen
  saturation (both organisms).

**Now:** each reads the step it is computed in. Every other controller of
*E. coli* already did. A search of both models for the pattern found no
further place where one formula mixes the two steps; the controllers of
*Pichia* that read the previous step throughout and the balances that read
the previous state are consistent and left as they are.
**Why:** the value of the previous step next to values of this step is not a
modelling choice but an index slip — a 2-second delay in one term of a
formula and not in the others.
**Effect (measured):** two hours from inoculation, pO2 RMS against the
setpoint of 20 % before → after:

| Run | before | after |
|---|---:|---:|
| *E. coli* 716, pO2 via agitation (shipped) | 8.65 | 8.18 |
| *E. coli* 716, aeration | 5.18 | 5.17 |
| *E. coli* 716, gasmix | 16.41 | 16.51 |
| *E. coli* 716, manual or feed mode | 15.50 | 15.51 |
| *Pichia* 519, agitation | 93.31 | 93.29 |
| *Pichia* 519, aeration | 55.34 | 55.36 |

The fast oxygen loop answers a step earlier and differs in its phase; the
biomass after two hours is 0.4 % higher with agitation (5.830 against
5.805 g/l). The controllers: *E. coli* with a closed-loop feed (glucose
setpoint 2 g/l from 1 g/l) holds it with an RMS of 0.3290 against 0.3309 g/l;
*Pichia*'s aeration controller, which at the shipped setpoint sits at its
stop, at a setpoint of 80 % has an RMS of 10.14 against 10.26 (9.70 with the
controller fix alone — the oscillating loop does not add up). Without a
closed-loop feed and with the shipped setpoints the controller fixes change
no number.
**Verification:** `QCO2max` and `OTRmax` change the MATLAB reference run —
the oxygen loop first, through the agitation controller, and from it the pH
near the dead band of its controller, so the acid pump switches at other
steps. Over steps 0–903 the balances now differ by up to 1.5·10⁻³ (`pHL`)
instead of 2.1·10⁻⁶; the full record is in `verification_escherichia_coli.md`,
"Since version 3.1.0". The reference tests are **not loosened**: they compare
`MatlabEscherichiaColi` (`tests/matlab_arithmetic.py`), the shipped model with
MATLAB's indices put back in `_transfer_capacities` and MATLAB's lag in
`_measurements` — the two methods these fixes live in. With them the record
of 3.0.1 comes out to the digit (measured), so the rest of the model is the
verified translation.

### 1.17 The oxygen transfer rate is clamped where it is computed — 3.1.0 (F-34)

**MATLAB:** after computing `OTR(idx)` the routine clamped `OTR(idx-1)` at
zero — the same slip as the RQ of section 1.12. The newest stored value could
stand below zero until the next step.
**Now:** the value is clamped in the step that computes it, the start value
included (negative when pO2 starts above 100 %). The clamp of the previous
slot stays as a guard for a project saved by 3.0.x, whose newest stored OTR
may be negative; in a run of this version it never acts.
**Why:** as in section 1.12, a transfer rate below zero is not a value the
model means, and a phase condition or the Variable Pool reads the newest one.
**Effect (measured):** the computation is the same to the digit — every
reader takes `OTR[prev]` after the clamp (`_growth` runs before the ODE) and
nothing reads `OTR[idx]` in its own step. Before, two hours from
inoculation, the newest OTR stood below zero in 1 of 3600 steps for
*E. coli* in every pO2 mode and in 7 to 11 for *Pichia*, 355 with agitation
control; now in none. Both verification records are unchanged.

### 1.18 The liquid is held at its boiling point — 3.1.0 (F-35, F-36)

**MATLAB:** after the ODE the routine clamped `thetaL(idx-1)` at 100 °C. By
then every reader had used it — pressure, temperature controller, growth,
the Henry constants, the start value of the ODE — and the next step started
from `thetaL(idx)`, unclamped. The stored series showed 100 °C while the
model computed with more. The older MATLAB version clamped the new value
(`thetaL(end)` after appending it) and wrote "Temperature >100°C was
reached" to the log; the move to `idx`/`previdx` turned that into the
previous slot. Separately (F-36), the vapour pressure that sets the gas
pressure from 100 °C on put °C into the logarithm where the formula takes
kelvin: 15.8 bar at 100 °C.
**Now:** the value just computed is held at 100 °C, the start value too
(and with it the Henry constant and the measured temperature at the start);
a value above 100 °C stored by 3.0.x is held at the start of the next step.
The control window writes the log line again, once per boiling episode. The
vapour pressure is `log10(TL/TnG)` with `TL` in kelvin.
**Why:** water at atmospheric pressure does not get hotter than it boils, and
the original said so twice — in its older code and in its log line. The
pressure is checked against the steam tables: 1.039 bar at 100 °C and
2.02 bar at 120 °C against 1.013 and 1.985.
**Effect (measured):** with the shipped heating 100 °C is not reachable — a
setpoint of 130 °C gives 48 °C after four hours. With a jacket at 150 °C
(300 steps): before, liquid 127 °C, pressure 26.7 bar, pO2 1670 %; now
100 °C, 1.04 bar, 62 %. A start at 105 °C is now exactly a start at 100 °C.
Below 100 °C neither line is reached: twelve runs over two hours (pO2 modes
0–4, closed-loop feeds, both organisms) and both verification records are
identical to the digit.

### 1.19 A reopened project resumes with its controllers — 3.1.0 (F-12)

**MATLAB:** the database keeps parameters and time series. What a step also
reads — the integrators, filters and outputs of every controller, the time
of inoculation, flags, all in `a` — was never stored, and loading a project
initialised it afresh: every controller started from zero.
**Now:** a save also writes a snapshot of `a` at the saved step, together
with the newest value of every series the database does not keep (among them
the ODE states `xO2` and `xCO2`, F-13), into `run_stateTab`. Loading applies
it if the stored series end on that step, which they always do after a save
of this version — the last computed step is always written, whatever the
storage resolution. Project exports carry it in their manifest.
**Why:** a pause to save is not an event of the process. A controller that
forgets its integrator because the operator saved is a different experiment
from the one the operator was running.
**Effect (measured):** *E. coli* 716, Δt = 2 s, one hour, save, reopen, one
more hour, against the same two hours without a pause. Without the snapshot
(as before): agitation integrator 0.257 → 0, stirrer at the end 1425 → 450
rpm, pO2 RMS of the second hour 5.92 → 9.06, biomass 5.828 → 5.645 g/l, 42
series differ. With it: the second hour is identical to the digit, for
*Pichia* as well. A project saved before 3.1.0 has no snapshot and resumes as
before; the control window logs that every controller starts from zero.

### 1.20 *Pichia*'s stirrer integral clamped in its own unit — 3.1.0 (F-06)

**MATLAB:** with anti-windup off, the agitation controller of *Pichia*
clamped its integral to [0, `NStmax`]. The integral is normalised — the
output is clamped to [0.3, 1] and multiplied by `NStmax` only afterwards — so
the upper bound of 1500 (rpm) was in the wrong unit and never acted.
**Now:** [0, 1]. The anti-windup switch still replaces the clamp when it is
on (section 1.3), and it stays off by default, as everywhere.
**Why:** the bound is meant to keep the integral inside what the actuator
can do; in rpm it kept nothing.
**Effect (measured):** project 519, `Mode_pO2` = 1, eight hours. At the
shipped setpoint of 20 % pO2 never falls below it, the integral stays below
1 and the run is the same to the digit. At a setpoint of 115 % the integral
ran up to 120 before and stays at 1 now: the stirrer at its maximum 47 %
instead of 63 % of the time, pO2 RMS 8.11 instead of 7.54 (6.28 with the
switch on). The loop is not a good one either way — see the next paragraph.
**What the lower bound does — corrected.** The earlier description said the
bound of 0 kept a stirrer that had been driven up from coming down. Measured,
it does not: with the integral at 0 the stirrer sits at its minimum whenever
pO2 is above the setpoint. What it does is leave only the P part against the
derivative, which acts on the measurement with KD/Δt of about 27 and kicks
the stirrer to its maximum at every dip of pO2 — 18 % of the time at the
shipped setpoint. With the switch on the integral goes negative and the kicks
no longer reach (0.3 %).

### 1.21 The cooling water flow held at its maximum — 3.1.0 (F-11)

**MATLAB:** in automatic temperature control the cooling flow is
`(yC/100) · mdotCmax · 10`. The heating branch caps its output at 100 %; the
cooling branch of *E. coli* has only a lower limit at −100, written for the
negative gain its comment names (`KP = -10`) while the data carry
`KP_temp2c` = +10, and *Pichia* caps `yC` at 100 with the factor 10 after
it. Either way nothing held the flow at `mdotCmax`.
**Now:** the flow is held within [0, `mdotCmax`]. The factor 10 stays.
**Why:** a flow above its maximum is not a flow the vessel can deliver. The
factor 10 is explained nowhere — the thesis carries only the code — but it
acts as part of the gain of the slave controller, and measured without it
the loop holds its temperature worse (eight hours, RMS *E. coli* 0.128 →
0.160 K, *Pichia* 1.563 → 1.648 K). So it is kept, and called what it does.
**Effect (measured):** in a normal run the flow stays below 590 kg/h and
nothing changes — twelve two-hour runs and both verification records are
the same to the digit. Cooling from 37 to 30 °C asked for up to 8694 kg/h
against a maximum of 1500; now 1500, with the temperature practically the
same (RMS 1.812 → 1.815 K over two hours).

### 1.22 A liquid weight setpoint the vessel can hold — 3.1.0 (F-16)

**MATLAB:** the liquid weight setpoint `LWw` is 14 kg in the database, in
`Parameter Overview.xlsx` and in the thesis; the vessels hold 11 l
(`VLmax`) of a liquid of 1 kg/l. With automatic harvest the controller lets
liquid out only above the setpoint, so it never did.
**Now:** 10 kg in the defaults, every model and every project without a
recorded run — only where the value still stands at 14. A project with a
recording keeps its value, as with the feed gains of section 1.4.
**Why:** a setpoint above what the vessel can hold makes the controller do
nothing. The value 10 kg is the start volume of the *E. coli* projects, 1 l
below the maximum; chosen by the author of this port, since no source names
another.
**Effect (measured):** *E. coli* 716 with a feed of 1 l/h and automatic
harvest, four hours: before, the volume rose to 14.1 l against a maximum of
11 l and 0.6 l were harvested; now it is held at 10.1 l and 4.5 l are
harvested. Runs without automatic harvest — the reference run among them —
do not read the setpoint.

---

### 1.23 Oxygen transfer and uptake follow the dissolved oxygen — 3.2.0 (F-37)

**MATLAB:** the balance of dissolved oxygen gets two constants for the step:
the OTR and the OUR of the step before. Both are computed from the dissolved
oxygen further back still — OTR from `xOL(idx-1)`, which is `cOL` two steps
back, OUR from `cOL(idx-1)`. The transfer is thereby an explicit term with a
delay of two steps.
**Now:** the solver evaluates both at the `cOL` (and cell concentration) it
is integrating (`OxygenExchange` in `organisms/shared.py`). Everything else
they are made of stays what MATLAB used: the transfer capacity, the inlet gas
and the RQ of the step before, the substrate limit of this step. Fed the
concentrations MATLAB read, the new functions return MATLAB's OTR and OUR
(test, every step of 300, both organisms). The stored OTR and OUR are the
rates at the end of the step.
**Why:** an explicit, delayed transfer term rings from kLa·Δt ≈ 0.25 and
diverges from kLa·Δt ≈ 1 — in open loop, without any controller. The runs of
this application reach kLa 543 h⁻¹ (*E. coli*) and 615 h⁻¹ (*Pichia*), so
the oxygen balance diverged from Δt ≈ 6 s, and the step width can be set up
to 3600 s. Near oxygen limitation the uptake reacts to `cOL` with OURmax/kO,
which made it jump from step to step even at 2 s. Found while measuring the
loops for the tuning tool; it explains the open point "large step widths" of
`FEHLER.md` (pO2 at 154/209 % for Δt = 30/60 s).
**Effect (measured):** stirrer at a fixed speed, no controller, 3 h; largest
deviation of pO2 from a run at Δt = 0.5 s, in percentage points:

| Run | Δt | MATLAB coupling | now |
|---|---|---:|---:|
| *E. coli* 716, 1500 rpm | 2 s | 12.1 | 1.8 |
| | 10 s | 178 (pO2 up to 245 %) | 9.9 |
| | 30 s | 740 (pO2 up to 801 %) | 24 |
| *E. coli* 716, 450 rpm (oxygen limited) | 5 s | 13.4, OUR turns round in 212 steps | 2.6, in none |
| *Pichia* 519, 1500 rpm | 10 s | 186 | 3.8 |
| | 30 s | 825 | 10 |

With the controllers closed, the pO2 gains of the *E. coli* model (those
`tools/tune_po2.py` found at 2 s), RMS against the setpoint over two hours:

| Loop | 2 s | 5 s | 10 s |
|---|---|---|---|
| agitation, before → now | 0.25 → 0.25 | 9.42 → 0.25 | 13.6 → 0.43 |
| aeration | 0.09 → 0.09 | 10.7 → 1.08 | 17.9 → 8.38 |
| gas mixing | 0.22 → 0.13 | 9.90 → 1.33 | 16.1 → 7.69 |

*Pichia* 519 with agitation control at the shipped setpoint of 20 %: before,
the stirrer spent 41 % of the first hour at its maximum and pO2 ended at
116 % — the derivative on a ringing measurement kicked it up at every dip.
Now it rests at its minimum and pO2 ends at 78 %: the culture needs less
oxygen than the slowest stirrer brings (supply limited, as measured before).
A run costs 6 to 11 % more time (8 h at 2 s: 6.2 s *E. coli*, 7.4 s
*Pichia*).
**Verification:** changes the MATLAB reference run in the oxygen loop and,
through it, everywhere: over steps 0–903 pO2 now differs by up to 4.0
percentage points instead of 0.62, `cXL` by 7.1·10⁻⁵ instead of 5.6·10⁻⁵ —
record in `verification_escherichia_coli.md`, "Since version 3.2.0". The
reference tests are **not loosened**: `MatlabEscherichiaColi` puts MATLAB's
constants back through `_oxygen_exchange`, the method this fix lives in, and
gives the record of 3.0.1 to the digit (measured). The F-34 tests run on both
sides with MATLAB's oxygen arithmetic, since F-34 is a fix inside it.

---

### 1.24 *Pichia*: a temperature master that reaches its setpoint — 3.2.0 (F-38)

**MATLAB:** the master of the temperature cascade has `KP_temp1` = 8 and
`KI_temp1` = 0.1 1/h in both organisms — an integral time of 80 h. Its
output is added to a fixed working point of the jacket, `thetaDJ_WP` =
32 °C. *E. coli* runs at 32 °C, where nothing has to be integrated; *Pichia*
runs at 30 °C and stays at 31.5 °C.
**Now:** *Pichia*'s defaults and models carry `KP_temp1` = 130 and
`KI_temp1` = 1000 1/h. **Projects keep their values**, recorded or not, and
*E. coli* keeps 8 / 0.1 (both decided by the user); a model whose value
somebody changed is left alone. A user's database is corrected at start,
with a copy (`.pre-correction.db`), like the feed gains of section 1.4.
**Why:** the tuning tool's step test on *Pichia*'s temperature loop (first
order, gain 0.023 per K of normalised error, time constant about 470 s, dead
time about 25 s, fit 1.000) gives KP ≈ 340, KI ≈ 4900 with τc = θ. The
defaults take τc = 4θ, rounded: with τc = θ the master sits at its cooling
stop on a large step down, and its integrator has no anti-windup.
**Effect (measured):** project 519 and the late-stage model, Δt = 2, 5 and
10 s, two hours (eight for the late stage):

| Scenario | before | now |
|---|---|---|
| setpoint 30 °C | ends at 31.5–31.9 °C, RMS 1.5–1.8 K | 30.00 °C, RMS of the second hour ≤ 0.07 K, never more than 0.7 K away |
| cooling from 37 to 30 °C | does not get below 31.3 °C | 30.00 °C, undershoot 0.8 K |
| setpoint 18 °C (12 K down) | stays at 29.5–30 °C | 18.00 °C, undershoot 0.5–0.8 K, master at its cooling stop 4–5 % of the time |
| setpoint 40 °C (10 K up) | reaches 33.1–33.6 °C | 40.00 °C, overshoot 0.1 K |

In normal operation the master never reaches a stop. No shipped project and
no reference run changes.

## 2. Changes to what the operator sees (the run is the same)

| Change | Version | MATLAB | Now, and why |
|---|---|---|---|
| Acid and alkali pump in the Variable Pool | 3.0.0 | the field labelled `F_T1` showed `FT2` | each shows its own pump |
| Running and completed phases | 3.0.0 | could be edited after they had been applied | locked: a change would describe a process that did not take place |
| y-axes with a negative part | 3.0.1 | ticks on multiples of the step, so a scale from −0.1 to 0.5 had its ticks 40 px off all others | zero on a tick and round steps (µ: −0.125 … 0.5); the scales can be read across again |
| Tick labels | 3.0.1 | 0.36 labelled "0.4" (decimals from the step size) | as many decimals as the value needs |
| `AAF` | 3.1.0 | labelled "added antifoam" in litres ("added AF [l]" in the Variable Pool) | "antifoam activity", dimensionless: it lowers kLa by the factor (1 − AAF) and decays as the cells adsorb it; the reservoir's volume is `VT3` (F-17) |
| Time axis | 3.0.1 | widened by itself once the run passed *t* max | ends at *t* max; "Extend t max with the run" lets it grow |

---

## 3. Changes to the database

All of these keep the stored data; none rewrites a value of a stored run.

| Change | Version | Why |
|---|---|---|
| `processTab.end_typeID` pointed at the wrong table | 3.0.0 | 12 foreign-key violations |
| `MATCH SIMPLE` removed; foreign keys switched on per connection | 3.0.0 | SQLite has foreign keys **off** by default — the real reason cascades did not work |
| `UNIQUE (projectID, parameterID)` enforced | 3.0.0 | a parameter twice in a project |
| BIOSTAT B carried the values of BIOSTAT ED | 3.0.0 | corrected from `Parameter Overview.xlsx` |
| Log stores event type and process time | 3.0.0 | a reopened project could not rebuild its log |
| Process ids numbered per table, not per project | 3.0.0 | the second project to be saved collided with the first |
| Indexes on foreign keys | 3.0.0 | deleting a project: 22.8 s → 0.28 s (measured) |
| Creating and deleting a project in one transaction, cascade by SQLite | 3.0.0 | **the productive MATLAB database was destroyed this way**: deleting switched foreign keys off and deleted step by step without a transaction |
| Backup after every save | 3.0.0 | never implemented in MATLAB; the database was corrupted twice |
| `tmax` removed | 3.0.0 | a parameter nothing read |
| `f_FR1`, `f_FR2`, `f_FR3` removed, also from a user's database at start (copy `.pre-cleanup.db` first) | 3.1.0 | three switches in the parameter dialog that nothing read (F-09); the older MATLAB version used them for the pumps of exponential and pulse feeds, the current one replaced them with `f_feed`, `R_feed` and the phases |
| Stored resolution (one step in *n*) | 3.0.0 | file size without changing Δt |
| Data limit (5 million values) | 3.0.1 | reopening a larger project needs more memory than a laptop can be counted on to give (measured) |
| Process templates (three tables) | 3.0.1 | new |
| Run state of the saved step (`run_stateTab`) | 3.1.0 | a reopened project went on with every controller at zero (F-12, section 1.19) |
| `processTab.start_operatorID` references the operators, not the condition types; an older database is corrected at start (copy `.pre-migration.db` first) | 3.1.0 | a phase starting on "variable < value" could not be saved — operator 4 does not exist among the condition types, and the whole save failed (F-14) |
| Every computed series stored, and no other: six rows added to `variableTab` (`xO2`, `xCO2`, `xCGin`, `OTRmax`, `OURmax`, `pO2w`), 13 assignments added, 21 taken away (E. coli carried 19 Pichia series); an older database is corrected at start | 3.1.0 | `variable_handlingTab` matched neither model (F-13, F-15): ODE states were never stored, so they were missing from plot and export and a reopened run restarted them |

---

## 4. Errors of the translation itself, found and fixed

Not differences from MATLAB but mistakes of the port, listed so they are not
taken for one:

- A reopened project was inoculated again, replacing the grown biomass
  (3.0.0). MATLAB had the right check; the translation had lost it.
- Deleting an upcoming phase restarted the running one: its start time was
  overwritten and the fed-batch rate recomputed to 0 (3.0.1).
- `sensor_lag` diverged for Δt > 2 τ (F-33, 3.1.0; see section 1.15).

---

## 5. Inherited from MATLAB and still open

The errors of the original that 3.0.1 still contains are listed with their
effect in `FEHLER.md`, section 2. Fixed so far in 3.1.0: F-07 (section 1.10), F-04 (section
1.11), F-05 (section 1.12), F-10 (section 1.13), F-08 (section 1.14),
F-02 (section 1.15), F-03 (section 1.16), F-34 (section 1.17), F-35 and
F-36 (section 1.18), F-12 (section 1.19), F-06 (section 1.20), F-11
(section 1.21), F-16 (section 1.22); F-09, F-13, F-14 and F-15 are in section
3, since they change the database and no run. In 3.2.0: F-37 (section 1.23), F-38 (section 1.24). Each one that is fixed moves into this document with its
version and its measured effect.

---

## 6. Additions without a MATLAB counterpart

Short, because they change nothing MATLAB computed: the Controllers tab (P, I
and D of every loop), the PCS tab (the plant as a flow sheet, operable),
detachable tabs, settings and student view, the library for bioreactors,
organisms and models, export and import of projects and definitions, process
templates, the data limit, the stored resolution. Their use is described in
`manual.md`.

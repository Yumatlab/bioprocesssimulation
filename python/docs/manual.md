# Manual

Biofermentation Simulation 3.0 — for the people who use it.

This manual describes what the application does and how to operate it. It
assumes a basic knowledge of bioprocess engineering, but no programming. If you
want to know how the application is *built*, that is in
[`architecture.md`](architecture.md); if you want to develop it further, in
[`development.md`](development.md).

Every statement here can be checked. Where a parameter is named, it is named
the way the application and the database name it — `pHw`, `cS1Lw`, `Mode_pO2`.
To look one up, open **Project → Parameters…**.

---

## 1. What the application simulates

A stirred-tank reactor in batch, fed-batch or induction operation. Every time
step computes:

- **Mass balances** for biomass, substrates, product, dissolved oxygen,
  dissolved CO₂ and the titration agents — eighteen coupled differential
  equations, solved with LSODA.
- **Four control loops**: pH, temperature, oxygen partial pressure and liquid
  weight.
- **The feed**: manual, exponential, as a pulse, or controlled against a
  substrate concentration.
- **A phase automaton** that advances the process on conditions you define
  yourself.

Two organisms ship with it: *Escherichia coli* and *Pichia pastoris*.

The step width is `deltatsec` in the project — the organisms that ship bring
2 seconds of process time with them. The **Δt [s]** field in the control window
shows and changes exactly that value; the application takes it from the project
when it opens one, not from a default of its own. A 24-hour fermentation
computes in a few seconds.

**What the application is not:** a replacement for an experiment. It computes a
model, and a model is only as good as its parameters. Section 9 says what has
been checked against real data and what has not.

---

## 2. The first run

### Creating a project

After the start you see four buttons. **Start New Project** opens the creation
window. There you enter a name and choose a **model** from the list.

A model is the combination of an organism and a bioreactor — "Escherichia coli
in BIOSTAT ED", say. The project's complete parameter set is copied from it:
around 280 values, from the vessel geometry to the growth kinetics. That copy
belongs to the project alone from then on. If you later change the organism's
default values, that reaches **new** projects, not existing ones. This is
deliberate — it is the only thing that keeps a stored run reproducible.

### The control window

The control window opens next. Tabs on the left, the run controls on the right:

| Element | Meaning |
|---|---|
| **Run / Pause** | starts and holds the simulation |
| **Inoculate** | inoculates the vessel |
| **Parameters…** | the complete parameter set |
| **Δt [s]** | step width in seconds of process time |
| **Speed factor [x]** | how many steps per screen refresh |
| **Open Plot / Save / Exit** | plot, save, quit |

Two lamps at the top right: **Process Running** and **Inoculated**.

### Inoculating and starting

**Before** the first step, `Inoculate` is a toggle: pressed means the run starts
with cells in the vessel (`cXL0`, 3 g/l by default). Not pressed means the
vessel starts sterile.

**During** the run it is a single press: the inoculation happens in the next
step and the button goes dark afterwards.

Without inoculation nothing grows — the growth terms are tied to `f_Inoc`.
Anyone who starts the run and sees nothing happen has usually forgotten this.

---

## 3. The tabs

| Tab | What for |
|---|---|
| **Control Options** | the five control panels — the workplace |
| **PCS** | the plant as a flow sheet: what flows where, and the valves to switch |
| **Controllers** | what each controller is computing right now |
| **Variable Pool** | every state variable as a number |
| **Process Manager** | the phases of the process |
| **Log** | the record of the session |
| **Information** | project data and where the application comes from |

Five of them can be switched off under **Settings…** on the starting screen;
Control Options and Information always stay.

**A tab can be taken out into a window of its own** — for a second screen, or
to keep the flow sheet beside the panels. Right-click its tab and choose
**Detach**, or double-click the tab. The page moves into its own window and is
kept up to date there, whichever tab is in front in the main window; its tab
stays where it was and shows a **Bring back** button. Pressing that button,
closing the window or double-clicking the tab again puts the page back in its
place. Closing the control window brings every page back first. Which tabs
were detached is not remembered between sessions.

---

## 4. The control panels

Every panel is built the same way: the **mode selector** with a lamp at the top,
below it the **setpoints** (left) and **measured values** (right, grey, not
writable), below those the **switches**, and at the foot a **Parameters** button
for this loop's controller gains.

The lamp beside the mode says whether this loop is *controlling* — not which
mode is selected. The button says that.

### pH-Control

| | |
|---|---|
| Modes | `Mode_pH`: **Manual**, **Auto** |
| Setpoint | `pHw` — pH setpoint |
| Measured | `pHL` |
| Switches | `f_alkali`, `f_acid` — alkali and acid pump by hand |

In Auto mode a cascade is at work: a master controller turns the deviation into
a manipulated variable, two slave controllers drive acid and alkali. The
controller has a **hard dead band of 0.1 pH** — inside it, it does nothing. That
is not a defect; it stops the pumps from cycling endlessly.

### Temperature-Control

| | |
|---|---|
| Modes | `Mode_temp`: **Manual**, **Auto** |
| Setpoint | `thetaLw` [°C] |
| Measured | `thetaL` |
| Switches | `f_cooling`, `f_heating` |

Control is through the jacket; the model computes the cooling-water and steam
mass flows along with it.

### pO2-Control

The only loop with five modes, which is why it is drawn as a **rotary switch**.
The dot on the knob is green for a control mode and red for manual operation.

| `Mode_pO2` | Manipulated variable |
|---|---|
| **Manual** | nothing is controlled; the setpoints below apply |
| **Agitation** | stirrer speed `NSt` (limits 0.3 to 1.0 of the maximum speed) |
| **Aeration** | total aeration rate `FnG` (30 to 100 %) |
| **Gasmix** | oxygen fraction in the inlet gas `xOGin` |
| **Feed** | the feed rate — limiting the oxygen demand through the substrate |

Fields: `pO2w` [%] setpoint, `NStw` [1/min] stirrer speed, `FnGw` [l/min]
selected aeration rate, `FnAIRw` [l/min] air, `FnO2w` [l/min] pure oxygen.
Which field is active depends on the mode; the rest go grey.

> **pO2 above 100 % is not an arithmetic error.** The probe is calibrated
> against air. Aerating with enriched oxygen can take you above it — 124 %
> measured at 15 l/min air plus 1 l/min O₂. That is physically correct.

### Liquid Weight

| | |
|---|---|
| Modes | `Mode_harvest`: **Manual**, **Auto** |
| Setpoints | `LWw` [kg] liquid weight setpoint, `FHrelw` [%] harvest rate |
| Switches | `f_harvest` |

### Feed Control

| | |
|---|---|
| Modes | `Mode_feed`: **Manual**, **Closed loop** |
| Setpoints | `cS1Lw` [g/l] substrate setpoint, `FR1w` [l/h] pump rate |
| Read-only | `FR1max` [l/h] maximum pump rate of the reservoir |
| Switches | `f_feed` — the pump |

If the organism has several reservoirs, a selector **R1 / R2** stands above
them; the parameter behind it is `R_feed`.

> **The mode chooses *how* to pump — the switch, *whether*.** With `f_feed`
> off, nothing happens whatever mode is selected. The controller does not even
> compute. This is the most common cause of "the feed controller does nothing".

In closed-loop mode a PID controller drives the pump so that `cS1L` is held at
`cS1Lw`. It can only add, not remove: if the substrate concentration is
**above** the setpoint, the pump stands still until the organism has used up
the excess.

### Anti-windup

Three of the panels carry a switch at the foot of their **Parameters** dialog:
pO2-Control, Liquid Weight and Feed Control.

**What it does.** An integrator keeps adding up the deviation. While the
manipulated variable already sits at its limit — the pump at its maximum, the
stirrer at its ceiling — adding more changes nothing in the process but does
change the controller: the integral runs up, and when the deviation finally
turns round the controller keeps pushing the wrong way until it has unwound
again. With the switch on, the integral stops growing exactly while the output
is at its limit and the deviation would push it further out, and it resumes the
moment the deviation turns.

**Off is the default, in every project.** The integrator that runs on is the
structure of the MATLAB version, and the verified reference run was recorded
with it. Switching this on changes the numbers — deliberately.

**It is `cyclic`**, so it can be thrown during a run. That is the interesting
way to use it: open the **Controllers** tab, watch the I bar of one loop grow
while its manipulated variable is stuck, and throw the switch.

Two panels have no switch, for two different reasons. **pH-Control** has no
integrator at all — it is a P controller with a dead band. **Temperature-Control**
has one, but its output never comes near the stops of the split range: measured
between −2.3 and +3.2 over a two-hour batch against a setpoint 12 K away, on a
loop whose stops sit at −10 and +10000. There is nothing there to wind up, and a
switch that changes nothing would only suggest otherwise.

**For *Pichia* the switch does more than hold an integrator.** With the switch
off, its stirrer controller clamps the integral to [0, 1] — a clamp from the
MATLAB source, whose upper bound was written in rpm until version 3.1.0. Held
at 0, the integral leaves only the P part against the derivative, which kicks
the stirrer to its maximum at every dip of pO2. With the switch on the
integral may go negative, the kicks no longer reach, and pO2 ends at 78 %
instead of 109 % on the shipped Pichia project. Neither reaches the 20 %
setpoint — see section 10.

---

## 5. How a process runs: phases

The **Process Manager** shows the process as a row of phases with arrows
between them. Each phase has a name, a type, a start and an end condition, and a
status lamp.

### The five phase types

| Type | What happens when the phase starts |
|---|---|
| **Manual** | nothing; the phase only waits for its end condition |
| **Update Parameter Set** | the stored parameter values are applied |
| **Exponential Feed** | the pump rate grows as `FR = FRj · e^(qXpX1w·(t−tj))` |
| **Pulse Feed** | the pump runs at `FR1max · kR1`; a manual feed that was on is switched off and stays off after the pulse |
| **Stop** | the run is halted |

### Conditions

**Start**: "End of previous phase", a variable condition (`cXL > 5 g/l`), or
"Batch end" — detection of substrate exhaustion through the rise in pO2.

**End**: "Next phase condition", a variable condition, or a timer.

### What a phase offers in parameters

The **Parameters…** button in the phase dialog shows different things depending
on the type:

- **Update Parameter Set**: every parameter that can be changed during a run —
  setpoints, modes, flags, controller gains.
- **Exponential Feed**: the five values the rate is computed from, for this
  phase's reservoir.
- **Pulse Feed**: `kR1` and `FR1max`.
- **Manual** and **Stop**: nothing, the button stays disabled.

Only what you actually change is stored. An untouched field means "leave it as
it happens to be then" — not "set it to this value".

**A flag is a switch, not a number.** Every parameter the database marks as a
switch — `f_acid`, `f_feed`, `f_harvest`, `f_O2` and the rest — is drawn as one
in both parameter dialogs, with Off and On beside it, and the list of changes
reads "f_acid: Off → On". The five `Mode_…` parameters are drop-downs with the
mode names, as they have been. Everything else is a number in a field.

> **A running or completed phase can no longer be edited.** The automaton has
> already read its conditions and applied its parameters; a change afterwards
> would describe a process that did not take place that way.

The **arrow** between two panels forces the transition to the next phase without
waiting for the condition. It is only active after the running phase.

Editing phases is only possible while the process is **paused**.

### Process templates

A process that took an afternoon to get right can be stored and used again.

**Saving.** **Process → Save process as template…** — or **Save as
template…** at the bottom right of the Process Manager — asks for a name, a description and an author and
shows the phases that will be stored. The template belongs to the **model** of
the project (organism and bioreactor): every project of that model can load it,
projects of other models do not see it. A template of the same name is
replaced only after you confirm it. Saving works while the process runs; it
changes nothing in the run and does not save the project.

What is stored is the **plan**: type, name, reservoir, start and end condition
and the parameters of each phase — no status and no times. A timer keeps its
duration. A feed phase that has run also carries what it computed at its start
(`t1j`, `cXL1j`, `FR1j`); those are results of that run and are not stored.
**A feed phase without settings of its own** — none of its five or two
parameters entered in the phase — takes them from the project it runs in. The
save dialog says so for every such phase.

**Loading.** **Process → Load process template…** — or **Load template…**
beside it —
lists the templates of the model with their description and a preview of the
phases; there you can also rename or delete one. Loading is possible only
while the process is **paused**. A template that does not fit the project — a
reservoir the organism does not have, a parameter the model does not know — is
refused, and the message names every reason.

If the project has phases that have not started, you are asked:

- **Append** — the template follows all existing phases.
- **Replace** — the phases that have not started are removed and the template
  follows the last one that has. You are asked a second time, with the names of
  the phases that go.

**Running and completed phases always stay**, in either case. If the running
phase ends with "Next phase condition", replacing changes the phase after it —
and with it when the running one ends; the question says so. The loaded phases
appear as upcoming and can be edited like any other phase; they are saved with
the project.

Templates can be switched off for a course — see "Process templates" under
section 9.

---

## 6. The plant at a glance: the PCS tab

The PCS tab (*process control system*) draws the bioreactor as a flow sheet:
the reactor in the middle, the gases top left, acid, alkali, antifoam and the
substrate reservoirs below, cooling and heating water on the right and the
harvest vessel at the bottom. The symbols follow the plant's R&I diagram.

**What the lines say.** A line that carries something is thick, coloured by
its medium, has an arrow where it enters its target and its flow written next
to it — in the same unit and with the same digits as the Variable Pool.
Cooling and heating water are shown in g/h; a large value is written whole
("68 128 g h⁻¹"). While the process runs, light dashes move along every live
line; while it pauses, nothing moves. An idle line is thin and grey. Colour is
never the only sign: thickness, arrow and number say the same thing.

**What the elements say.** A filled symbol runs or is open, a hollow one
stands or is shut. A pale symbol with a small **A** belongs to a controller
right now — the acid pump in automatic pH control, for example. It cannot be
clicked, it follows what actually flows, and its tooltip names the controller.
Every other element belongs to you: **a click switches it at once**, exactly
as the matching switch in Control Options does, and both always show the same
position. Every click is written to the log as a parameter change.

**Beside the reactor** stand the stirrer speed, pH, pO₂ and temperature — the
same values the panels show as actual values. The reactor and the reservoirs
show their filling level; the broth turns beige as the cells grow (and green
with the product for *Pichia pastoris* — a choice for the eye, not a
measurement). While the process runs, the impeller turns, the gas dashes
carry on down the lance to the sparger ring, and bubbles rise from the ring;
with the stirrer turning they are carried round a little on their way up.

**The harvest vessel shows everything harvested so far**, in litres. It has
no level, because its size is in no table. The number is not added up step
by step but follows from the volume balance — what went into the reactor
from the start and the reservoirs, less what is still there — so it stays
exact after a project has been saved with a coarser resolution and reopened.

**Three things to know:**

- Cooling and heating water run into the **double jacket** on the right of
  the reactor; the jacket takes the colour of what flows through it.
- In manual temperature control the heater is electric: no heating water
  flows, and the heating line shows the electrical power instead
  ("10 000 W") while the heating is switched on. Cooling water by hand shows
  its flow from the next computed step on — a paused process computes none.
- With the aeration valve shut, no gas flows in any pO2 mode. The gas lines
  whose valves are open stand full of gas up to the manifold, and the line
  from there up to just before the aeration valve too — drawn in the gas
  colour, without arrow, reading or moving dashes, because nothing passes.
- After reopening a project, cooling and heating show no flow until the first
  step has been computed — they are not stored.
- The main aeration valve is yours in every pO2 mode. In *gasmix* and
  *aeration* the controller sets air and oxygen; shutting the main valve
  stops both (before 3.1.0 it did not, and the valve was locked there).

The arrangement is a text file like the panel layout: **Settings → PCS
layout…** creates `pcs.yaml` next to the database and opens it. Positions are
fractions of the sheet, so it scales with the window.

---

## 7. Understanding the controller: the Controllers tab

The application computes the P, I and D terms of every controller in every
step — and in the MATLAB version it showed none of that. Anyone who saw pO2
oscillate did not see the I term running up, and that is usually the
explanation.

The tab shows, per loop, setpoint, measured value, deviation, the three terms as
signed bars on a shared scale, the gain and the manipulated variable.

**This is the most useful tool for learning control behaviour.** A controller
whose I bar keeps growing while the manipulated variable sits at its limit is in
windup — it will keep pushing the wrong way long after the deviation has changed
sign.

### Tuning a controller

**Tune…** under a loop on this tab, or **Settings → Tune controllers…**, opens
the tuning tool for that loop. It never touches the running process: every
curve it draws is a forecast — a copy of the process, made the moment you ask,
computed ahead in the background. The process runs on or stays paused as it
was.

- **Sliders.** One per gain, logarithmic, three decades either way around the
  value the process has. Next to it the exact number (type into it to go
  beyond the slider's ends) and **off** — a part that is switched off is
  zero, which a logarithmic slider cannot show. The sign is fixed: the
  pO2-driven feed has negative gains on purpose. The forecast is computed when
  you let go of a slider, not while you drag it.
- **Forecast.** *Carry on* lets the process run into its own disturbances
  (growth, feed, phases); *Setpoint step* moves the setpoint by the amount
  given at the start, which is what shows a loop's character. Horizon 15 min
  to 2 h. The grey curve is the process with the gains it has, the blue one
  with the sliders, both from the same copy. Below them the controller
  output with its stops, and the numbers side by side: integrated and largest
  error, overshoot, settling time, output travel, time at a stop. None of
  them is "the best": less error costs travel.
- **Suggest.** A step test on a copy — the loop opened, its output stepped,
  the answer measured against a copy without the step — gives the process's
  gain K, time constant T and dead time L. SIMC (Skogestad) turns them into
  a PI setting; the D part is proposed off. **τc** is how fast the closed loop
  is to answer: empty means as fast as the dead time allows; larger is
  gentler. The proposal fills the sliders and the forecast shows what it does.
- **No proposal**, with the reason, where a rule would pretend: pH (a P
  controller with a dead band, in effect a switch); a loop that does not act
  in the current mode (shown grey); a setpoint the output cannot reach over
  its whole range (Pichia's stirrer at 20 % — the slowest stirrer already
  brings more oxygen than the culture needs); a step response that has
  neither the shape of a first-order process nor of an integrator.
- **At a stop.** Sitting at a stop with either setting means the setpoint is
  out of reach and no gains change that. Sitting there only with the sliders
  means they are too strong — raise τc.
- **Apply** writes the sliders into the process as an ordinary parameter
  change, in the log like any other. **Save as model default…** asks, then
  stores them in the model: projects created from now on start with them,
  none that exists changes — the open one neither.

The step width belongs to the gains. A setting found at Δt = 2 s does not
carry to 10 s; the dead time grows with the step, and the step test measures
it at the step width of the project. What a proposal brought on the shipped
projects is measured in `Projektplan_Regleroptimierung.md` (phase 6): a lot
where the gains do not fit (Pichia's temperature: 1.53 → 0.11 K RMS; aeration
at 5 s, gas mixing at 10 s), a starting point where they were searched for
this very step width, and too much for Pichia's methanol feed with τc left
empty. Since 3.2.0 a new Pichia project starts with temperature gains found
this way; projects created before keep the old ones.

---

## 8. Evaluating

### Plot

**Open Plot** (Ctrl+G) opens a plot window that follows the run. Several windows
at once are possible. Under **Plots → Open plot from template** are stored
combinations of axes and curves.

**The time axis ends at Max** (Variable Limits → Time Axis), also when the run
goes on past it. Tick **Extend t max with the run** to let the axis grow with
the process time instead. While it is ticked, Max is locked and keeps its
value; untick it, and the axis ends at Max again. The box belongs to the plot
window and is not stored in the plot template.

All y-axes have the same number of divisions, so their ticks stand at the
same heights and a value can be read across from one scale to the next. When
an automatically scaled curve dips below zero — µ just after inoculation, for
example — its axis is extended downwards by whole divisions, with zero on a
tick: µ then runs from −0.125 to 0.5 in steps of 0.125 rather than from −0.1
to 0.5 with its ticks out of line with the others.

### Data table

**Export → Open data table** (Ctrl+T) shows every time series as a table.

### Export

**Export → Export project…** (Ctrl+E) writes the run into readable files: CSVs
for people — phase type, status and unit spelled out rather than numbered — and
beside them a manifest `project.yaml`, which the application itself can read
back in.

---

## 9. Saving, closing, setting up

### Saving

**Save** (Ctrl+S) writes parameters, time series, phases and the log in **one**
transaction and then places a backup copy next to the database. The database is
not touched during the simulation: read once when the project opens, write once
at the end.

### Closing

Every way out of a project leads through the same dialog: name, author,
description, the stored resolution, and then **Save**, **Discard**, **Delete**,
**Export** or **Cancel**. Export does not close the dialog — a decision about
the project is still due. Deleting asks a second time.

The field **"Store one point per … steps"** is preset from the setting under
**Settings…** and can be changed here for this one run; the text beside it says
what the value means at this Δt. See "Stored resolution" below.

Only one project is ever open at a time.

### Three text files next to the database

They sit next to the database and can be changed with any editor:

| System | Location |
|---|---|
| macOS | `~/Library/Application Support/Biofermentation Simulation/` |
| Windows | `%APPDATA%\Biofermentation Simulation\` |
| Linux | `~/.local/share/biofermentation/` |

The environment variable `BIOFERMENTATION_DB` overrides the location — which
lets two installations run side by side without sharing a database.


| File | What for |
|---|---|
| `style.qss` | colours, spacing, fonts |
| `control_options.yaml` | arrangement of the control panels and the kind of mode selector |
| `pcs.yaml` | arrangement of the flow sheet in the PCS tab |
| `settings.yaml` | which tabs appear, student view, process templates, refresh, stored resolution |

**Settings → Panel layout…** in the control window creates `control_options.yaml`
and opens it, **Settings → PCS layout…** does the same for `pcs.yaml`. A faulty file never throws the tab away: the application takes the
fallback arrangement and writes the reason into the log.

### Library

**Library…** on the starting screen manages organisms, bioreactors and models,
and imports or exports the first two. A copy of an organism with different
values is a new organism and needs no Python — the copy takes the kinetics from
its template.

**Important:** a new organism or vessel can only be selected once a **model**
exists for it. That is what the **Make selectable…** button is for — or the
**Models…** entry.

#### Models

A model is an **organism in a vessel**. It is what a project is made from: when
a project is created, the application copies the model's parameter set into it,
and from then on the project has its own. Exactly these two copies make a stored
run reproducible — and they are also why a change to a model reaches **new
projects only**.

Under **Library → Models…** the list is on the left, the model on the right:

- **New model…** — pick organism and vessel, name suggested. The parameter set
  is the union of both; where both name the same parameter, the vessel wins.
- **Duplicate…** — a copy *with the values as they are now*. This is how to make
  variants, for example a model with different controller gains for an exercise.
- **Delete…** — only if no project was created from it. The parameter values go
  with it; organism and vessel stay.
- **Name, description and every value** can be edited. The filter field above
  the list helps: a model carries around 250 parameters. A tooltip says for each
  one whether the value comes from the organism or from the vessel.

**Organism and vessel themselves cannot be swapped.** They are not two more
fields, they are what the model is made of — a swap would leave values from a
vessel the model no longer names. A different pairing is a different model.

### Untying the refresh rate from Δt

Under **Settings…** there is the check box **"Tie the refresh rate to Δt"**.
Ticked — the default — the application computes one step per tick: a speed
factor of 1 then runs in real time, whatever Δt is set to.

Untick it and the field below becomes active and sets the pace. **This changes
the speed as well:** at Δt = 10 s and a 2 s refresh the process advances ten
seconds per tick but ticks every two — the run is five times faster than
reality. The ratio of Δt to refresh *is* the factor.

In short: **Δt decides how finely it is computed, the refresh how often you see
it.** How much of it ends up in the file is a third question — the next section.

### Stored resolution

A 14-hour run at Δt = 2 s is 25,200 time points and, times 56 variables, about
1.44 million measured values. That is why projects grow large.

**Raising Δt is the wrong lever for it.** The controllers are tuned for
Δt = 2 s, and a larger Δt makes control measurably worse: the pO2 deviation
(RMS) is 9 at Δt = 2 s, 37 at 20 s and 121 at 60 s. You would get a smaller file
and a different process.

So **Settings…** has the group **Stored resolution** with the field **"Store one
point per … steps"**:

- **1 step** — the default, everything is stored.
- **5 steps** — every fifth time point is stored, so at Δt = 2 s one every
  10 seconds. The file becomes about five times smaller.

**The run itself is unchanged.** Every step is computed, controlled and
plotted; only the writing is thinned. The last computed step is always stored
whatever the value is — otherwise a resumed run would not start where it
stopped.

**The value can be changed again when saving.** The closing dialog carries the
same field, preset from the setting. That is the only moment at which anybody
knows how long the run actually turned out to be. The check box **"Offer this
again in the closing dialog"** takes that question away: unticked, saving uses
the value set here without asking — one decision for a whole course instead of
one per student.

**What a thinned project shows when loaded:** exactly the points that were
stored. Plot, data table and export then have the coarser resolution — the steps
in between were not lost, they were deliberately not written. The resumed run
computes at the full Δt again. If you need a run for an evaluation, leave the
value at 1.

### The data limit

A project can hold at most **5 million stored values** (time points times
stored variables). That is 48 hours of *E. coli* at Δt = 2 s with every step
stored, 37 hours of *Pichia*, and ten times as long with one step in ten.

The number is not a limit of the database — SQLite would take terabytes. It is
what reopening costs: the application needs about 300 bytes of memory per
value while it reads a project back, so a project at the limit needs about
1.5 GB, and saving it takes about a quarter of a minute (both measured on the
development machine; a slower computer takes longer).

- **At 90 %** the run pauses and asks. Save the project. You may then continue,
  and the question does not come again in this window; if you stay paused,
  **Run** asks once more.
- **At 99 %** the run stops and cannot be started again. Save the project.

The count uses the stored resolution from **Settings…**, the one the window
was opened with. A coarser resolution chosen only when saving is not known
beforehand, so the warning comes early rather than late.

### When the file stays large after deleting

Deleting a project does not make the database file smaller. SQLite marks the
pages as free and keeps them for its own later use, so a file that has held a
term of long runs stays the size of the largest it ever was — measured here:
119 MB with not a single project left in it.

**Load Project → Compact Database…** rebuilds the file and gives that space
back. The size line at the top right of that window says how much is at stake
("78.88 MB, about 78.31 MB of it unused space from deleted projects"), and the
question before it repeats the two things worth knowing:

- **Nothing in the database changes** — no project, no parameter, no measured
  value. Only the number of pages the same content sits on.
- It takes a few seconds, the application waits for it, and a copy of the file
  is written next to it first (`SimulationAppDB.pre-vacuum.db`).

Measured on a file bloated to 82.7 MB: 0.6 MB afterwards, 0.06 s.

### Student view

**Settings…** can lock the run controls: Δt stays visible but unchangeable, and
the speed factor disappears entirely. A run everybody started with the same step
width is comparable. When it is active, the window title says so.

### Controller tuning on or off

**Settings… → Controller tuning** decides whether the tuning tool is offered.
Unticked, neither the Settings menu nor the Controllers tab leads to it, for
a course in which the gains are to be found by hand. A course setting, not a
lock.

### Process templates on or off

**Settings… → Process templates** decides whether the Process Manager offers
saving and loading templates. Unticked, the **Process** menu and both buttons
are gone, so students design their process from scratch instead of loading a
finished one. Templates already stored stay in the database. Like the student
view this is a course setting, not a lock: `settings.yaml` is a text file.

---

## 10. What has been checked, and what has not

Honesty about the limits is part of a simulation tool.

**Verified: the *E. coli* model.** Against a reference run of the MATLAB
application. Across the batch phase, biomass, substrate, pH and temperature
agree to ≤ 1.5·10⁻⁶, the liquid volume to 5.5·10⁻¹⁴. The comparison reaches into
the fed-batch phase and therefore also covers the exponential feed and one phase
transition. The details, and the reason why this needs a time window rather than
a global tolerance, are in
[`verification_escherichia_coli.md`](verification_escherichia_coli.md).

**Not verified: the *Pichia* model.** The only available reference run is 14
months older than the model source and does not reproduce its kLa formula. The
translation follows the source line by line and is backed by structural and
plausibility tests — but that is not a verification, and it is not presented as
one.

**Unchecked in detail:** `Mode_pH` = Manual, `Mode_temp` = Manual and
`Mode_pO2` = Aeration / Gasmix / Feed. The reference run does not use them. The
pulse feed is only tested structurally.

**Two corrections to *Pichia*, both deliberate and both measured.** Its
closed-loop feed used to do nothing at all, for two reasons that compounded.

The gains of the methanol loop were, digit for digit, those of the pO2 feed
controller — negative, which is right there and inverts a substrate loop: too
little methanol gives a positive error, a negative output and a pump that stays
shut. They are now measured values (1 / 5 / 0.005): over eight hours the loop
holds `cS2L` at 1.38 g/l against a setpoint of 1.5 with the pump never once at
a stop. **A project you created earlier keeps its own gains** — that is the
same rule every default follows — so to get the new ones, create a new project.

And the loop reads the *measured* concentration, which used to stand still: the
first-order lag converted the step width twice, so a step closed 2.6·10⁻⁹ of the
gap between the true value and the measured one. That is the MATLAB original's
own arithmetic. *Pichia* was changed first, because its feed reads a measured
value; *E. coli* followed in version 3.1.0. The measured series of a run —
pH, temperature, pO2 and the substrates — follow their process with their
time constants, in both organisms. A run made with an earlier version shows
the *E. coli* ones standing at their initial value. The reasoning is in
`docs/changes_from_matlab.md`, sections 1.2 and 1.15.

**What this does not fix: pO2.** With the shipped gassing — 8 l/min air plus
1 l/min oxygen into eight litres — the vessel delivers more oxygen at the
stirrer's lowest speed than the culture takes up, so pO2 settles around 46 %
against a setpoint of 20 % and the stirrer sits at its floor. Eight sets of
controller gains across three orders of magnitude give the same result to the
decimal: there is nothing to tune, the loop has no operating point. What helps
is the process, not the controller — 4 l/min of air without pure oxygen brings
pO2 to 24.8 %, and a setpoint of 60 % is reachable with the gassing as it is.
`python tools/tune_pichia.py` prints every one of these measurements.

**Every computed series is stored since version 3.1.0.** Before, some were
not — among them the offgas fractions `xO2` and `xCO2`, which are states of the
model — so they were missing from plot, data table and export, and a reopened
project started them again from their initial values. A save also keeps the
state of the run at its last step, every controller included, so a reopened
project goes on exactly where it stopped. A project saved by an earlier
version cannot: its controllers start from zero and the series it did not
store from their initial values, and the log says so when it is opened. Its
history of those series stays empty.

---

## 11. When something does not work

| Observation | Likely cause |
|---|---|
| Nothing grows | not inoculated — `Inoculate` |
| The feed controller does nothing | `f_feed` is off |
| A controller does not act | the mode is **Manual** |
| A setpoint cannot be changed | the parameter is only read at the first step (`reading_rate` = `once`) |
| The window is wider than the screen | Control Options scrolls; or use a narrower arrangement in `control_options.yaml` |
| The pH barely moves | dead band of 0.1 pH |

The **Log** is the first place to look. It records phase transitions, parameter
changes and errors with clock time and process time. The "Include operations"
filter additionally shows what was done with the application itself — plot
opened, process paused.

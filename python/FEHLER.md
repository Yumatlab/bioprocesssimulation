# Fehlerliste

Bekannte Fehler der Anwendung, mit Herkunft, Wirkung und Stand. Ziel des
Anwenders (18.11.2026): **Fehler aus MATLAB werden nicht übernommen und nicht
unbehoben gelassen.** Diese Datei ist die Liste, an der das abgearbeitet wird.

Regeln für Einträge:

- **Eine Nummer bleibt**, auch wenn der Fehler behoben ist; behobene wandern
  in den unteren Teil.
- **Herkunft** ist eine von: *MATLAB* (im Original so, bei der Portierung
  bewusst mitgenommen), *Portierung* (beim Übersetzen entstanden), *Daten* (in
  einer mitgelieferten Datenbank).
- **Wirkung** sagt, ob gemessen oder nur gelesen. Nichts wird behauptet, was
  nicht nachgelesen oder gemessen ist.
- Die ausführliche Begründung steht in `CLAUDE.md`; hier steht, was zu tun ist.

---

## 1. Warum MATLAB-Fehler bisher drin sind, und wie sie herauskommen

E. coli ist gegen einen echten MATLAB-Lauf verifiziert (Schritte 0–903,
`docs/verification_escherichia_coli.md`). Diese Verifikation beweist, dass die
Übersetzung stimmt — **gerade weil** sie die Rechenfehler des Originals
bitgenau mitrechnet. Wer sie behebt, ändert genau die Zahlen, die verglichen
werden.

**Entschieden am 18.11.2026 (Anwender):** kein Kompatibilitätsschalter,
sondern ein abgeschlossener, verifizierter Stand und danach saubere
Behebungen.

- **Version 3.0.1 ist der verifizierte Stand**, mit allen MATLAB-Fehlern
  dieser Liste. Ihr Verifikationsprotokoll steht gemessen in
  `docs/verification_escherichia_coli.md` („Record for version 3.0.1"), der
  Stand ist als Tag `v3.0.1` im Repository und jederzeit nachprüfbar.
- **Ab Version 3.1.0 werden die Fehler behoben.** Jede Behebung kommt mit
  Version, Grund und **gemessener Wirkung** nach
  `docs/changes_from_matlab.md`, und ihr Eintrag hier wandert nach „Behoben".
- **Der Referenztest** wird bei einer Behebung, die verglichene Größen ändert,
  für genau diese Größen angepasst — mit Verweis auf den Eintrag hier und auf
  das Protokoll von 3.0.1. Er wird nicht gelockert, um grün zu bleiben.

Pichia ist nicht verifiziert (kein Referenzlauf aus der aktuellen Quelle);
dort wurde schon vorher ohne diesen Umweg korrigiert, wie bei F-01 und
`sensor_lag`.

---

## 2. Offen

| Nr. | Fehler | Herkunft | Organismus | Wirkung | Vorschlag |
|---|---|---|---|---|---|
| F-32 | **PySide6 6.12.0 lässt den Interpreter abstürzen**, wenn Fenster abgebaut werden, deren Schaltflächen an ein `lambda` gebunden sind, das das Fenster festhält: „Fatal Python error: bool_dealloc: deallocating True or False" — ein Referenzzählerfehler in der Erweiterung, der sich je abgebautem Fenster aufsummiert. Unter Python 3.11 sind `True`/`False` nicht unsterblich | Fremdbibliothek | — | gemessen (18.11.2026): alle Tests bestehen, der Prozess endet mit Exit-Code 134/139 (Linux-CI, macOS). Nachgestellt: 30 × „Load Project" auf- und abgebaut → Absturz; mit 6.11.2 und 6.11.3 nicht. Eingegrenzt auf die Verbindung `compact_button.clicked → lambda: self.compact()` in `SelectProjectWindow`; ein gleich gebautes Minimalbeispiel stürzt auch nach 5000 Fenstern nicht ab, das Muster allein reicht also nicht. 28 solcher Verbindungen im Code | **umgangen**: `PySide6<6.12` in `pyproject.toml`. **Nachgemessen 30.11.2026** (Stand 3.1.0, `c599b70`, eigene Umgebung, Python 3.11.9): 6.12.0 ist weiter die neueste Version; `tests/test_gui.py` allein 44 bestanden, Exit-Code 139, ganze Suite 1072 bestanden, 1 übersprungen, Exit-Code 139. Mit 6.11.3 dieselbe Suite Exit-Code 0. Sperre bleibt. Aufheben, sobald eine neuere Version mit `tests/test_gui.py` allein und der ganzen Suite mit Exit-Code 0 durchläuft. Beim Wechsel auf Python ≥ 3.12 wäre der Absturz vermutlich weg (unsterbliche `True`/`False`), der Zählerfehler nicht |

---

## 3. Behoben

| Nr. | Fehler | Herkunft | Behoben | Wie |
|---|---|---|---|---|
| F-38 | **Pichias Temperaturregler erreichte seinen Sollwert nicht.** Der Master der Kaskade hat `KP_temp1` = 8 und `KI_temp1` = 0,1 1/h — eine Nachstellzeit von 80 h. Sein Ausgang sitzt auf dem festen Mantelarbeitspunkt `thetaDJ_WP` = 32 °C; E. coli fährt 32 °C und merkt nichts, Pichia fährt 30 °C und blieb bei 31,5 °C (RMS 1,5 K). Ein Sollwertsprung von 12 K nach unten wurde gar nicht verfolgt (Ende 29,7 °C gegen 18) | Daten (MATLAB-Datenbank) | **3.2.0** | Gefunden mit dem Reglerwerkzeug (Phase 3, Sprungversuch: Strecke 1. Ordnung, R² 1,000). Pichia-Vorgaben und -Modelle jetzt `KP_temp1` = 130, `KI_temp1` = 1000 1/h (SIMC, τc = 4θ, gerundet), über `repair.correct_pichia_temperature_gains`, beim Start auch in älteren Datenbanken (Kopie `.pre-correction.db`). **Entscheidung des Anwenders (01.12.2026):** nur Pichia, Projekte behalten ihre Werte (auch ohne Aufzeichnung), ein von Hand geänderter Modellwert bleibt. τc = θ (KP 340, KI 4900) unterschwingt den 12-K-Sprung um 2,5 K, weil der Master am Kühlanschlag steht und sein Integrator kein Anti-Windup hat; mit 4θ 0,5–0,8 K. Gemessen (519 und Spätphase, Δt 2/5/10 s): 30,00 °C, Abkühlen 37 → 30 °C mit 0,8 K Unterschwingen, Sprung auf 40 °C mit 0,1 K Überschwingen; im Normalbetrieb nie am Anschlag. Kein mitgeliefertes Projekt und kein Referenzlauf ändert sich |
| F-37 | **Die Sauerstoffbilanz war explizit gekoppelt.** OTR wurde aus `xOL[prev]` gerechnet (also aus `cOL` zwei Schritte zurück), OUR aus `cOL[prev]`; beide gingen als Konstanten in die ODE des nächsten Schritts. Ein expliziter, um zwei Schritte verzögerter Stoffübergang: schwingend ab kLa·Δt ≈ 0,25, instabil ab ≈ 1 — im offenen Kreis, ohne Regler. Bei kLa bis 543/615 h⁻¹ (E. coli/Pichia) also instabil ab Δt ≈ 6 s; nahe der Sauerstofflimitierung sprang OUR schon bei 2 s | MATLAB | **3.2.0** | Gefunden in Phase 0 des Reglerwerkzeugs (01.12.2026). `OxygenExchange` in `organisms/shared.py`: der Löser wertet OTR und OUR beim `cOL` (und `cX`) aus, das er gerade integriert; alle übrigen Eingänge sind die, aus denen MATLAB OTR und OUR rechnete (Test: mit MATLABs Konzentrationen gefüttert, MATLABs Werte, jeder Schritt). Gespeichert werden die Raten am Schrittende. Naht `_oxygen_exchange`, Original in `tests/matlab_arithmetic.py` (Protokoll 3.0.1 auf die Stelle). Gemessen (offener Kreis, Abweichung pO2 von Δt = 0,5 s): E. coli 1500 min⁻¹ bei 2/10/30 s vorher 12/178/740, jetzt 1,8/9,9/24 Punkte; O2-limitiert (450 min⁻¹, 5 s) OUR-Zickzack 212 → 0. Geschlossen mit den Modellverstärkungen, Rührer RMS bei 5/10 s 9,42/13,6 → 0,25/0,43. Pichia 519 (Rührer, 20 %): vorher 41 % der Zeit am Maximum und pO2 116 %, jetzt am Minimum, 78 % — das „Zweipunktverhalten des D-Anteils“ aus Phase 0 war dieser Fehler. Rechenzeit +6 bis 11 % |
| F-17 | `AAF` hieß „added antifoam [l]" (Variable Pool: „added AF [l]"), ist aber die Antischaum-**Wirkung**, dimensionslos | MATLAB | **3.1.0** | Aus den Formeln geklärt (die Arbeit enthält nur den Quelltext): `AAF` mindert kLa um `(1 − AAF)` und beschleunigt den Schaumabbau mit `AAF/tauF0` [1/h] — beides nur für eine reine Zahl sinnvoll; sie klingt ab, weil die Zellen sie adsorbieren (`−cXL/KAF·AAF`). `VAF^(TON/Ttast)` ist **keine** sich leerende Vorlage, sondern die Modellannahme, dass jede weitere Zugabe schwächer wirkt (Parametertext „Activity decline due to antifoam addition", `VAF` = 0,975); das Volumen der Vorlage ist seit 16.11.2026 `VT3`. Beschriftung „antifoam activity [−]" in `variableTab` (Plot, Tabelle, Export), `definition.yaml`, Variable Pool; Nutzerdatenbanken beim Start (`additions.correct_variable_labels`). Keine Rechnung ändert sich |
| F-16 | Füllgewichtssollwert `LWw` = 14 kg bei `VLmax` = 11 l und `rhoL` = 1 kg/l — in allen Quellen (Datenbank, `Parameter Overview.xlsx`, Masterarbeit). Bei automatischer Ernte ließ der Regler nichts ab, der Kessel füllte sich rechnerisch über sein Maximum | Daten | **3.1.0** | **10 kg**, Entscheidung des Anwenders (30.11.2026): Startvolumen der E.-coli-Projekte, 1 l unter dem Maximum. `repair.correct_liquid_weight_setpoint` wie bei F-01: Vorgaben, Modelle, Projekte ohne Aufzeichnung, nur wo noch 14 steht; Projekte mit Aufzeichnung behalten ihren Wert. Template, CSVs, `definition.yaml`; Nutzerdatenbanken beim Start (gemeinsame Kopie `.pre-correction.db` mit F-01), ein korrigiertes Projekt meldet es beim Öffnen. Gemessen (E. coli 716, 1 l/h Feed, 4 h): vorher 14,1 l, jetzt 10,1 l. Der Referenzlauf nutzt die Ernte nicht (`Mode_harvest` = 0) |
| F-14 | `processTab.start_operatorID` verwies auf `process_conditiontypeTab` statt `process_operatorTab`. **Nicht unsichtbar, wie vermutet:** die Werte 1 (≥) und 3 (>) liegen in beiden Tabellen, 4 (<) nicht — ein Projekt mit einer Phase, die bei „Variable < Wert" startet, ließ sich gar nicht speichern (`IntegrityError`, und weil Speichern eine Transaktion ist, ging die ganze Sitzung verloren) | Daten (Schema) | **3.1.0** | Verweis korrigiert in `migrate_schema.sql`, im Template und in Nutzerdatenbanken beim Programmstart (`migrate.fix_start_operator_reference`: nur `processTab` neu aufgebaut, Fremdschlüssel aus, eine Transaktion, Prüfung vor dem Commit, Kopie `.pre-migration.db`; nur wenn der Verweis noch falsch ist). Alle Zeilen und IDs bleiben (Test, Gegenprobe: mit altem Verweis scheitert das Speichern) |
| F-13 | `variable_handlingTab` passte nicht zu den Modellen: sechs von beiden Modellen gerechnete Reihen ohne Zeile in `variableTab` (`xO2`, `xCO2` — ODE-Zustände —, `xCGin`, `OTRmax`, `OURmax`, `pO2w`), `QS1in` E. coli nicht zugeordnet, E. coli 19 Pichia-Reihen zugeordnet (dazu Pichia `VR3`/`VR3in`) | Daten | **3.1.0** | `db/additions.complete_variable_handling`: sechs Zeilen in `variableTab`, 13 Zuordnungen dazu, 21 weg — für jeden Organismus, dessen `function_file` ein mitgeliefertes Modell nennt. Template, Vorgabe-CSVs, `definition.yaml` (dort fehlten auch `VT3`/`FT3`); Nutzerdatenbanken beim Programmstart. Gespeicherte Werte bleiben: die entfernten Reihen rechnet niemand (in MATLAB schon `upload_rate = never`). Der strikte `xfail` ist ein Test in beide Richtungen; ein Schritt speichert für Projekt 716 jetzt 65 statt 58 Werte |
| F-15 | `xCGin` fehlte in `variableTab` | Daten | **3.1.0** | mit F-13 ergänzt |
| F-11 | Kühlwasserstrom im Automatikbetrieb ohne Obergrenze: `mdotC = yC/100 · mdotCmax · 10`; E. coli begrenzt `yC` nur nach unten (für die negative Verstärkung, die der MATLAB-Kommentar nennt — die Daten haben `KP_temp2c` = +10), Pichia `yC` auf 100, der Faktor 10 kommt danach | MATLAB | **3.1.0** | `mdotC` auf [0, `mdotCmax`] begrenzt, beide Modelle. **Der Faktor 10 bleibt:** weder Quelle noch Arbeit (nur der Quelltext im Anhang) erklären ihn; er wirkt als Teil der Verstärkung des Folgereglers, ohne ihn regelt der Kreis schlechter (gemessen, 8 h: Temperatur-RMS E. coli 0,128 → 0,160 K, Pichia 1,563 → 1,648 K). Gemessen vorher: im Normalbetrieb höchstens 590 kg/h, beim Abkühlen 37 → 30 °C 8694 kg/h (5,8-fach); jetzt 1500, Temperaturverlauf praktisch gleich (RMS 1,812 → 1,815 K). Normalbetrieb bitgleich (12 Läufe, beide Verifikationsprotokolle; Test: Grenze greift nie) |
| F-09 | `f_FR1`, `f_FR2`, `f_FR3` hatten keinen Leser, standen aber in der sichtbaren Kategorie „Flags": drei Schalter im Parameterdialog, die nichts taten | MATLAB | **3.1.0** | Entfernt (`DEAD_PARAMETERS`, wie `tmax`/F-26). Die ältere MATLAB-Fassung las sie (Pumpe n läuft im Exponential-/Pulsfeed, Verdünnung); die aktuelle Quelle hat das durch `f_feed`, `R_feed` und die Phasen ersetzt — anschließen hieße, Abgelöstes zurückzuholen. Aus Template, Vorgabe-CSVs und `definition.yaml` entfernt (18 Zeilen); aus Nutzerdatenbanken beim Programmstart, mit Kopie `.pre-cleanup.db`, nur wenn etwas da ist. Keine Rechnung ändert sich (Test: kein Leser im Quelltext) |
| F-06 | Anti-Windup des Pichia-Rührerreglers in falscher Einheit: bei abgeschaltetem Schalter `clamp(cI_agi, 0, NStmax)` — ein normierter I-Anteil mit 1500 rpm als Obergrenze | MATLAB | **3.1.0** | Entscheidung des Anwenders (30.11.2026): Einheit korrigieren, `clamp(cI_agi, 0, 1)`; Vorgabe des Schalters bleibt aus. Gemessen (519, 8 h): beim mitgelieferten Sollwert 20 % bitgleich (die Obergrenze greift nie, Test); bei 115 % wuchs der I-Anteil bis 120, jetzt höchstens 1 — Rührer 63 → 47 % der Zeit am Maximum, pO2-RMS 7,54 → 8,11 (mit Schalter 6,28). **Begründung korrigiert:** die Untergrenze 0 hält den Rührer nicht oben; mit I = 0 steht nur P gegen den D-Anteil auf der Messung (KD/Δt ≈ 27), der ihn bei jedem pO2-Einbruch ans Maximum stößt — der Schalter lässt I negativ werden, dann reichen die Stöße nicht mehr |
| F-12 | Reglerzustände (I-Anteile, Filter, Ausgänge — alles in `a`) wurden nicht gespeichert; ein fortgesetzter Lauf begann jeden Regler bei null | MATLAB | **3.1.0** | Speichern legt einen Schnappschuss von `a` am gespeicherten Schritt ab (`core/run_state.py`, neue Tabelle `run_stateTab`, eine Zeile je Projekt, beim ersten Speichern angelegt, löscht mit dem Projekt), dazu den letzten Wert jeder nicht gespeicherten Reihe (die ODE-Zustände `xO2`/`xCO2` aus F-13). Beim Laden nur angewandt, wenn die Prozesszeit zum letzten gespeicherten Schritt passt; auch im Projekt-Export. Gemessen (716, Δt 2 s, 1 h, speichern, neu laden, 1 h): ohne I-Anteil Rührer 0,257 → 0, `NSt` am Ende 1425 → 450 rpm, pO2-RMS 5,92 → 9,06, `cXL` 5,828 → 5,645; mit Schnappschuss **bitgleich** zum durchgehenden Lauf (beide Organismen, Test). Ein vor 3.1.0 gespeichertes Projekt läuft wie bisher weiter, das Steuerfenster meldet es |
| F-35 | Temperatur über 100 °C wurde im **vorigen** Schritt auf 100 begrenzt, erst **nach** der ODE: alle Leser (Druck, Temperaturregler, Wachstum, Henry, Startwert der ODE) sahen den unbegrenzten Wert, der nächste Schritt rechnete von ihm weiter. Beim Umstieg von `thetaL(end)` auf `idx/previdx` entstanden — die ältere MATLAB-Fassung begrenzte den neuen Wert und schrieb „Temperature >100°C was reached" ins Log | MATLAB | **3.1.0** | Neuer Wert begrenzt, beide Modelle; Startwert über `start_temperature` (auch Henry und `thetaLm`); Schutz am Schrittanfang für Projekte aus 3.0.x; das Steuerfenster schreibt die Logzeile wieder (einmal je Siedephase, `a.boiling_steps`). Gemessen (Mantel 150 °C, 300 Schritte): vorher Medium 127 °C, Druck 26,7 bar, pO2 1670 % — jetzt 100 °C, 1,04 bar, 62 %. Mit der mitgelieferten Heizung nicht erreichbar (48 °C nach 4 h bei Sollwert 130 °C); unter 100 °C bitgleich (12 Läufe, beide Verifikationsprotokolle) |
| F-36 | Dampfdruck beim Sieden mit °C statt Kelvin im Logarithmus (`log10(thetaL/TnG)`): 15,8 bar bei 100 °C | MATLAB | **3.1.0** | `log10(TL/TnG)`: 1,039 bar bei 100 °C, 2,02 bar bei 120 °C gegen 1,013 und 1,985 der Wasserdampftafel. Durch F-35 bei jedem Sieden erreicht; vorher schon bei einem Start bei 100 °C (erster Schritt 15,8 bar) |
| F-34 | OTR wurde im **vorigen** Schritt auf 0 begrenzt, wie bei F-05 der RQ: der jüngste gespeicherte Wert stand bis zum nächsten Schritt unter 0 | MATLAB | **3.1.0** | Begrenzung im eigenen Schritt, beide Modelle, auch der Startwert (pO2₀ > 100 %). Vorher geprüft: jeder Leser nimmt `OTR[prev]` nach der Begrenzung (`_growth` läuft vor der ODE), im selben Schritt liest niemand `OTR[i]`. Gemessen vorher (2 h, je pO2-Modus): E. coli in 1 von 3600 Schritten, Pichia 7–11, mit Rührerregelung 355; jetzt 0. Rechnung bitgleich (Test), beide Verifikationsprotokolle unverändert. Die Begrenzung des vorigen Schritts bleibt als Schutz für Projekte aus 3.0.x, deren letzter gespeicherter Wert negativ sein kann |
| F-03 | Index-Verzug: ein Wert wurde bei `idx` berechnet und im nächsten Ausdruck bei `idx-1` gelesen, neben Werten von `idx` — P-Anteil des E.-coli-Feed-Reglers und des Pichia-Begasungsreglers (I und D lasen `idx`), `QCO2max` und `OTRmax` in beiden Modellen | MATLAB | **3.1.0** | Alle vier lesen den eigenen Schritt. Pichia war in der Liste nicht genannt; eine Suche beider Modelle nach dem Muster fand keine weitere gemischte Stelle. Gemessen (2 h): pO2-RMS E. coli Rührer 8,65 → 8,18, Gasmix 16,41 → 16,51, Pichia praktisch gleich; Feed-Regler `cS1L`-RMS 0,3309 → 0,3290. **Ändert den Referenzlauf** (`pHL` 2,1e-06 → 1,5e-03, Säurepumpe schaltet anders). Entscheidung des Anwenders (30.11.2026): Referenztest nicht lockern, sondern `QCO2max`/`OTRmax` in die Methode `_transfer_capacities` legen und mit `tests/matlab_arithmetic.py` dort (und in `_measurements`, F-02) MATLABs Arithmetik zurücksetzen — diese Klasse ergibt das Protokoll von 3.0.1 auf die Stelle |
| F-02 | Messwertverzögerung rechnete Δt zweimal in Stunden um (`meas_transfer_function`): ein Schritt schloss 2,6e-09 des Abstands, `pHLm`, `thetaLm`, `pO2m`, `cS1Lm` blieben auf ihrem Anfangswert | MATLAB | **3.1.0** | E. coli ruft `sensor_lag` wie Pichia; `meas_transfer_function` ist entfernt (das Original steht als Gegenprobe in `tests/test_matlab_fixes.py`). Gemessen (716, 2 h bei Δt 2/30/60 s): nur die vier Messreihen ändern sich, alles andere bitgleich; nach 30 min `pHLm` 6,600 gegen `pHL` 6,605. Verifikationsprotokoll: die vier Messgrößen weichen jetzt absichtlich ab (bis 9,1e-01 rel. bei `pO2m`), alle anderen Größen unverändert; der Referenztest verglich die Messgrößen nie und blieb unverändert |
| F-33 | `sensor_lag` lief für Δt > 2τ auseinander (expliziter Schritt ohne Begrenzung) | Portierung | **3.1.0** | Schrittfaktor auf 1 begrenzt. Gemessen vorher: Pichia 519 bei Δt = 60 s, `pHLm` (τ = 20 s) nach 2 h bei 1,6e+36. Bei Δt = 2 s bitgleich zur unbegrenzten Formel (Test), bei 30/60 s ändern sich nur Messreihen mit τ < Δt; der Feed-Regler liest `cS2Lm` (τ = 600 s) und bleibt unberührt |
| F-08 | `f_aeration` schaltete in `Mode_pO2` 2/3 das Gas nicht ab: Luft/O2 des Reglers flossen weiter, `FnN2`/`FnCO2` blieben NaN, `xOGin` fiel auf 0, `FnG` lief per `carry_forward` weiter; in 0/1/4 wurden Luft/O2 als fließend fortgeschrieben | MATLAB | **3.1.0** | Hauptschalter aus → alle Gasflüsse 0 in jedem Modus, beide Modelle. Gemessen (100 Schritte aus): vorher E. coli 15,8/6,0 l/min und kLa 111/70 h⁻¹, Pichia 6,0 l/min und 376 h⁻¹, jetzt 0 und 2,5 h⁻¹. pO2 während der Pause bitgleich; nach dem Einschalten wirkt das Gas einen Schritt später (kLa aus `FnG[prev]`). Mit Gas an bitgleich in allen Modi (Test), Verifikationsprotokoll unverändert. Die Sperre des Begasungsventils im Fließbild ist entfallen, ebenso `Lock.complete` |
| F-10 | Pulsfeed: MATLAB protokollierte „`f_feed` von 1 auf 0", setzte es aber nie; ein vorher eingeschalteter Handfeed lief nach dem Puls von selbst weiter | MATLAB | **3.1.0** | Entscheidung des Anwenders: wie die Logzeile sagt. `_pulse_feed` setzt `f_feed` auf 0 und protokolliert es (nur wenn es an war). Gemessen (E. coli 716, Handfeed 0,01 l/h, Puls 0,02 h): nach dem Puls vorher 0,4 ml, jetzt 0. Ohne Handfeed bitgleich zum alten Code (Test); Verifikationsprotokoll unverändert |
| F-05 | RQ-Korrektur schrieb in den **vorigen** Schritt (`v.RQ[prev] = 0.0001`); der jüngste gespeicherte Wert stand bis zum nächsten Schritt auf ≤ 0 | MATLAB | **3.1.0** | Korrektur im eigenen Schritt, beide Modelle. Rechnung bitgleich (der einzige Leser `_growth` läuft danach und liest `RQ[prev]`), nur der jüngste `RQ`-Wert ist anders und nie mehr ≤ 0. Gemessen: in 2 h bei 57 (E. coli) bzw. 139 (Pichia) Schritten wirksam, ohne Kultur fast jeden Schritt. Verifikationsprotokoll unverändert |
| F-07 | Antischaum dosierte nie nach Beimpfung zur Zeit 0: das Modell fragte `a.ToI != 0` (Zeitpunkt der Beimpfung, beim Start 0) statt „beimpft" | MATLAB | **3.1.0** | `inoc_occ` statt `ToI != 0` in beiden Modellen und in der Antischaum-Vorlage. Gemessen (2 h, beimpft zum Start): `AAF` 0 → 0,352, kLa E. coli 146,9 → 141,2 h⁻¹, Pichia 613,3 → 505,9 h⁻¹. Beimpfung im Lauf: bitgleich zur alten Bedingung (Test); Verifikationsprotokoll unverändert |
| F-04 | Pumpengrenzen von Säure und Lauge im Automatikbetrieb über Kreuz (Säure mit `FT2max`, Lauge mit `FT1max`) | MATLAB | **3.1.0** | jede Pumpe mit ihrer eigenen Grenze, beide Organismen. Bei allen mitgelieferten Daten sind die Grenzen gleich → bitgleich, Verifikationsprotokoll unverändert; mit verschiedenen Grenzen folgt jede Pumpe ihrer eigenen (Test) |
| F-01 | Feed-Verstärkungen von Reservoir 2 (Pichia) mit falschem Vorzeichen: `KP/KI/KD_feedR2` = −2/−15/−0,009 sind eine Kopie des pO2-Feed-Reglers; auf einem Substratkreis kehrt das den Regler um, die Pumpe bleibt zu (gemessen: 100 % der Zeit am Anschlag) | Daten (MATLAB-Datenbank) | Vorgaben früher (`CLAUDE.md`, „Reglereinstellung“); Projekte und ältere Datenbanken 18.11.2026 | gemessene Werte 1/5/0,005. `repair.correct_pichia_feed_gains` prüft Vorgaben, Modelle und Projekte einzeln und ersetzt nur Werte, die noch auf der falschen Zahl stehen; Projekte mit gespeicherter Aufzeichnung behalten ihre Werte. Läuft beim Programmstart (mit Kopie `.pre-correction.db`), ein korrigiertes Projekt meldet es beim Öffnen im Log |
| F-18 | Vier Fehler in der Begasung (`FnO2` mit Vorschritt-`FnAIR`; Pichia summiert `FnG` aus dem Vorschritt; `0/0` bei `FnG = 0`; `f_O2 = 0` schaltete die **Luft** ab) | MATLAB | bei der Portierung | korrigiert; Referenzlauf blieb bitgleich (außerhalb des verifizierten Fensters) |
| F-19 | Messwertverzögerung bei Pichia (wie F-02) | MATLAB | bei der Portierung | `sensor_lag`; der Closed-Loop-Feed regelte vorher auf einer Konstanten (Begrenzung des Schrittfaktors: F-33) |
| F-20 | Gleichheitsoperator „=" löste nie aus (MATLAB prüfte `==`) | MATLAB | bei der Portierung | beide Schreibweisen akzeptiert |
| F-21 | Variable Pool zeigte `FT1`/`FT2` vertauscht | MATLAB | bei der Portierung | richtig zugeordnet |
| F-22 | Pichia-Vorgaben verfälscht (`yXpOgr`, `yCpO`, `qOpXm` mit Werten der Toxizitätsparameter, etwa dreifache Sauerstoffaufnahme) | Daten | Phase 2 | `db/repair.py` |
| F-23 | BIOSTAT B trug die Werte des BIOSTAT ED | Daten | Phase 1 | aus `Parameter Overview.xlsx` |
| F-24 | Schema: `end_typeID` auf falscher Tabelle, fehlende `logTab`-Spalten, `processID` je Projekt statt tabellenweit, keine Indizes auf Fremdschlüsseln | Daten (Schema) | Phase 1 | `apply_migration`, `_claim_free_process_ids`, Indizes |
| F-25 | Projekt anlegen und löschen ohne Transaktion, Löschen mit `foreign_keys = OFF` — so ist die produktive Datenbank zerstört worden | MATLAB | Phase 4 | je eine Transaktion, Kaskade durch SQLite |
| F-26 | `tmax` war ein Parameter ohne Leser | MATLAB | Phase 1 | entfernt (`remove_dead_parameters`) |
| F-27 | Füllgewichtsregler ließ auch unter dem Sollwert ab (I-Anteil) | MATLAB | 16.11.2026 | bewusste Abweichung, vom Autor gewünscht |
| F-28 | Plotachsen: negative Untergrenze verschob die Teilstriche gegen alle anderen Achsen | MATLAB (`calculateYLimits`) | 17.11.2026 | `aligned_limits` (nur Anzeige) |
| F-29 | Wiedergeöffnetes Projekt wurde neu beimpft (`inoc_occ`) | Portierung | Phase 5 | `_adopt_inoculation` |
| F-30 | Löschen einer kommenden Phase startete die laufende neu (Startzeit überschrieben, `FR1j` = 0) | Portierung | 18.11.2026 | `adopt_active_phase` statt `current = None` |
| F-31 | Achsenbeschriftung zeigte bei krummen Schritten falsche Zahlen (0,36 als „0,4") | Portierung (pyqtgraph) | 17.11.2026 | `HonestTicksAxis` |

---

## 4. Keine Fehler, aber Prüflücken

Nicht falsch, nur nicht gegen eine Vorlage geprüft — gehört nicht in die
Fehlerliste, aber hierher, damit es nicht vergessen wird:

- Pichia als Ganzes (kein Referenzlauf aus der aktuellen Quelle).
- `Mode_pH` 0, `Mode_temp` 0, `Mode_pO2` 2/3/4 (der Referenzlauf benutzt sie
  nicht); der Pulsfeed nur strukturell.
- Der Windows-Build läuft in der CI, ist aber nie von Hand benutzt worden.
- Der pO2-Kreis von Pichia ist mit der mitgelieferten Begasung
  versorgungsbegrenzt — kein Fehler, aber Verstärkungen ändern dort nichts.
- Große Schrittweiten: Δt ist im Bedienfeld bis 3600 s einstellbar, geprüft
  ist 2 s (Pichias Feed auch 5 und 10 s). Bei der Messung zu F-02/F-33
  (2 h, beimpft) lag pO2 bei Δt = 30/60 s deutlich anders als bei 2 s —
  E. coli 154/209 % gegen 102 %, Pichia 360/2764 % gegen 114 %. **Geklärt
  und behoben: F-37** (3.2.0), die explizite Kopplung der Sauerstoffbilanz.
  Mit den bei 2 s gefundenen Verstärkungen regeln Begasung und Gasmischung
  bei 10 s noch merklich schlechter (RMS 8,4 / 7,7 gegen 0,09 / 0,13) — das
  ist jetzt Abstimmung, kein Modellfehler mehr.
- Temperaturregelung (gemessen bei F-11): Pichia hält den Sollwert 30 °C
  nicht (Ende 31,5 °C nach 8 h, RMS 1,56 K), und Abkühlen von 37 auf 30 °C
  kommt in beiden Organismen in 2 h nicht unter 31,7 °C. `thetaDJ_WP` = 32 °C
  ist bei beiden der feste Arbeitspunkt des Mantels; ob das die Ursache ist,
  ist nicht untersucht — ein Fall für das Reglerwerkzeug. **Geklärt
  (01.12.2026, Reglerwerkzeug Phase 3):** `KI_temp1` = 0,1 1/h ist eine
  Nachstellzeit von 80 h; der Master kann den Abstand vom Arbeitspunkt 32 °C
  zum Sollwert nicht ausregeln. E. coli fällt es nicht auf, weil Sollwert und
  Arbeitspunkt dort beide 32 °C sind. Mit dem SIMC-Vorschlag (Pichia
  Spätphase: KP 369, KI 5990) hält Pichia 30,000 °C nach 2 h, RMS 0,11 statt
  1,53 K. Eine Verstärkung, kein Fehler im Code. **Pichia behoben: F-38**
  (3.2.0). E. coli behält 8 / 0,1 (Entscheidung des Anwenders) und hält
  damit nur Sollwerte nahe 32 °C; beim Abkühlen auf 30 °C bleibt es bei
  31,7 °C stehen. Bei 2 s gibt das Werkzeug dort keinen Vorschlag (R² 0,80).

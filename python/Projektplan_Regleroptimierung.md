# Projektplan: Werkzeug zur Reglereinstellung

Stand der Grundlage: Arbeitsverzeichnis vom 18.11.2026. Aussagen über den Code
nennen Funktionen; Zahlen sind gemessen und mit ihrer Messung angegeben.

**Fassung 2 (18.11.2026), mit dem Anwender abgestimmt:** zweistufig — erst ein
begründeter **Vorschlag** aus einem Sprungversuch und einer Einstellregel
(SIMC), dann **Prüfen und Feinjustieren** mit log10-Schiebern an einer
Vorausrechnung. Abschnitt K7 sagt warum.

**Wunsch des Anwenders:** Die Reglerparameter passen bei Pichia und bei
geändertem Δt nicht mehr. Ein Werkzeug soll mit drei Schiebern (P, I, D,
logarithmisch) die Verstärkungen **eines** Reglers im laufenden Prozess oder in
einer Simulation verstellen und die Wirkung in einem kleinen Plot zeigen, damit
man die passenden Werte findet.

---

## 1. Kritische Einschätzung

Der Wunsch ist berechtigt und das Werkzeug machbar. Sechs Punkte ändern aber,
*was* gebaut werden sollte.

### K1 · Am laufenden Prozess lässt sich nicht vergleichen

Ein Schieber, der direkt in den laufenden Prozess schreibt, zeigt die Wirkung
nur einmal und nur vorwärts. Der Zustand von vorher kommt nicht wieder: Die
Biomasse ist gewachsen, das Substrat verbraucht, der I-Anteil aufgelaufen. Zwei
Einstellungen nacheinander auszuprobieren heißt, sie an zwei verschiedenen
Prozessen zu messen. Und jeder Fehlgriff landet im echten Lauf.

**Stattdessen: eine Vorausrechnung ab einem Schnappschuss.** Der aktuelle
Zustand wird kopiert und mit den alten und den neuen Verstärkungen je einmal
vorausgerechnet, über dieselbe Zeit und mit identischem Start. Beide Verläufe
liegen übereinander im Plot. Der echte Prozess läuft unberührt weiter oder
steht. Erst **„Übernehmen"** schreibt die Werte in den Prozess, über
`runner.editing()` und mit Logeintrag, wie jede andere Parameteränderung.

Gemessen, dass das trägt: Den Zustand eines 4-h-Laufs zu kopieren kostet unter
2 ms. Die Kopie berührt das Original nicht.

| Vorausrechnung, 1 h | Δt = 2 s | Δt = 10 s |
|---|---|---|
| E. coli (716) | 0,58 s | 0,15 s |
| Pichia (519) | 0,95 s | 0,20 s |

Neu gerechnet wird beim **Loslassen** eines Schiebers, nicht bei jedem Pixel,
und in einem Hintergrund-Thread. Eine Rechnung bei jedem Pixel Schieberweg wäre
bei 2 s zu langsam.

### K2 · Δt ist kein Einheitenfehler, sondern Abtastung

Nachgelesen in beiden Modellen: Die Regler rechnen dimensionsrichtig in Stunden
(I-Anteil `× dt`, D-Anteil `/ dt`). Es gibt keinen Fehler wie damals bei
`meas_transfer_function`. Dass Verstärkungen bei anderem Δt versagen, hat drei
Ursachen:

- Jeder Regler reagiert einmal pro Schritt und arbeitet mit dem Messwert des
  Vorschritts. Pichias D-Anteil liest sogar zwei Schritte zurück. Ein größeres
  Δt ist mehr Totzeit im Kreis.
- Das Fehlerfilter `pt1_filter` hat eine feste Zeitkonstante von 0,001 h =
  3,6 s. Bei 2 s glättet es, bei 60 s wirkt es praktisch nicht mehr.
- Der Prozess selbst (pO2 bei hohem kLa) ist schneller als ein grobes Δt.

Schon gemessen: pO2-RMS 9,1 bei 2 s, 121 bei 60 s, mit denselben
Verstärkungen.

**Folge: Optimale Verstärkungen gelten nur für das Δt, bei dem sie gefunden
wurden.** Das Werkzeug rechnet deshalb immer mit dem Δt des Projekts und zeigt
es an. Wer die Werte für ein anderes Δt sucht, stellt Δt vorher um.

### K3 · Bei Pichia gibt es am pO2-Kreis nichts zu finden

Schon gemessen und in `CLAUDE.md` festgehalten: Der pO2-Kreis von Pichia ist
**versorgungsbegrenzt**. Der Rührer sitzt in 100 % der Schritte an einem
Anschlag. Acht Verstärkungssätze über drei Größenordnungen liefern denselben
RMS von 29,6. Ein Werkzeug, das dort Schieber anbietet, lässt jemanden eine
Stunde vergeblich schieben.

**Das Werkzeug muss es sagen:** Es zeigt den Anteil der Zeit, in der das
Stellglied am Anschlag steht. Über etwa 80 % erscheint ein Hinweis: „Der Regler
kann den Sollwert nicht erreichen; Verstärkungen ändern daran nichts. Ändere die
Begasung oder den Sollwert." Für Pichia ist das die wichtigste Auskunft des
ganzen Werkzeugs.

Dazu: **Projekt 519 trägt noch die falschen Feed-Verstärkungen** für Reservoir 2
(−2/−15/−0,009). Die Korrektur (1/5/0,005) steht nur in den Modellvorgaben,
weil bestehende Projekte ihre Werte behalten. Das Werkzeug wird das sichtbar
machen; die Ursache ist dort schon bekannt.

### K4 · log10-Schieber: Vorzeichen und Null

Gemessene Spannweite der heutigen Verstärkungen: **0,0005** (`KD_gasmix`) bis
**10 000** (`KP_pH`), also sieben Zehnerpotenzen. Ein logarithmischer Schieber
ist dafür richtig, kann aber zwei Dinge nicht darstellen:

- **Negative Werte.** Die drei pO2-Feed-Verstärkungen sind absichtlich negativ
  (viel pO2 heißt: es darf mehr gefüttert werden). Das Vorzeichen wird nicht
  geschoben, sondern steht fest neben dem Schieber; der Schieber stellt den
  Betrag.
- **Null.** Ein abgeschalteter Anteil (KD = 0) hat keinen Logarithmus. Jeder
  Anteil bekommt ein Kästchen „aus".

Der Bereich jedes Schiebers ist der aktuelle Wert ± 3 Zehnerpotenzen, in
Schritten von 0,05 Dekaden (≈ 12 %). Daneben steht ein Zahlenfeld für den
genauen Wert.

### K5 · „Jeder Regler einzeln" — die Regler sind verschieden gebaut

| Kreis | Verstärkungen | Besonderheit |
|---|---|---|
| pH | nur `KP_pH` (10 000) | P-Regler mit Totband ± 0,1, praktisch Zweipunkt; kein I, kein D |
| Temperatur | `KP_temp1`, `KI_temp1` (Master) | Kaskade: der Folgeregler hat `KP_temp2c`/`KP_temp2h` (Split Range), die in `CONTROL_LOOPS` **nicht** vorkommen; ein D-Anteil existiert nicht |
| pO2 (4 Regler) | je KP/KI/KD | nur der Regler des aktuellen `Mode_pO2` wirkt |
| Feed (Closed Loop) | `KP/KI/KD_feedR{n}` | je Reservoir; nur bei `Mode_feed` = 1 |
| Füllgewicht | `KP/KI/KD_LW` | nur bei `Mode_harvest` = 1 |

Also: drei Schieber nur, wo es drei Anteile gibt. Ein Regler, der im aktuellen
Modus nicht wirkt, wird grau mit Begründung gezeigt, statt Wirkung
vorzutäuschen. Der Modus wird im Werkzeug **nicht** umgeschaltet; das wäre ein
anderer Prozess.

### K6 · „Optimal" braucht ein Maß und ein Szenario

Sitzt der Prozess ruhig auf dem Sollwert, zeigt jede Einstellung dieselbe flache
Linie. Damit man etwas sieht, braucht es eine Anregung:

- **„Weiter wie bisher"**: Störungen aus dem Prozess selbst (Wachstum, Feed,
  Phasenwechsel). Das ist das, was im Kurs zählt.
- **„Sollwertsprung"**: zu Beginn der Vorausrechnung wird der Sollwert um einen
  einstellbaren Betrag verschoben (z. B. pO2 30 → 40 %). Das ist die klassische
  Sprungantwort.

Als Maß stehen nebeneinander, alt gegen neu: integrierte Abweichung (IAE),
größtes Überschwingen, Zeit bis zum Toleranzband, Stellweg und Zeit am Anschlag.
Ein einziges Maß „optimal" gibt es nicht: Weniger Abweichung kostet Stellweg.
Das Werkzeug zeigt beides, die Entscheidung trifft der Mensch. Eine
automatische Suche ist eine mögliche spätere Phase (Abschnitt 4, Phase 7) und
hätte genau das Problem, dass sie auf ein Szenario hin optimiert.

### K7 · Probieren von Hand ist nicht die beste Art zu finden

In der Praxis werden Regler nicht von null aus durch Probieren eingestellt,
sondern ausgehend von einem berechneten Startwert:

- **Sprungversuch:** die Stellgröße wird im offenen Kreis um einen kleinen
  Betrag verstellt (z. B. Rührer +10 %), aus der Antwort der Regelgröße folgen
  drei Kennwerte — Streckenverstärkung *K*, Zeitkonstante *T*, Totzeit *L*.
- **Einstellregel:** heute empfohlen sind die SIMC-Regeln (Skogestad) bzw.
  Lambda-Tuning: man gibt vor, wie schnell der geschlossene Kreis sein soll
  (τc), daraus folgen KP und die Nachstellzeit. Ziegler-Nichols gilt als zu
  aggressiv. Ein Knopf statt drei.

Für diese Anwendung passt das besonders gut:

- **Δt wird Teil der Regel.** Abtastung wirkt wie zusätzliche Totzeit, nach
  der üblichen Faustregel etwa Δt/2, dazu das Fehlerfilter (3,6 s). Für dieses
  Modell **nicht nachgemessen** — Phase 0 prüft es. Trägt die Faustregel, liefert
  das Werkzeug für jedes Δt eigene Startwerte, statt bei 2 s gefundene Werte
  bei 10 s weiterzuverwenden (K2).
- **Der Sprungversuch kostet nichts:** er läuft auf derselben Kopie wie die
  Vorausrechnung (K1), der echte Prozess bleibt unberührt.
- **Er zeigt Unerreichbares vorher:** reicht die Streckenverstärkung über den
  ganzen Stellbereich nicht bis zum Sollwert, gibt es keinen Vorschlag, sondern
  den Hinweis aus K3.

Grenzen, die bleiben: Der Prozess ändert sich (Biomasse, Sauerstoffverbrauch,
kLa mit der Drehzahl) — ein Satz passt zu einem Arbeitspunkt. Ausweg ohne
neuen Code: Verstärkungen je Prozessphase über „Update Parameter Set".
Strukturfehler (Anschlag, Vorzeichen, Anti-Windup — siehe `FEHLER.md`) behebt
keine Einstellregel. **Und:** die Regler rechnen mit normierten Größen
(Fehler / 99, Stellgröße 0…1, Gasmischung / (1 − xOAIR)); *K* muss in genau
diesen Einheiten bestimmt werden, sonst stimmen die Vorschläge um
Größenordnungen nicht. Die Normierung je Kreis gehört deshalb in den
Reglerkatalog.

Die Schieber bleiben: zum Prüfen, zum Feinjustieren und im Kurs zum
Verstehen, was P, I und D bewirken.

### Weitere Punkte

- **Phasen gehören in die Vorausrechnung.** Startet in der Vorausrechnung eine
  Phase (Feed, Update Parameter Set), ändert sie Sollwerte und Stellgrößen. Ohne
  den Phasenautomaten in der Kopie wiche die Vorausrechnung vom echten Lauf ab.
  Er wird mitkopiert.
- **Die Kreise beeinflussen sich.** Die Vorausrechnung ist das ganze Modell,
  das ist gut so. Es heißt aber: Ein neuer pO2-Regler ändert auch Temperatur
  und pH ein wenig. Das Werkzeug zeigt den gewählten Kreis, nicht alle.
- **Anti-Windup** verändert das Verhalten stark (Pichia: pO2 108,7 % gegen
  78,3 %; seit 3.2.0 beide 78,2 % — der Unterschied kam von F-37). Der
  Schalter des Kreises gehört neben die Schieber.
- **Wohin übernommen wird:** in das Projekt (`p`, wird mit dem Projekt
  gespeichert). Optional, getrennt und mit Rückfrage: als Vorgabe ins Modell,
  damit neue Projekte die Werte bekommen. Bestehende Projekte behalten ihre
  Werte, wie immer.
- **Lehre:** Ob Studierende das Werkzeug sehen, sollte eine Einstellung sein,
  wie bei den Prozessvorlagen.

---

## 2. Entscheidungen

Empfehlungen markiert. **Vor Phase 1 bestätigen.**

| # | Frage | Empfehlung |
|---|---|---|
| D1 | Ausprobieren am echten Prozess oder an einer Vorausrechnung? | **Vorausrechnung ab Schnappschuss**, alt und neu überlagert; „Übernehmen" schreibt in den Prozess (K1) |
| D2 | Zeithorizont | wählbar 15 min / 30 min / 1 h / 2 h, Vorgabe 30 min |
| D3 | Szenario | „Weiter wie bisher" und „Sollwertsprung" (K6) |
| D4 | Welche Verstärkungen | die des gewählten Kreises; zusätzlich die Folgeregler der Temperaturkaskade (`KP_temp2c`, `KP_temp2h`) und die Feed-Regler je Reservoir (K5) |
| D5 | Schieber | Betrag log10, ± 3 Dekaden um den aktuellen Wert, 0,05 Dekaden; Vorzeichen fest daneben; „aus" je Anteil; Zahlenfeld (K4) |
| D6 | Anti-Windup-Schalter im Werkzeug | **ja**, je Kreis wie im Dialog der Verstärkungen |
| D7 | Übernehmen | ins Projekt; „Als Modellvorgabe speichern" als eigener Schritt mit Rückfrage |
| D8 | Einstellung zum Ausblenden | ja, Vorgabe an |
| D9 | Wo das Werkzeug aufgeht | eigenes, nicht-modales Fenster; Schaltfläche „Tune…" je Kreis im Tab Controllers und Menü „Settings → Tune controllers…" |
| D10 | Vorschlag | **Sprungversuch + SIMC** (K7), mit τc als einzigem Knopf (Vorgabe τc = L, „straff") und Δt in der Totzeit; der Vorschlag füllt die Schieber, übernommen wird nie automatisch |
| D11 | Automatische Suche (Optimierung) | **nicht** in dieser Fassung; später möglich (Phase 7) |

---

## 3. Architektur

| Schicht | Datei (neu) | Inhalt |
|---|---|---|
| Kern, ohne Qt | `core/forecast.py` | `fork(state, automaton)` (tiefe Kopien); `forecast(state, model, automaton, hours, gains, scenario) → Forecast(t, setpoint, measurement, outputs, metrics)`; `metrics(...)` |
| Katalog, ohne Qt | `control/tuning.py` | `TUNABLE_LOOPS`: je Kreis Name, Modusbedingung, Sollwert, Messgröße, Stellgröße(n) mit Anschlägen, **Normierung von Fehler und Stellgröße**, Verstärkungen mit festem Vorzeichen, Anti-Windup-Flag; `to_slider`/`from_slider` (log10-Abbildung) |
| Identifikation, ohne Qt | `control/identification.py` | `step_test(fork, loop, size)` (offener Kreis auf der Kopie); `fit_fopdt(t, y, u) → K, T, L, Güte`; `simc(K, T, L, dt, tau_c) → KP, KI, KD` in den Einheiten des Codes (`KI = KP/τI` in 1/h) |
| Oberfläche | `gui/windows/tuning.py` | Fenster mit Kreiswahl, Schiebern, Szenario, Horizont, zwei kleinen Plots (Mess-/Sollwert; Stellgröße), Kennzahlen alt/neu, Hinweis „am Anschlag", Schaltflächen „Übernehmen", „Zurücksetzen" |
| Rechnen im Hintergrund | in `gui/windows/tuning.py` | ein `QThread`, der die jeweils letzte Anfrage rechnet und ältere verwirft |

Regeln, die durchgehen:

- **Die Vorausrechnung schreibt nie in den echten Zustand.** Ein Test hält das
  bitgenau fest.
- **Mit unveränderten Verstärkungen ist die Vorausrechnung der echte Lauf.**
  Kopie mit denselben Werten rechnen und den Originalprozess dieselbe Zeit
  weiterlaufen lassen: bitgleich. Das ist der Prüfstein des Ganzen. Fällt er,
  zeigt das Werkzeug etwas, das nicht passieren würde.
- **Übernehmen ist ein gewöhnlicher Schreibzugriff** (`_set_parameter`), also
  geschützt, protokolliert, mit dem Projekt gespeichert.
- **Kein Regler wird umgebaut.** Das Werkzeug stellt Zahlen ein, die es schon
  gibt.

---

## 4. Phasen

Eine Sitzung je Phase, nach jeder die ganze Suite, dann `CLAUDE.md`.

### Phase 0 — Festlegen und messen (½ Sitzung)

- Entscheidungen D1–D11 bestätigen (D10 ist mit Fassung 2 entschieden).
- **Trägt das Modell erster Ordnung mit Totzeit?** Für jeden Kreis einen
  Sprung im offenen Kreis auf der Kopie fahren und die Antwort ansehen: passt
  *K*, *T*, *L*, oder schwingt/integriert die Strecke (dann andere Regel)?
- **Trägt die Faustregel Δt/2?** Dieselbe Sprungantwort bei Δt = 2, 5, 10 s:
  wächst die scheinbare Totzeit um etwa Δt/2?
- **Ausgangslage messen**, damit später klar ist, was das Werkzeug gebracht hat:
  für jeden Kreis und beide Organismen die heutigen Kennzahlen bei Δt = 2, 5,
  10 s (Szenario „weiter wie bisher", 2 h). Welche Kreise sind
  versorgungsbegrenzt?
- Nachprüfen, dass `copy.deepcopy` des `PhaseAutomaton` samt Detektor
  vollständig ist.
- Klären, ob die heutigen Pichia-Projekte die alten Feed-Verstärkungen tragen.

#### Ergebnis Phase 0 (01.12.2026, Stand 3.1.0)

Messstand: `tools/tuning_phase0.py fork | steps | baseline`. Sprungversuche
als **Differenz zweier Kopien** am selben Arbeitspunkt (eine mit Sprung, eine
ohne), damit das Wachstum der Kultur herausfällt; die übrigen Kreise sind für
die Dauer des Versuchs festgehalten. Der Arbeitspunkt wird immer bei Δt = 2 s
angefahren und Δt erst an den Kopien umgestellt, wie es das Steuerfenster
tut — bei 5 oder 10 s angefahren landeten die Kreise woanders (E.-coli-Rührer
am Minimum), und man verglich Arbeitspunkte statt Schrittweiten.

**1. Kopieren trägt.** `copy.deepcopy((state, automaton))`: keine gemeinsamen
Objekte, und nach der Kopie laufen beide 12 h **bitgleich** (80 Reihen, 19
Logeinträge, alle fünf Phasen von 519 schalten erst nach der Kopie). 3,5 ms
für einen 12-h-Zustand. `fork()` in Phase 1 ist damit `deepcopy`.

**2. Die Sauerstoffbilanz ist explizit gekoppelt — das ist die eigentliche
Δt-Grenze, nicht die Regler (neu: F-37).** OTR wird aus `xOL[prev]` gerechnet,
also aus `cOL` zwei Schritte zurück, OUR aus `cOL[prev]`; beide gehen als
Konstanten in die ODE des nächsten Schritts. Der Stoffübergang ist damit ein
expliziter, um zwei Schritte verzögerter Term: schwingend ab kLa·Δt ≈ 0,25,
instabil ab ≈ 1. Gemessen im **offenen Kreis** (ohne jeden Regler):

| | kLa am Arbeitspunkt | kLa·Δt bei 2 / 5 / 10 s | Sprungantwort |
|---|---|---|---|
| E. coli, Rührer | 401 h⁻¹ | 0,22 / 0,56 / 1,11 | glatt / gedämpft schwingend / **instabil** (±20 statt 0,83) |
| Pichia, Rührer | 606 h⁻¹ | 0,34 / 0,84 / 1,68 | glatt / schwingend / instabil |

Über 8 h erreicht kLa 543 h⁻¹ (E. coli) bzw. 615 h⁻¹ (Pichia): **stabil nur
bis Δt ≈ 6 s, schwingungsfrei nur bis ≈ 1,5 s.** Dazu OUR: nahe der
Sauerstofflimitierung (`cOL` → `kO` = 0,0004 g/l) ist ihre Empfindlichkeit
OURmax/kO so groß, dass sie schon bei 2 s zwischen 0,03 und 1,1 springt — in
den ausgelieferten E.-coli-Läufen 1,8 % aller Schritte. Das erklärt die
Prüflücke „große Schrittweiten" (pO2 154/209 % bei 30/60 s).

**Kein Verstärkungssatz hilft darüber hinweg**, und das ist gemessen. Rührer,
E. coli, Raster KP × KI (25 Sätze, KD 0):

| Δt | Modellvorgabe (1 / 60 / 0,002) | bestes Raster |
|---|---|---|
| 2 s | RMS 0,25 | — |
| 5 s | 9,42 | **0,25** (0,5 / 60 / 0) |
| 10 s | 13,57 | 4,25 (0,05 / 60 / 0) |

Bei 5 s holt Neuabstimmen also alles zurück — genau die Aufgabe des
Werkzeugs. Bei 10 s nicht: dort ist das Modell selbst instabil.

**3. FOPDT je Kreis** (K in den normierten Einheiten des Reglers, Δt = 2 s):

| Kreis | Modell | K | T | L | R² | Bemerkung |
|---|---|---|---|---|---|---|
| E. coli pO2 Rührer | FOPDT | 0,83 | 11 s | 11 s | 0,996 | −Sprung 15 % stärker |
| E. coli pO2 Begasung | FOPDT | 0,57 | 14 s | 11 s | 0,994 | |
| E. coli pO2 Feed | FOPDT | −3,6 | 120 s | 44 s | 0,991 | −Sprung 55 % stärker |
| E. coli pO2 Gasmischung | **keins** | | | | 0,15 | Arbeitspunkt mit den Verstärkungen von 716 nicht zu finden (s. 5.) |
| E. coli Feed R1 | FOPDT ≈ Integrator | 0,21 | 45 min | 33 s | 0,999 | stark nichtlinear: −Sprung nur ⅓ |
| Pichia Feed R2 | **Integrator** | k' = 0,30 h⁻¹ | — | 0 | 1,000 | −Sprung 5-fach (Aufnahme sättigt) |
| E. coli Temperatur (Master) | FOPDT | 0,024 /K | 130 s | 90 s | 0,81 | Folgeregler geschlossen |
| Pichia Temperatur (Master) | FOPDT | 0,023 /K | 470 s | 23 s | 1,000 | |
| Füllgewicht | **Integrator** | k' = −0,83 h⁻¹ | — | = Δt | 1,000 | analytisch FHmax·ρL/Bereich |
| pH (Laugenpumpe) | FOPDT | 0,21 | 365 s | 4 s | 1,000 | Regler ist P mit Totband — SIMC nicht anwendbar |

Folge für Phase 3: **zwei Modellformen** (FOPDT und Integrator mit Verzögerung)
und die SIMC-Regel je Form; Kreise mit starker Asymmetrie (Feed) bekommen den
Hinweis, dass ein Satz nur zu seinem Arbeitspunkt passt. Für pH kein
Vorschlag, nur KP.

**4. Die Faustregel Δt/2 trägt nicht — und wird nicht gebraucht.** Die
scheinbare Totzeit im offenen Kreis wächst je Kreis verschieden: Füllgewicht
genau 1,0·Δt (eine Indexverschiebung), pH 2,0·Δt, Temperatur E. coli 1,8·Δt,
Pichia 0, pO2 2,9–3,7·Δt (dort mit numerischer Schwingung vermischt), Feed R2
0,5·Δt. Weil der Sprungversuch ohnehin beim Δt des Projekts läuft, steckt
dieser Anteil schon im gemessenen L; die Regel addiert nur noch Δt/2 für das
Halteglied des Reglers. **Vorschlag für D10:** L_SIMC = L(gemessen bei
Projekt-Δt) + Δt/2.

**5. Ausgangslage** (2 h nach 0,5 h Anlauf, „weiter wie bisher";
vollständig: `tuning_phase0.py baseline`), pO2-RMS in %:

| | 2 s | 5 s | 10 s | am Anschlag bei 2 s |
|---|---|---|---|---|
| E. coli Rührer, Projekt 716 | 6,80 | 23,7 | 19,8 | 53 % |
| E. coli Rührer, Modellvorgabe | 0,25 | 9,42 | 13,6 | 0 % |
| E. coli Begasung, 716 / Modell | 0,68 / 0,09 | 12,9 / 10,7 | 22,3 / 17,9 | 0 % |
| E. coli Gasmischung, 716 / Modell | 14,0 / 0,22 | 36,6 / 9,9 | 87,7 / 16,1 | 97 % / 0 % |
| E. coli pO2-Feed | 1,20 | 6,29 | 13,5 | 0 % |
| Pichia Rührer (Spätphase, 20 %) | 59,6 | 75,0 | 84,5 | **100 %** (versorgungsbegrenzt, K3) |

Temperatur E. coli RMS 0,07 K (alle Δt), Pichia **1,5–1,9 K** (hält 30 °C
nicht, Prüflücke); Feed R1 0,03 g/l, Feed R2 0,47 g/l; pH E. coli 0,12,
Pichia 0,62.

- **Projekt 716 trägt noch die alten pO2-Verstärkungen** (Gasmischung
  0,4 / 0,003 / 0,0005, Rührer KI 5, KD 0,015); die Werte von `tune_po2.py`
  stehen nur in der Modellvorgabe. Mit 716 sitzt die Gasmischung zu 97 % am
  Anschlag — deshalb gibt es dort keinen Arbeitspunkt für einen Sprung.
- **Pichias Rührer-D-Anteil macht den Kreis zum Zweipunktregler.**
  (**Widerlegt durch die Behebung von F-37:** die Messung schwang numerisch,
  und darauf antwortete der D-Anteil. Seit 3.2.0 steht der Rührer bei
  Sollwert 20 % am Minimum, pO2 78 %; siehe Nachmessung unten.)
  `KD_agi` = 0,015 (KD/Δt ≈ 27) auf einer bei kLa·Δt = 0,34 schwingenden
  Messung: Rührer 42 % am Maximum, 58 % am Minimum, pO2 im Mittel 81 % bei
  Sollwert 20. Mit `KD_agi` = 0: Rührer am Minimum, pO2 47 % (wirklich
  versorgungsbegrenzt); bei Sollwert 60 % regelt der Kreis dann (RMS 9,8
  statt 23,1). Ein erster Fall für das Werkzeug.

**6. Pichia-Projekte und Feed-Verstärkungen:** 519 und 520 tragen 1 / 5 /
0,005 (F-01, seit 18.11.2026 korrigiert). K3s Hinweis auf −2/−15/−0,009 ist
erledigt.

**Folgen für den Plan:**

- K2 stimmt nur halb: Δt ist Abtastung **und** ändert das Modell selbst. Das
  Werkzeug muss bei kLa·Δt > 1 (über den Lauf gesehen: Δt > ≈ 6 s) sagen,
  dass der pO2-Kreis numerisch instabil ist und kein Verstärkungssatz hilft —
  ein zweiter Hinweis neben „am Anschlag".
- F-37 zu beheben hieße, OTR und OUR in die rechte Seite der ODE zu nehmen;
  das ändert den Referenzlauf (Naht + `matlab_arithmetic.py`, wie F-03).

**Entschieden (Anwender, 01.12.2026):**

- **F-37 wird vor Phase 1 behoben** (Version 3.2.0). Danach werden
  Sprungversuche und Ausgangslage mit `tuning_phase0.py` neu gemessen; die
  Zahlen oben sind der Stand davor.
- **D1–D11 bestätigt wie empfohlen**, mit zwei Anpassungen aus Phase 0:
  Phase 3 kennt **zwei Modellformen** (FOPDT und Integrator mit Verzögerung)
  und je eine SIMC-Regel, und die Totzeit der Regel ist **L gemessen beim
  Projekt-Δt + Δt/2**.

#### Nachmessung nach F-37 (01.12.2026, Version 3.2.0)

Dieselben Befehle, mit OTR und OUR in der ODE. Was sich gegenüber oben
ändert:

| Kreis | Modell | K | T | L bei 2 / 5 / 10 s | R² (2 / 5 / 10 s) | −/+ Sprung |
|---|---|---|---|---|---|---|
| E. coli pO2 Rührer | FOPDT | 1,30 | 18 s | 9 / 14 / 26 s | 0,997 / 0,997 / 0,999 | 1,00 |
| E. coli pO2 Begasung | FOPDT | 0,54 | 17 s | 9 / 13 / 18 s | 0,995 / 0,996 / 0,993 | 0,94–1,08 |
| E. coli pO2 Gasmischung | FOPDT | 23 | 1–8 s | 6 / 10 / 10 s | 0,62 / 0,97 / 1,00 | 0,89 |
| E. coli pO2 Feed | FOPDT | −3,7 | 126 s | 43 / 48 / 55 s | 0,99 | 1,55 |
| E. coli Feed R1 | **Integrator** | k' = 0,23 h⁻¹ | — | 0 / 2 / 7 s | 1,000 | 1,00 |
| E. coli Temperatur | FOPDT | 0,024 /K | 270–390 s | 114 / 92 / 77 s | 0,81 / 0,95 / 0,98 | 0,99 |
| Pichia pO2 Rührer | FOPDT | 1,92 | 40 s | 11 / 17 / 27 s | 0,999 | 1,53 |

Pichia Feed R2, Pichia Temperatur, Füllgewicht und pH unverändert. Die
Kennwerte hängen jetzt kaum noch von Δt ab — was bei Δt wächst, ist die
Totzeit, und die misst der Sprungversuch beim Projekt-Δt. Die Gasmischung ist
jetzt identifizierbar. Feed R1 ist bei diesem Arbeitspunkt ein reiner
Integrator.

Ausgangslage, pO2-RMS mit den Modellverstärkungen von E. coli:

| | 2 s | 5 s | 10 s |
|---|---|---|---|
| Rührer | 0,25 | 0,25 | 0,43 |
| Begasung | 0,09 | 1,08 | 8,38 |
| Gasmischung | 0,13 | 1,33 | 7,69 |
| pO2-Feed (716) | 1,21 | 1,32 | 10,8 |

Bei 10 s bleibt Abstimmungsarbeit für Begasung, Gasmischung und pO2-Feed —
genau die Aufgabe des Werkzeugs, jetzt ohne numerische Grenze darunter.
Projekt 716 selbst: Rührer 4,84 / 6,52 / 9,55, Gasmischung zu 94–99 % am
Anschlag (alte Verstärkungen). Pichia Rührer bei Sollwert 20 %: 100 % am
Minimum bei jedem Δt, pO2 ≈ 80 % — versorgungsbegrenzt, wie K3 sagt, und
nicht mehr springend. Temperatur und pH bei Pichia unverändert (RMS 1,5 K bzw.
0,62).

Damit entfällt der zweite Hinweis aus „Folgen für den Plan" (numerisch
instabil bei kLa·Δt > 1); der Hinweis „am Anschlag" bleibt.

### Phase 1 — Vorausrechnung, ohne Oberfläche (1 Sitzung)

Tests:
- `test_a_fork_leaves_the_original_untouched` (bitgenau, auch `a` und Phasen)
- `test_a_forecast_with_the_same_gains_is_the_real_run` (der Prüfstein)
- `test_phases_start_in_the_forecast_as_they_would_in_the_run`
- `test_a_setpoint_step_is_applied_at_the_start_of_the_forecast`
- `test_the_metrics_on_known_signals` (IAE, Überschwingen, Ausregelzeit,
  Stellweg, Anschlagzeit an konstruierten Reihen)
- `test_a_supply_limited_loop_is_reported` (Pichia 519, pO2: Anschlag > 80 %)

#### Ergebnis Phase 1 (01.12.2026)

`core/forecast.py`, ohne Qt: `fork` (eine `deepcopy` von Zustand und
Automat), `run_blocks` (die Blockschleife von `SimulationRunner._run_block`
nachgebaut, mit Stopp-Prüfung nach dem Phasenstart — `run_steps` hat die
nicht), `forecast(state, model, automaton, hours, watch, gains=, scenario=,
speedfactor=, band=)` und `metrics`. `Watch` beschreibt einen Kreis
(Sollwertparameter, Messreihe, Stellgröße normiert mit Anschlägen) — Phase 2
baut daraus den Katalog. `Metrics.at_a_stop` über `AT_STOP_LIMIT` = 80 %.

- Der Sollwert wird **je Schritt** aufgezeichnet, nicht einmal: eine Phase
  kann ihn unterwegs ändern.
- Die Kennzahlen zählen den Startpunkt nicht als Anschlagzeit mit (er ist der
  Zustand der Kopie, keine Folge der Einstellung); IAE über Trapeze.
- Toleranzband der Ausregelzeit: Vorgabe 2 % des Sollwertsprungs (ohne Sprung
  2 % des Sollwerts), einstellbar.
- Rechenzeit: 1 h voraus kostet bei 2 s etwa 1,0 s, bei 10 s 0,3 s (beide
  Organismen, mit F-37). Bei der Vorgabe von 30 min und zwei Rechnungen
  (alt, neu) also rund 1 s je Schieberstellung.

Tests: `tests/test_forecast.py`, 13. Gegenproben: ohne Kopie des Automaten
fünf rot, ohne `speedfactor` der Prüfstein mit Faktor 3.

### Phase 2 — Reglerkatalog und Schieberabbildung (½ Sitzung)

Tests:
- `test_every_gain_in_the_catalogue_exists_in_both_models` (gegen die Quelle,
  wie bei den Anti-Windup-Schaltern)
- `test_the_sign_of_a_gain_is_kept` (`KP_feedpO2` bleibt negativ)
- `test_the_log_slider_round_trips_within_half_a_step`
- `test_zero_is_off_not_a_slider_position`
- `test_only_the_loop_of_the_current_mode_is_active`
- `test_each_loop_knows_how_its_error_and_output_are_normalised` (gegen die Modellquelle)

#### Ergebnis Phase 2 (01.12.2026)

`control/tuning.py`, ohne Qt. `CATALOGUE`: dieselben acht Kreise wie
`CONTROL_LOOPS` (Test), je Kreis `acting(p, a)` mit Begründung, Normierung
des Fehlers als Quelltext **und** als Wert, Stellgröße aus dem Zustand mit
Quellzeile und Anschlägen, Verstärkungen mit festem Vorzeichen und
`typical`, Anti-Windup-Schalter. Feed R{n} wird über `feed_loop(n)` je
Reservoir aufgelöst; die Vorlage selbst scheitert laut, wenn man sie rechnen
lässt. `LogScale`, `slider_for`, `value_at`: ±3 Dekaden, 0,05 Dekaden, 120
Stellungen; null ist „aus", keine Stellung.

- **„Wann wirkt ein Kreis" ist mehr als sein Modus.** Der geschlossene Feed
  wirkt nur bei `f_feed` = 1, auf seinem Reservoir, ohne Exponential- oder
  Pulsphase und nicht bei `Mode_pO2` = 4 — die Reihenfolge der Zweige in
  `_feeding`. Der pO2-Feed setzt ebenfalls aus, solange eine Feedphase läuft.
- **Die Stellgröße wird aus dem Zustand gelesen** (`Watch.output(state)`,
  Phase 1 dafür umgestellt): der Ausgang des Temperatur-Masters ist
  `cP_Part + cI_Part + thetaDJ_WP`, und `cP_Part` steht in keiner Reihe.
- **pH bekommt keinen Vorschlag** (`proposal=False`, P-Regler mit Totband),
  nur den Schieber für `KP_pH`. Die Temperatur bietet die Folgeregler
  `KP_temp2c`/`KP_temp2h` zusätzlich an (D4).
- `typical` ist der Wert des Modells „Escherichia model"; für Feed R{n} die
  Werte von Reservoir 1 (Test gegen `model_parameterTab`).
- Normierung in beiden Modellen Zeichen für Zeichen gleich, ebenso die
  Stellgrößenzeilen (bis auf ein `* 1` bei der Gasmischung von E. coli).

Tests: `tests/test_tuning.py`, 20. Gegenproben: falsche Normierung der
Gasmischung, fehlendes Vorzeichen bei `KP_feedpO2`, fehlende Prüfung auf
laufende Feedphase — jeweils rot.

### Phase 3 — Sprungversuch und Einstellregel (1 Sitzung)

- `control/identification.py`: Sprungversuch auf der Kopie, Anpassung an
  *K*, *T*, *L*, SIMC mit Δt in der Totzeit, Prüfung „erreichbar".

Tests:
- `test_a_known_first_order_plant_is_identified` (konstruierte Strecke mit
  bekannten K, T, L: auf wenige Prozent getroffen)
- `test_the_step_test_leaves_the_process_untouched`
- `test_simc_gives_the_textbook_numbers` (Beispiel aus Skogestad 2003)
- `test_the_suggestion_is_in_the_units_of_the_code` (Normierung je Kreis)
- `test_a_larger_dt_gives_gentler_gains` (mehr Totzeit → kleineres KP)
- `test_a_supply_limited_loop_gets_no_suggestion` (Pichia pO2)
- **Messung, kein Test:** die SIMC-Vorschläge für die E.-coli-Kreise bei 2 s
  gegen die heutigen, gemessenen Werte (`tools/tune_po2.py`) — liegen sie in
  derselben Größenordnung? Wenn nicht: warum.

#### Ergebnis Phase 3 (01.12.2026)

`control/identification.py`, ohne Qt: Öffner je Kreis (die aus
`tuning_phase0.py`, hierher gezogen), `step_test` (zwei Kopien, ohne
Phasen, übrige Kreise festgehalten), `fit` (Verzögerung mit Totzeit oder
Integrator, bessere Anpassung gewinnt; Zeitkonstante > 2 × Fenster gilt als
Integrator), `simc`, `suggest` → `Suggestion` oder `Refusal` mit Grund.

- **θ = L + Δt/2 + 3,6 s** — das Fehlerfilter jedes Reglers
  (`pt1_filter`, 0,001 h) ist eine Verzögerung im Kreis wie jede andere; bei
  einem Integrator kommt seine Verzögerung T hinzu. τc = θ als Vorgabe.
  SIMC gibt PI: KD wird „aus" vorgeschlagen.
- **Vorzeichen des Fehlers:** alle Kreise rechnen Sollwert − Messwert, das
  Füllgewicht Messwert − Sollwert und in kg (`error_sign`,
  `measurement_factor` im Katalog, `Watch.scale` in der Vorausrechnung).
  Ohne das kehrte der Vorschlag den Regler um (Gegenprobe).
- **Kein Vorschlag**, mit Grund: pH (Totband); Kreis wirkt nicht; keine
  messbare Antwort; **R² < 0,9 in beiden Richtungen** (die Begasung im
  Sauerstoffüberlauf und die Gasmischung schwingen nach einem Sprung über —
  in die andere Richtung gesprungen sind beide sauber); Sollwert außerhalb
  dessen, was der Stellbereich linear erreicht (Pichia-Rührer bei 20 %);
  Prozess antwortet gegen das Vorzeichen der Verstärkungen.

**Messung** (E. coli 716 mit den Modellverstärkungen, 1,5 h, Sollwertsprung
in der Vorausrechnung, 15 min; IAE vorher → mit Vorschlag):

| Kreis | Δt | Strecke | Vorschlag KP / KI | Suche (`tune_po2.py`) | IAE |
|---|---|---|---|---|---|
| Rührer | 2 s | K 1,28, T 18 s, L 9 s | 0,50 / 101 | 1 / 60 | 0,13 → 0,084 |
| Rührer | 10 s | K 1,28, T 17 s, L 26 s | 0,20 / 41 | | 0,17 → 0,19 |
| Begasung | 2 s | K 0,54, T 17 s, L 9 s | 1,19 / 254 | 5 / 500 | 0,050 → 0,084 |
| Gasmischung (50 %) | 2 s | K 464, T 36 s, L 7 s | 0,0033 / 0,34 | 0,012 / 1 | 0,072 → 0,16 |
| Gasmischung (50 %) | 10 s | K 591, T 54 s, L 17 s | 0,0018 / 0,12 | | 7,09 → 1,06 |
| pO2-Feed | 2 s | K −3,7, T 127 s, L 43 s | −0,36 / −10 | −2 / −15 | 0,11 → 0,18 |
| Temperatur | 10 s | K 0,024, T 339 s, L 46 s | 130 / 1380 | (8 / 0,1) | 0,19 → 0,035 |
| Feed R1 | 2 s | Integrator k' 0,24 h⁻¹ | 1490 / 1,3·10⁵ | (15 / 500) | 0,024 → 0,013 |

**Dieselbe Größenordnung wie die Suche** bei allen vier pO2-Kreisen (Faktor
1,5 bis 5, meist vorsichtiger). Die Suche hat auf genau dieses Szenario hin
optimiert, SIMC mit τc = θ nicht — wo sie besser ist, ist sie es um
weniger als den Faktor 2. Bei 10 s holt der Vorschlag die Gasmischung von
IAE 7,1 auf 1,1 zurück.

- **E.-coli-Temperatur bei 2 s: kein Vorschlag** (R² 0,80 in beiden
  Richtungen); bei 10 s sauber (0,991). Die Antwort bei 2 s hat Stufen, die
  weder Mantel noch Flüssigkeit sind — vermutlich der Folgeregler an der
  Umschaltung Heizen/Kühlen. Offen.
- **Die Temperaturverstärkungen sind der eigentliche Befund:** `KI_temp1` =
  0,1 1/h ist eine Nachstellzeit von 80 h. Pichia (Sollwert 30 °C,
  Arbeitspunkt des Mantels 32 °C) hält mit dem Vorschlag 30,000 °C nach 2 h,
  RMS 0,11 statt 1,53 K — die Prüflücke aus F-11 ist damit geklärt
  (`FEHLER.md`).
- **Integratoren mit kleiner Totzeit bekommen sehr hohe Verstärkungen**
  (Feed R1 1490, Füllgewicht 327): die Regel ist für τc = θ richtig, aber
  bei θ von wenigen Sekunden straffer, als ein Kurs es sehen will. Für
  Phase 4: τc-Knopf sichtbar neben dem Vorschlag, eventuell eine größere
  Vorgabe für Integratoren — zu entscheiden.

Tests: `tests/test_identification.py`, 16. Gegenproben: ohne Normierung im
Sprungversuch zwei rot (Strecke, Einheiten), ohne `error_sign` zwei rot.

### Phase 4 — Werkzeugfenster (1–2 Sitzungen)

- Fenster, Schieber, Plots, Kennzahlen, Hintergrund-Thread, Rechnung beim
  Loslassen; Schaltfläche **„Vorschlag berechnen"** (Phase 2) mit τc-Regler,
  die die Schieber füllt; Kennwerte K, T, L und Güte der Anpassung sichtbar.

Tests:
- `test_moving_a_slider_recomputes_once_on_release`
- `test_an_older_request_is_dropped_for_a_newer_one`
- `test_the_old_curve_and_the_new_curve_start_at_the_same_point`
- `test_an_inactive_loop_is_shown_grey_with_its_reason`
- `test_the_window_never_writes_into_the_process` (bis zum Übernehmen)

#### Ergebnis Phase 4 (01.12.2026)

`gui/windows/tuning.py`: `TuningWindow`, `GainRow`, `Scheduler`. Erreichbar
über **Settings → Tune controllers…** und **„Tune…" an jedem Kreis** im Tab
Controllers (`ControllerView.tune_requested`); ein Fenster je Projekt, ein
zweiter Knopf holt es auf den anderen Kreis, es schließt mit dem Projekt.

- **Kopie im GUI-Thread, Rechnung daneben.** Der Runner rechnet im
  GUI-Thread; dort wird kopiert (Zustand und Automat), gerechnet wird in
  einem Thread. Alt und neu laufen von derselben Kopie (Test: gleicher
  Startpunkt).
- **`Scheduler` mit einem Wartplatz:** läuft eine Rechnung, ersetzt jede
  neue Anfrage die wartende; ein überholtes Ergebnis wird verworfen. Ein
  Thread, der nach dem Schließen fertig wird, spricht kein gelöschtes Objekt
  mehr an.
- **Ein Schieber rechnet beim Loslassen**, nicht beim Ziehen; ein
  Tastaturschritt, eine getippte Zahl und „off" sind je eine Entscheidung.
  Eine Zahl außerhalb des Schiebers zentriert ihn neu.
- **Nicht wirkende Kreise** grau in der Auswahl, Grund im Tooltip und über
  den Schiebern; dann wird nichts gerechnet. pH: Schieber ja, „Suggest" nein.
- **„Suggest"** füllt die Schieber (D aus) und zeigt Strecke (Form, K, T, L,
  R²), θ und τc; eine Ablehnung sagt ihren Grund. τc-Feld: 0 heißt θ.
- **Ausregelband** jetzt max(5 % des Sprungs, 2 % des Sollwerts) — mit 2 %
  des Sprungs kam E. colis pO2 wegen seiner eigenen Störungen (0,2 Punkte)
  nie ins Band.
- Zahlen mit vier gültigen Stellen, Zeitachse in Minuten.

Tests: `tests/test_tuning_window.py`, 16. Gegenproben: Schieber rechnet beim
Ziehen, Warteschlange statt Wartplatz, Schieberwerte in den Prozess
geschrieben — je der zugehörige Test rot.

Offen für Phase 5: „Übernehmen" (über `_set_parameter`), „Als
Modellvorgabe speichern", Einstellung zum Ausblenden; und die Vorgabe für τc
bei Integratoren (Feed, Füllgewicht).

**Entschieden (Anwender, 01.12.2026): τc = θ bleibt auch für Integratoren.**
Das τc-Feld steht neben „Suggest"; wer es sanfter will, stellt es dort —
im Kurs der sichtbare Zusammenhang zwischen Tempo und Stellaufwand.

### Phase 5 — Übernehmen und Einstellung (1 Sitzung)

- „Übernehmen" über `_set_parameter`, „Als Modellvorgabe speichern" über
  `save_model_parameters` mit Rückfrage, Einstellung zum Ausblenden.

Tests:
- `test_applying_is_the_same_as_setting_the_gains_by_hand` (bitgleicher Lauf)
- `test_applying_is_logged_as_a_parameter_change`
- `test_storing_as_model_default_reaches_new_projects_not_old_ones`
- `test_switched_off_there_is_no_way_to_the_tool`

#### Ergebnis Phase 5 (01.12.2026)

- **„Apply"** sendet `apply_requested(loop, werte)`;
  `ControlWindow.apply_tuning` schreibt jede **geänderte** Verstärkung über
  `_set_parameter` (Runner-Schutz, Logeintrag „Parameter Value Change"),
  dazu ein Operation-Eintrag „Controller tuning applied to …", lädt die
  Panels neu und setzt die Schieber auf den neuen Stand. Test: ein über das
  Werkzeug übernommener Satz und derselbe von Hand gesetzte ergeben einen
  bitgleichen Lauf.
- **„Save as model default…"** sendet `store_requested`;
  `store_tuning_as_default` fragt (`_ask_store_model_default`, in Tests
  ersetzt) und schreibt über `save_model_parameters`. Erreicht neue Projekte,
  weder das laufende noch dessen gespeicherte Kopie (Test). Logeintrag mit
  den Werten.
- Beide Schaltflächen nur, wenn der Kreis wirkt.
- **`Settings.controller_tuning`** (Vorgabe an), im Einstellungsdialog
  „Controller tuning": aus, gibt es weder den Menüeintrag noch die
  „Tune…"-Knöpfe, und `open_tuning` öffnet nichts.

Tests: 8 dazu in `tests/test_tuning_window.py` (24). Gegenproben: Übernehmen
an `_set_parameter` vorbei (Logtest rot), Modellvorgabe zusätzlich ins
Projekt (Test rot), Knöpfe ohne Einstellung (Test rot).

### Phase 6 — Einsatz, Messung, Dokumentation (1 Sitzung)

- Mit dem Werkzeug die Pichia-Kreise bei Δt = 2, 5 und 10 s einstellen
  (Vorschlag, dann Feinjustieren) und das Ergebnis messen und festhalten, wie
  bei `tools/tune_pichia.py`: was besser wurde, was nicht ging und warum, und
  wie weit der SIMC-Vorschlag schon trug.
- Handbuch (englisch), `architecture.md`, `CLAUDE.md`, Bild für
  `gui/screenshots.py`.

#### Ergebnis Phase 6 (01.12.2026)

Messstand `tools/tuning_cases.py`: dieselben Bausteine wie das Fenster, am
Arbeitspunkt Sprungversuch und Vorschlag (τc = θ), dann „Feinjustieren"
reproduzierbar als τc = θ, 2θ, 4θ — gewählt die kleinste integrierte
Abweichung, deren Stellweg höchstens doppelt so groß ist wie mit den heutigen
Verstärkungen. Vorausrechnung „weiter wie bisher": Pichia (Spätphase) 2 h ab
1 h, E. coli (716, Modellverstärkungen) 1 h ab 1,5 h — zwei Stunden reichten
über das Batch-Ende, und pO2 bei 97 % überdeckt jeden Unterschied.

RMS gegen den Sollwert, heute → mit Vorschlag:

| Kreis | 2 s | 5 s | 10 s |
|---|---|---|---|
| Pichia Temperatur (Sollwert 30 °C) | 1,53 → **0,11** K | 1,53 → 0,11 | 1,53 → 0,11 |
| Pichia pO2 Rührer, 20 % und 60 % | kein Vorschlag: unerreichbar, 100 % am Minimum | ebenso | ebenso |
| Pichia Feed R2 (Integrator) | 0,33 → 0,64 (θ), 0,53 (4θ), Pumpe am Anschlag | 0,33 → 0,53 | 0,33 → **0,24** (4θ) |
| E. coli pO2 Rührer | 0,29 → **0,19** | 0,29 → 0,26 | 0,30 → 0,42 |
| E. coli pO2 Begasung | 0,10 → 0,20 | 1,28 → **0,45** (Stellweg 17,8 → 0,63) | kein Vorschlag (R² < 0,9) |
| E. coli pO2 Gasmischung (50 %) | 6,7 → 10,6 | 6,8 → 12,9 | 28,1 → **5,2** (Stellweg 67 → 0,56) |
| E. coli Temperatur | kein Vorschlag (R² 0,80) | 0,095 → **0,047** (4θ) | 0,134 → **0,030** (4θ) |

**Was es heißt:**

- **Wo die Verstärkungen nicht passen, trägt der Vorschlag weit.** Pichias
  Temperatur (Nachstellzeit 80 h), die Begasung bei 5 s und die Gasmischung
  bei 10 s mit den bei 2 s gefundenen Werten: Faktor 3 bis 14 im RMS, und
  der Stellweg fällt um eine bis zwei Größenordnungen.
- **Wo die Verstärkungen für genau dieses Δt gesucht wurden**
  (`tune_po2.py`, 2 s), ist der Vorschlag ein Startpunkt: beim Rührer besser,
  bei Begasung und Gasmischung um den Faktor 1,5 bis 2 schlechter — die Suche
  hat auf genau dieses Szenario hin optimiert.
- **Pichias Methanol-Feed ist der schwache Fall.** Ein Integrator mit fast
  keiner Totzeit und stark nichtlinear (ein Sprung nach unten wirkt fünfmal
  so stark wie nach oben): τc = θ treibt die Pumpe von Anschlag zu Anschlag.
  Das Fenster sagt das jetzt richtig — „die Schieber sind zu stark, τc
  größer" statt „unerreichbar" (`at_stop_hints`: unerreichbar nur, wenn auch
  die heutigen Verstärkungen am Anschlag sitzen).
- **Pichias pO2 bei 60 % ist nach F-37 ebenfalls versorgungsbegrenzt** —
  „bei 60 % regelt der Kreis" (CLAUDE.md, vor 3.2.0 gemessen) gilt nicht mehr.
- **Die E.-coli-Temperatur bei 2 s** bleibt ohne Vorschlag; bei 5 und 10 s
  passt die Form, bei 2 s nicht. Ursache weiter offen (Folgeregler an der
  Umschaltung Heizen/Kühlen vermutet).

Dokumentation: Handbuch Abschnitt 7 „Tuning a controller" und in Abschnitt 9
„Controller tuning on or off", `architecture.md` (das Werkzeug rechnet auf
Kopien und schreibt nie), CHANGELOG 3.2.0 „Added", Bild
`11_controller_tuning.png` in `gui/screenshots.py` (der Rendertest zählt 12).
Dazu: Überschwingen und Ausregelzeit zeigt das Fenster nur nach einem
Sollwertsprung.

**Entschieden (Anwender, 01.12.2026):** nur Pichias Vorgaben und Modelle,
`KP_temp1` = 130, `KI_temp1` = 1000 1/h (τc = 4θ bei Δt = 10 s, gerundet);
Projekte behalten ihre Werte, E. coli bleibt. Als F-38 in `FEHLER.md`,
gemessen in `docs/changes_from_matlab.md` 1.24. τc = θ (340 / 4900) hätte
einen 12-K-Sprung abwärts um 2,5 K unterschwungen — der Master steht dort am
Kühlanschlag und hat kein Anti-Windup.

### Phase 7 — optional, später: Optimierung per Suche

- Koordinatensuche auf dem log10-Raster, Ziel IAE plus Strafterm für Stellweg
  und Anschlagzeit; das Ergebnis erscheint als **Vorschlag** in den Schiebern,
  nie automatisch übernommen. Erst angehen, wenn Phase 5 zeigt, dass das
  Ausprobieren von Hand nicht reicht.

---

## 5. Risiken

| Risiko | Gegenmaßnahme |
|---|---|
| Die Vorausrechnung zeigt etwas anderes als der echte Lauf | Prüfsteintest (Phase 1): gleiche Verstärkungen → bitgleich |
| Werte, die für ein Szenario gut sind, sind im anderen schlecht | zwei Szenarien, Kennzahlen nebeneinander, Entscheidung beim Menschen |
| Optimiert für ein Δt, benutzt mit einem anderen | Δt steht im Fenster; Doku sagt, dass Verstärkungen Δt-gebunden sind (K2) |
| Stundenlanges Schieben an einem versorgungsbegrenzten Kreis | Hinweis bei hoher Anschlagzeit (K3) |
| Zu langsam zum Arbeiten | Rechnen beim Loslassen, Hintergrund-Thread, Horizont wählbar; gemessen 0,15–0,95 s je Stunde |
| Ein Fehlgriff landet im echten Prozess | nichts wird geschrieben bis „Übernehmen"; Übernehmen ist protokolliert |
| Der Vorschlag stimmt um Größenordnungen nicht | Normierung je Kreis im Katalog; Test in den Einheiten des Codes; Vergleich mit den gemessenen E.-coli-Werten (Phase 2) |
| Die Strecke ist nicht erster Ordnung (Schwingen, integrierend) | Phase 0 prüft es je Kreis; Güte der Anpassung wird angezeigt, bei schlechter Güte kein Vorschlag |

---

## 6. Startprompt für Claude Code

```
Wir bauen das Werkzeug zur Reglereinstellung nach
python/Projektplan_Regleroptimierung.md, heute Phase <N>. Lies zuerst
python/CLAUDE.md und den Plan. Regeln: die Vorausrechnung schreibt nie in den
echten Zustand; mit unveränderten Verstärkungen muss sie bitgleich zum echten
Lauf sein; Übernehmen geht durch runner.editing(); kein Regler wird umgebaut;
Kommentare englisch. Arbeite nur an dieser Phase, lass pytest laufen, bevor du
weitermachst, und trage am Ende Stand und neue Regeln in CLAUDE.md ein.
Behaupte nichts über die Regler, was du nicht nachgelesen oder gemessen hast.
```

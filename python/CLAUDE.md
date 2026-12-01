# Biofermentation Simulation — Python

Python-Neuimplementierung der MATLAB-App-Designer-Anwendung Version 2.x.
Plattformen: Windows und macOS, verteilt als einzelne ausführbare Datei.

## Sprache

- Antworten im Chat: **Deutsch**
- Alle Code-Kommentare und Docstrings: **Englisch**

## Referenzdokumente

| Dokument | Rolle |
|---|---|
| `~/Documents/Biofermentation Simulation Version 2.2/Anweisungen/CLAUDE.md` | **Fachliche Referenz.** Beschreibt die MATLAB-Architektur: Datenmodell (`app.p`/`app.v`/`app.a`), Preallokations-Prinzip, Phasenautomat, Reglerlogik, DB-Regeln, bekannte Schema-Probleme. Diese Datei ist der Ist-Zustand, aus dem portiert wird — nicht der Zielzustand. |
| `~/Documents/Biofermentation Simulation Version 2.2/Anweisungen/Projektplan_Python_Migration.md` | **Phasenplan.** Neun Phasen mit Abschnittsnummern; wird eingehalten. |
| `~/Documents/Biofermentation Simulation Version 2.2/` | MATLAB-Quellcode als Übersetzungsvorlage (`Escherichia_coli/`, `Pichia_pastoris/`, `*.mlapp`). |
| `FEHLER.md` | **Fehlerliste.** Jeder bekannte Fehler mit Herkunft (MATLAB, Portierung, Daten), Wirkung und Stand. Neue Funde kommen dort hinein, behobene bleiben mit ihrer Nummer stehen. |
| `docs/verification_escherichia_coli.md` | **Verifikationsbericht.** Wogegen geprüft wurde, mit welchem Ergebnis, in welchem Fenster und warum es keine globale Toleranz geben kann. |

Der MATLAB-Code wird **nicht** verändert. Er ist Lesequelle, sonst nichts.

### An den Quellcode der `.mlapp`-Dateien kommen

Die Organismusmodelle liegen als `.m` offen, die gesamte Oberflächenlogik
aber in `.mlapp`-Dateien — und die sind ZIP-Archive. Der Code steht in
`matlab/document.xml`, verteilt auf `<w:t>`-Elemente:

```python
import re, html, zipfile
with zipfile.ZipFile("ControlApp.mlapp") as z:
    xml = z.read("matlab/document.xml").decode("utf-8", "replace")
code = "".join(html.unescape(t) for t in re.findall(r"<w:t[^>]*>(.*?)</w:t>", xml, re.S))
```

`ControlApp.mlapp` ergibt so 3737 Zeilen mit `loadPhases`, `savePhases`,
`saveProject`, `conditionCheck`, `checkStartCondition`, `createPhasePanel`
und dem Timer-Callback `calculationFcn`. `FigureApp.mlapp` enthält
`calculateYLimits` und `plotFlags`, `ClosingScreen.mlapp` und
`SelectProject.mlapp` die Lösch- und Anlegepfade.

Ohne diesen Schritt ist die halbe Vorlage unlesbar.

---

## Zielarchitektur

Python 3.11+, PySide6 (Qt) für die GUI, pyqtgraph für Live-Plots, scipy für
die ODE-Integration, `sqlite3` aus der Standardbibliothek, PyInstaller für die
Verteilung.

Was aus MATLAB unverändert übernommen wird, weil es sich bewährt hat:

- **Zwei DB-Zugriffe pro Session.** Einmal laden beim Start, einmal schreiben
  am Ende. Während der Simulation kein Datenbankzugriff. Alle Editoren lesen
  aus dem Speicher.
- **Preallokation.** Zeitreihen wachsen blockweise, nicht elementweise.
- **Grid komplett neu aufbauen** statt einzelne Spaltenbreiten pflegen
  (`rebuildGridColumns` → `rebuild_grid`).
- **Guard-Flag gegen Race Conditions** zwischen Timer-Tick und UI-Callback.

Was neu ist:

- **Plugin-Registry** für Organismusmodelle (`@register` + `discover_organisms`).
  Ein neues Modell ist ein Ordner mit einer Klasse — kein Eingriff in
  bestehenden Code, keine manuellen Einträge in `organismTab`/`modelTab`.
- **YAML-Konfigurationsebene** für reine Parameterdefinitionen, damit
  Anwender ohne Python-Kenntnisse Parameter ergänzen können. Die ODE bleibt
  Code: Parameterverwaltung ist Konfiguration, Kinetik ist Programm.
- **Automatisches Backup** nach jedem Speichern (in MATLAB nie umgesetzt,
  die DB ist dort zweimal korrupt geworden).

---

## Verzeichnisstruktur

```
biofermentation_sim/
├── pyproject.toml
├── README.md
├── CLAUDE.md
├── .github/workflows/ci.yml      Lint + Tests auf Linux/Windows/macOS
├── docs/                         Handbuch (Phase 8)
├── src/biofermentation/
│   ├── db/                       Zugriffsschicht (Phase 1)
│   ├── core/                     Zustand, Preallokation, Runner (Phase 2/4)
│   ├── organisms/                Basisklasse, Registry, Modelle (Phase 2)
│   │   ├── escherichia_coli/
│   │   └── pichia_pastoris/
│   ├── control/                  Phasenautomat, Regler (Phase 3)
│   ├── gui/
│   │   ├── windows/   StartingScreen, SelectProject, CreateProject,
│   │   │              ControlApp, FigureApp, DataTable
│   │   ├── widgets/   Regler-Panels, Phasenraster, Plot, Variable Pool, Log
│   │   └── dialogs/   Phasen-, Parameter-, Plot- und Exporteditoren
│   └── resources/SimulationAppDB_template.db
├── tests/
│   ├── reference_data/           MATLAB-Referenzläufe + Exportanleitung
│   ├── test_db.py
│   ├── test_organisms.py
│   └── test_control.py
└── build/                        PyInstaller-Specs (Phase 7)
```

---

## Konventionen

### Datenbank

- **Immer** `with get_connection(path) as conn:` — nie `sqlite3.connect(` ohne
  Context-Manager, nie eine globale Verbindung. In der MATLAB-Version sind
  mehrfach Bugs durch nicht geschlossene Verbindungen und verschachtelte
  Transaktionen entstanden; das ist der Grund für diese Regel.
- Keine verschachtelten Transaktionen. Ein Block, eine Verbindung.
- `COUNT(*)` statt `MAX()` zur Existenzprüfung.
- NaN-Preallokationsslots vor jedem Schreibvorgang herausfiltern.
- `PRAGMA foreign_keys = ON` und `journal_mode = WAL` setzt
  `get_connection` selbst. `readonly=True` öffnet im SQLite-Readonly-Modus und
  lässt WAL in Ruhe.
- Ein Block, eine Verbindung, **eine** Transaktion: `get_connection` öffnet
  `BEGIN` und schließt mit `COMMIT` oder `ROLLBACK`. `save_project` schreibt
  Parameter, Zeitreihen, Phasen und Log gemeinsam darin.
- **NaN wird nie geschrieben.** Preallokationsslots werden vor dem Upload
  gefiltert, NaN-Messwerte erzeugen keine `dataTab`-Zeile und kommen als NaN
  zurück. MATLAB schrieb dort 0 — aus „nicht gemessen" wurde eine gemessene
  Null.
- Der Default-Datensatz unter `resources/defaults/` ist der Wiederaufbaupfad:
  23 CSVs, `load_defaults()` / `export_defaults()`. Projektdaten sind nicht
  enthalten. Details in `resources/defaults/README.md`.

### Namensgebung

Die Fachnotation aus dem MATLAB-Modell wird **wörtlich beibehalten**: `cXL`,
`cS1L`, `qXpX`, `NSt`, `FR1`, `kLa`, `thetaL`, `pO2`. Eine Umbenennung nach
snake_case würde jeden Vergleich mit dem MATLAB-Referenzlauf unlesbar machen.
Die entsprechenden `pep8-naming`-Regeln sind in `pyproject.toml` deshalb
bewusst abgeschaltet (`N803`, `N806`, `N815`, `N816`). Für alles andere gilt
normales PEP 8.

Die drei Zustandsbehälter behalten ihre Rollen aus MATLAB:
`p` = Parameter, `v` = Variablen-Zeitreihen, `a` = Hilfsgrößen und
Reglerzustände (seit 3.1.0 als Schnappschuss des gespeicherten Schritts in
`run_stateTab`, F-12).

### Tests

- Nach jeder Änderung `pytest`, erst weitermachen wenn grün.
- Gegen eine Kopie der echten Datenbank testen, nicht gegen Mocks.
- Kein ODE-Code ohne vorliegenden Referenzlauf. `test_organisms.py`
  überspringt die Vergleichstests, solange die CSV fehlt — ein Test, der ohne
  Referenz grün ist, beweist nichts.

---

## Altlasten in der Datenbank — Stand nach Phase 1

`db/apply_migration()` behebt alle fünf. Angewendet auf das mitgelieferte
Template; **auf die produktive `SimulationAppDB.db` im MATLAB-Ordner noch
nicht**. Der Aufruf ist idempotent und legt vorher eine Kopie an.

`apply_migration()` ist der Einstiegspunkt, nicht das SQL-Skript allein:
Punkt 5 sind zwei `ALTER TABLE ADD COLUMN`, und SQLite kennt dafür kein
`IF NOT EXISTS`. In `migrate_schema.sql` müssten sie als Tabellenneuaufbau
stehen — der beim nächsten Lauf beide Spalten samt Inhalt wieder wegwirft.
Deshalb stehen sie als `LOG_COLUMNS` in `migrate.py`.

1. **`processTab.start_typeID`/`end_typeID` zeigten auf `process_typeTab`**,
   gespeichert sind aber Bedingungstypen aus `process_conditiontypeTab`
   (1, 2 für Start; 6, 7 für Ende). 12 Fremdschlüsselverletzungen. **Behoben.**
2. **`MATCH SIMPLE` an allen Foreign Keys. Entfernt.** Anders als bisher
   angenommen war das nie die Ursache für unzuverlässige Cascades: SQLite
   parst die Klausel und ignoriert sie, MATCH SIMPLE *ist* die einzige
   Semantik, die SQLite kennt. Der reale Grund ist `PRAGMA foreign_keys`, das
   pro Verbindung standardmäßig **aus** ist — `get_connection` setzt es jetzt.
3. **`UNIQUE (projectID, parameterID)` auf `project_parameterTab`.** War im
   Template bereits vorhanden; die Migration erzwingt es trotzdem, weil die
   produktive DB den Stand nicht zwingend hat. Ermöglicht das Upsert in
   `save_project`.
4. **BIOSTAT B trug die Werte des BIOSTAT ED** bei sechs Parametern, acht
   Zeilen fehlten ganz. **Behoben** aus `Parameter Overview.xlsx`. Die
   Bioreaktoren sind die einzige Stelle, an der die Excel gegenüber der
   Datenbank Vorrang hat — überall sonst gilt die Datenbank.
5. **`logTab` fehlten `event_type` und `process_time`.** Die Anwendung führt
   fünf Felder pro Eintrag, die Tabelle hatte Platz für drei: der
   Ereignistyp landete als `[…]`-Präfix im Text, die Prozesszeit fiel weg.
   Ein wieder geöffnetes Projekt konnte seinen Log nicht rekonstruieren.
   **Behoben**, additiv. Bestandszeilen bekommen `NULL` und behalten ihren
   Text — `load_project_log()` liest das Präfix für sie zur Laufzeit heraus.
   Eine Schemamigration schreibt keine gespeicherten Daten um.

   Dazu: `_save_log` hat über `COUNT(*)` bestimmt, ab welchem Eintrag
   geschrieben wird. Das trägt nur, solange eine Sitzung genau einmal
   speichert und nie einen Log geladen hat. Jetzt trägt jeder Eintrag seine
   `logID`, und geschrieben wird, was noch keine hat.

6. **`processTab.processID` gehört der ganzen Tabelle, nicht dem Projekt.**
   Der Schlüssel ist tabellenweit `UNIQUE`, nummeriert wurde aber je Projekt:
   jedes neue Projekt fing bei 1 an, und das zweite, das gespeichert wurde,
   lief in die Phasen des ersten — `UNIQUE constraint failed`, und weil
   Parameter, Zeitreihen, Phasen und Log **eine** Transaktion sind, nahm der
   Einfügefehler die ganze Sitzung mit. `load_phases` fragt jetzt die ganze
   Tabelle, und `_claim_free_process_ids` heilt beim Speichern, was vorher
   falsch nummeriert wurde: eine Phase auf einer fremden Nummer bekommt eine
   freie und trägt sie in ihr Objekt zurück, damit `process_parameterTab`,
   Phasenraster und Plotmarkierungen dieselbe kennen. Zwei Phasen derselben
   Liste auf derselben Nummer bleiben ein Fehler und scheitern weiter laut.

7. **`tmax` war ein Parameter, den nichts liest.** Kategorie „Settings",
   `reading_rate` = `invisible`, also in keinem Dialog sichtbar — und in
   keiner Formel: weder die Python-Modelle noch die MATLAB-Quellen greifen
   ihn ab. Die beiden Fundstellen in `FigureApp.mlapp` sind eine lokale
   Variable für den x-Bereich des Plots und ein Tooltip dazu, gleicher Name,
   andere Sache. Er stand in `parameterTab`, in beiden Organismus-Defaults, in
   drei Modellen und in fünf Projekten und entschied nirgends etwas.
   Entfernt mit `repair.remove_dead_parameters()` — getrennt von `repair()`,
   weil das Falsches richtigstellt und dies Überflüssiges wegnimmt.
   **Die Referenz-CSVs behalten ihn**: sie halten fest, was der MATLAB-Lauf
   hatte, nicht was diese Datenbank haben soll.

8. **Kein einziger Index auf einem Fremdschlüssel.** SQLite legt für einen
   Fremdschlüssel keinen an, und in dieser Datenbank stand auch keiner von
   Hand: alles, was es gab, kam von UNIQUE- und Primärschlüsseln. Beim
   Löschen eines Projekts muss SQLite deshalb für **jede** gelöschte
   `timeTab`-Zeile die ganze `dataTab` durchsuchen.

   Gemessen an zwei Stunden Prozesszeit — 3 601 Zeitzeilen gegen 201 656
   Datenzeilen:

   | | Löschen |
   |---|---|
   | ohne Index | **22,84 s** |
   | mit Index | **0,28 s** |

   Die Schreibkosten sind nicht messbar (0,54 gegen 0,53 s fürs Speichern);
   bezahlt wird mit Dateigröße, 8,1 auf 11,0 MB. Sechs Indizes stehen jetzt
   in `migrate_schema.sql`, `CREATE INDEX IF NOT EXISTS`, also idempotent wie
   der Rest. **Behoben** — und es ist genau die Antwort, die in der
   Anforderung an Phase 5 schon vorgesehen war: „Ist das Löschen zu langsam,
   ist der Index das Mittel, nicht das Abschalten der Integritätsprüfung."

Die produktive DB hatte zusätzlich eine inkonsistente Freelist
(`integrity_check` meldete vier nie benutzte Seiten). Das Template ist über
`VACUUM INTO` erzeugt und dadurch bereinigt.

## Herkunft des Templates

`resources/SimulationAppDB_template.db` ist ein `VACUUM INTO`-Abzug der
produktiven `SimulationAppDB.db` vom 11. Mai. Inhalt identisch (73 Objekte,
3737 Zeilen, Schema unverändert), Größe 49,4 MB → 0,56 MB, weil 98,9 % der
Originaldatei aus freien Seiten bestanden. Das Original liegt unverändert im
MATLAB-Projektordner.

---

## Phasenfortschritt

| Phase | Inhalt | Stand |
|---|---|---|
| 0 | Fundament, Referenzdaten | **abgeschlossen**, bis auf die Referenzläufe und das GitHub-Repository |
| 1 | Datenschicht | **abgeschlossen** |
| 2 | Kern, Plugin-Architektur, ODE-Übersetzung | **abgeschlossen**, E. coli verifiziert, Pichia offen |
| 3 | Phasenautomat | **abgeschlossen** |
| 4 | GUI-Grundgerüst, Timer | **abgeschlossen** |
| 5 | ControlApp, Phasenmanager | **abgeschlossen** |
| 6 | Plot-Engine | **abgeschlossen** |
| 7 | Verteilung Windows/macOS | **abgeschlossen** |
| 8 | Dokumentation | **abgeschlossen** |
| — | UX-Durchgang nach dem ersten Anwendertest | **abgeschlossen**, 18 Punkte |

### UX-Durchgang — was daraus als Regel bleibt

Aus dem ersten Anwendertest kamen 18 Punkte, alle umgesetzt. Drei Erkenntnisse
gelten über den Anlass hinaus:

1. **`categoryTab.reading_rate` entscheidet, was während eines Laufs
   editierbar ist** — `cyclic` (97 Parameter: Sollwerte, Modi, Flags,
   Reglerverstärkungen, Feed Control), `once` (219: Anfangswerte wie `cS1L0`,
   Kesselgeometrie, Wachstumskinetik) und `invisible` (4, gar nicht
   angezeigt). Vor dem ersten Schritt ist alles Sichtbare editierbar, danach
   nur noch `cyclic`. **Dafür braucht die Datenbank keine neue Spalte.**
2. **Eine gestylte `QComboBox` verliert unter macOS das native Rendering**,
   und damit auch die Markierung der ausgewählten Zeile im Popup. Wer
   `QComboBox` in der QSS anfasst, muss `QComboBox QAbstractItemView` und
   dessen `selection-background-color` mitliefern.
3. **Ein `clicked`/`triggered`-Signal liefert ein `bool` als erstes Argument.**
   `plot_button.clicked.connect(self.open_plot)` ruft `open_plot(False)` auf,
   und `False` landete als `template_id` in der Datenbankabfrage. Slots mit
   optionalen Argumenten immer über ein `lambda` anbinden.
4. **Ein einfaches `QWidget` malt keinen Stylesheet-Hintergrund**, solange
   nicht `WA_StyledBackground` gesetzt ist. Betrifft alle Tabseiten; die
   Erlaubnis steht im Code, die Farbe in der QSS.
5. **Der Zustand des Phasenautomaten steht in `processTab`.** Beim Laden
   eines Projekts muss die laufende Phase übernommen werden
   (`adopt_active_phase`), sonst startet der Automat sie neu.
6. **Eine gestylte QSS-Regel nimmt dem Stil das Zeichnen ab.** Betrifft
   inzwischen drei Stellen: das Combobox-Popup, den `:checked`-Zustand einer
   QPushButton und den Kasten einer QCheckBox — die Häkchen wurden weiter
   gezeichnet, aber ein nicht angehaktes Feld war unsichtbar, und eine Liste
   davon sah leer aus. Wer ein Widget anfasst, muss auch seine Unterelemente
   mitliefern. Umgekehrt gilt: Finger weg von `QComboBox::drop-down`, sonst
   ist der Ausklapppfeil weg und aus Rahmen lässt sich keiner bauen.
7. **`isVisible()` ist keine Zustandsabfrage.** Ein Widget in einem nicht
   angezeigten Dialog meldet `False`, egal wie es gesetzt wurde. Für "ist
   dieses Feld gerade gemeint?" gilt `isVisibleTo(parent)` — oder besser die
   Bedingung selbst, so wie `PhaseEditor.accept()` den Phasentyp liest statt
   den Reservoir-Dropdown zu fragen.

### Ein Projekt zur Zeit

Jeder Weg aus einem Projekt heraus geht durch `ControlWindow.confirm_leave()`:
das Schließkreuz, Exit, und die beiden Menüeinträge, die ein anderes Projekt
öffnen. Gefragt wird mit `ClosingDialog` nach `ClosingScreen.mlapp` — Name,
Autor und Beschreibung, dann speichern, verwerfen, löschen, exportieren oder
abbrechen.

- **Vorher blieb das Control-Fenster stehen**, wenn man "Start new project"
  wählte, und ein zweites ging daneben auf. Wer das zweite und danach den
  Startbildschirm schloss, nahm das erste ungefragt und ungespeichert mit.
  `SimulationApp.release_current_project()` steht jetzt vor
  `show_create_project`, `show_select_project` und `open_project`.
- **Der Export schließt den Dialog nicht.** Exportieren ist keine Entscheidung
  über das Projekt, und eine ist noch fällig.
- **Die drei Textfelder werden mit dem Speichern geschrieben**, nicht beim
  Tippen. Im Original feuert jedes Feld sein eigenes `UPDATE` — auch auf dem
  Weg zum Löschen.
- **Löschen fragt ein zweites Mal.** Es ist nicht zurückzunehmen.
- **Ein Test, der eine Wanduhr befragt, prüft die Maschine, nicht den Code.**
  `test_the_timer_actually_runs` wartete 60 ms und verlangte danach einen
  gerechneten Schritt; auf dem Windows-Runner reichte das nicht, weil der
  erste Tick eine ODE löst. Gewartet wird jetzt **auf die Bedingung**, mit
  großzügiger Frist — eine langsame Maschine wird damit langsamer statt rot,
  und ein wirklich toter Timer fällt weiter auf.
- **In Tests beantwortet `conftest.py` den Dialog** mit "verwerfen", ohne ihn
  zu zeigen. `confirm_leave()` läuft dabei wirklich; ein modaler Dialog in
  einer Fixture ist ein hängender Testlauf, und das ist zweimal passiert.

### Was eine Installation zeigt

`settings.yaml` neben der Datenbank, die dritte Datei dort nach `style.qss`
und `control_options.yaml`. Geschrieben vom Dialog hinter **Settings…** auf
dem Startbildschirm — wo vorher der Model Configurator saß, der nie portiert
war und abgeschaltet herumstand.

- **Tabs abschalten**: Controllers, Variable Pool, Process Manager und Log.
  Control Options und Information stehen nicht zur Wahl — ein Fenster ohne
  sie ist kein Kontrollfenster.
- **Studierendenansicht**: Δt bleibt sichtbar, aber nicht änderbar, und der
  Speedfactor wird gar nicht erst gezeigt. Ein Lauf, den alle mit derselben
  Schrittweite gestartet haben, ist vergleichbar; einer, bei dem jede Maschine
  ihren eigenen Faktor hatte, nicht. Der Speedfactor ändert am Ergebnis
  nichts und an der Wartezeit alles — deshalb weg statt gesperrt.
- **Ein abgeschalteter Tab wird trotzdem gebaut** und nur nicht eingehängt.
  Das Fenster frischt seine Seiten beim Namen auf; eine Seite, die es nicht
  gibt, müsste überall abgefragt werden statt einmal hier. Die Seiten hängen
  dafür an `self.pages` — ein Widget ohne Elternteil und ohne Python-Referenz
  wird eingesammelt und nimmt Log-Ansicht und Phasenraster mit.
- **Eine kaputte Datei zeigt alles.** `load_settings` fängt jeden Fehler und
  liefert die Vorgabe plus den Grund, den das Fenster in den Log schreibt:
  Einstellungen, die etwas verstecken, dürfen nicht in Richtung Verstecken
  scheitern.
- **Gelesen wird beim Öffnen eines Projekts**, nicht laufend. Ein offenes
  Fenster behält, womit es gebaut wurde, und der Dialog sagt das, statt so zu
  tun als ob.
- **Die Studierendenansicht steht im Fenstertitel.** Sie ist die einzige
  Einstellung, die ändert, was das Fenster kann; ein gesperrtes Δt ohne
  Erklärung daneben liest sich als Defekt.

### Ein Modus ist ein Name, eine Zahl ist eine Zahl

`gui/values.py` ist die eine Stelle, durch die Phasenraster, Parameterdialoge
und Log ihre Werte hindurchschreiben. Zwei Fragen, beide übers Lesen, nicht
übers Rechnen.

- **`Mode_pO2 = 3` sagt niemandem etwas**, und die Datenbank sagt seit jeher
  „pO2-Gasmix" — in `parameter_controlmodesTab`. Die Regelpanels zeigen die
  Namen von Anfang an; Parameterdialog, Phasendialog und Log druckten die
  rohe Zahl, und ein Log, aus dem niemand herauslesen kann, was eingestellt
  wurde, protokolliert nichts. `mode_table(setup.p_modes)` wird einmal im
  Fenster gebaut und weitergereicht.
- **`ModeBox` ist ein `QComboBox`, der `value`/`setValue`/`decimals`/
  `valueChanged` beantwortet** — dieselbe Abmachung wie `SegmentedControl`
  und `RotarySelector` bei den Panels: die Editoren tragen ihn, ohne zu
  wissen, welche der beiden Sorten sie halten. `decimals()` ist 0, damit
  `_differs` bei einem halben Schritt vergleicht; zwei Modi liegen eine ganze
  Zahl auseinander.
- **Eine Modusnummer, die die Datenbank nicht benennt, bleibt eine Zahl.** Sie
  bekommt einen eigenen Eintrag „7 (unknown)", statt still zum ersten Modus
  der Liste zu werden. Ein Rateversuch läse sich wie eine Tatsache.
- **Die grüne Markierung eines geänderten Feldes trägt einen Typselektor.**
  Ein Stylesheet ohne Selektor vererbt sich an die Kinder, und die
  Auswahlliste einer Combobox *ist* ein Kind: grün eingefärbt nimmt sie die
  Auswahlmarkierung mit — dieselbe Falle, der `default.qss` schon einen
  Absatz widmet.
- **Mindestens drei Nachkommastellen, und mehr, wo die Zahl mehr hat.**
  `format_number` misst das, statt es zu raten: die erste Stelle, ab der
  Runden den Wert nicht mehr ändert, ist die, die er hat. Zwei Stellen machten
  aus einem 0,005-h-Timer „0.00 h" — eine Bedingung, die nie auslöst und
  sofort auslöst.
- **Eine gemessene Zeit wird gerundet, eine eingestellte nicht.** Die
  Endzeit einer gelaufenen Phase kommt aus der Aufsummierung und trägt deren
  Arithmetik hinter sich her: 8.502222222223 h sind 8,502 h mit Rauschen.
  Der Timer daneben ist eine Zahl, die jemand eingetippt hat, und behält jede
  Stelle. Deshalb `cap=3` für `condition.time` und die Vorgabe für alles
  andere.

### Eine gelaufene Phase ist ein Protokoll, kein Plan

Abgeschlossene und laufende Phasen sind nicht mehr zu bearbeiten, nicht nur
nicht zu löschen. Der Automat hat ihre Bedingungen bereits gelesen und ihre
Parameter bereits angewandt; eine Änderung danach schriebe einen Plan, der
den gelaufenen Prozess nicht beschreibt. Die beiden Gründe, aus denen eine
Schaltfläche tot ist, sagen weiter Verschiedenes — „Pause the process to edit
a phase" gegen „A running or completed phase cannot be edited".

### Δt speichert, der Refresh zeigt

`sync_interval_to_dt()` hängt den Timer an `deltatsec` — ein Tick je Schritt,
damit ein Speedfactor von 1 Echtzeit bleibt. Das ist die Vorgabe und war
bisher die einzige Möglichkeit, und sie macht ein großes Δt unbenutzbar: Δt
bestimmt, wie viele Messwerte entstehen (bei 2 s sind es 1800 je Stunde und
Variable, gemessen 1 443 624 Werte für 14,3 h), gekoppelt bestimmt es aber
auch, wie oft der Bildschirm sich rührt.

- **`Settings.interval_ms(dt)` ist die eine Stelle, die die Frage
  beantwortet.** Fenster und Einstellungsdialog können sich damit nicht
  darüber uneinig werden, was die Einstellung bedeutet.
- **Entkoppeln ändert das Tempo, nicht nur die Glätte.** Δt geteilt durch
  Refresh *ist* der Faktor gegenüber der Wirklichkeit — bei Δt = 10 s und 2 s
  Refresh läuft es fünffach. Das steht so im Dialog und im Handbuch, weil
  jemand sonst eine ruhigere Anzeige erwartet und einen schnelleren Prozess
  bekommt.
- **`_set_dt` darf den Takt nicht mehr blind nachziehen.** Entkoppelt hat der
  Anwender ihn gesetzt, und eine Änderung an Δt überschriebe ihn.
- **Ein Refresh von 0 wird abgewiesen, nicht benutzt.** Ein QTimer mit
  Intervall 0 feuert, so schnell die Ereignisschleife kann; das Fenster wäre
  nicht mehr zu bedienen. `load_settings` prüft 0,05 bis 600 s und fällt
  sonst auf die Vorgabe zurück, mit Begründung für den Log.

### Δt rechnet, das Speicherintervall schreibt

Δt war bis hierhin für zwei Dinge zuständig, die nichts miteinander zu tun
haben: wie fein gerechnet wird, und wie viele Zeilen in der Datei landen. Wer
die Datei kleiner haben wollte, musste Δt vergrößern — **und bezahlte mit der
Regelung**: pO2-RMS 9,1 bei Δt = 2 s, 25,3 bei 10 s, 37,0 bei 20 s, 120,9 bei
60 s (pH und Temperatur bleiben flach). Die pO2-Verstärkungen sind bei 2 s
bestimmt worden; ein anderes Δt ist ein anderer Prozess.

`Settings.storage_interval` trennt die beiden Fragen. Jeder n-te *berechnete*
Schritt wird geschrieben, gerechnet wird weiter jeder.

- **Der letzte Schritt wird immer geschrieben**, unabhängig vom Intervall.
  Ein fortgesetzter Lauf beginnt beim jüngsten gespeicherten Punkt; wäre der
  nicht der letzte gerechnete, verschwände jedes Mal ein Stück Prozess.
- **Ausgedünnt wird nach Index, nicht nach Zeit.** `i % step == 0` über die
  ganze Reihe hält das Raster über mehrere Speichervorgänge hinweg stabil —
  sonst bekäme jeder Speichervorgang seinen eigenen Versatz und die Reihe
  wäre nach dem dritten Mal nicht mehr äquidistant.
- **`_save_series` fragt `MAX(process_time)`, nicht `COUNT(*)`.** Die alte
  Fassung nahm die Zeilenzahl in `timeTab` als Index in die Speicherarrays —
  das trägt nur, solange jeder Schritt gespeichert wird. Mit Ausdünnung wären
  bei jedem weiteren Speichern genau die falschen Schritte geschrieben worden.
  Das ist **keine** Existenzprüfung; die Konvention „`COUNT(*)` statt `MAX()`"
  weiter oben gilt für die Frage „gibt es das?", hier geht es um „wie weit
  sind wir gekommen?".
- **Gefragt wird zweimal**: in den Einstellungen als Vorgabe, und im
  Schließen-Dialog für den Lauf in der Hand. Der Moment des Speicherns ist
  der einzige, in dem jemand weiß, wie lang der Lauf geworden ist — und der
  letzte, in dem die Entscheidung noch möglich ist.
- **Ein ausgedünnter Speichervorgang sagt es.** „Saved 5040 time points (one
  step in 5)" — fehlende Zeilen sehen sonst aus wie verlorene Zeilen, und
  diese Datenbank hat schon einmal welche verloren. Formuliert wird mit „one
  step in n", nicht mit „every nth step": die Zahl kommt aus einem Spinfeld,
  englische Ordinalzahlen kommen dort nicht heraus.
- **Der Einstellungsdialog kennt kein Δt.** Er wird vom Startbildschirm
  geöffnet, wo kein Projekt offen ist; `EXAMPLE_DT` steht deshalb als
  *Beispiel* in der Erklärung, statt als Tatsache. Der Schließen-Dialog kennt
  es und rechnet in Sekunden.

### Was im Log steht, und was man davon sieht

Drei Sorten Einträge und zwei Schalter darüber. **Parameter Value Change** ist
der laute Normalfall, **Operation** der neue: Plot geöffnet, Datentabelle
geöffnet, Prozess pausiert, Δt geändert — was mit der *Anwendung* gemacht
wurde, nicht mit dem Prozess. Alles andere (Phasenereignisse, Phaseninfos,
Prozess, Projekt, Fehler) steht immer da.

- **Geschrieben wird immer, gezeigt nicht.** Der Filter arbeitet auf den
  Datensätzen, nicht auf dem Text: ein nachträglich gesetzter Haken zeigt die
  ganze Sitzung, nicht nur das, was danach kommt. Und der Export bekommt
  ohnehin alles — ein Log, der nur zeigt, was gerade angehakt war, wäre als
  Protokoll wertlos.
- **Operationen starten ausgeblendet.** Sie sind die häufigsten Einträge und
  die uninteressantesten für die Frage, die jemand an einen Log stellt.

### Wer in `p` schreibt, muss die Panels anfassen

`refresh()` füllt nur Messwerte nach — und zwar mit Absicht: es läuft nach
jedem Block, und ein Sollwertfeld neu zu setzen, während jemand hineintippt,
nähme ihm die halb getippte Zahl weg. Sollwerte, Modi und Schalter liest
`ControlPanel.load()`, und das lief bisher nur beim Öffnen des Fensters und
nach einem Dialog.

**Eine Phase schreibt aber auch in `p`.** Eine „Update Parameter Set"-Phase
setzte `Mode_feed` auf Closed loop, und der Tab zeigte weiter „Manual" — die
eine Stelle, an der jemand nachsieht, was der Prozess gerade tut, zeigte das
Gegenteil. `load_panels()` hängt jetzt an `_phase_changed`; die Parameter sind
zu diesem Zeitpunkt schon angewandt, weil `check_start` sie schreibt und der
Runner erst danach sendet.

### F-01 behoben bis in die Projekte (18.11.2026)

Die invertierten Feed-Verstärkungen von Pichia-Reservoir 2 waren nur in den
Vorgaben der mitgelieferten Vorlage korrigiert. Eine Datenbank von vorher —
die des Anwenders — trug sie weiter in beiden Pichia-Modellen und einem
Projekt, und jedes neue Pichia-Projekt bekam den umgekehrten Regler wieder.
Jetzt prüft `correct_pichia_feed_gains` Vorgaben, Modelle und Projekte
**einzeln** (die erste Fassung entschied allein an `default_modelTab` und hätte
eine Datenbank mit falschen Modellen übersehen) und läuft beim Programmstart,
mit Kopie `.pre-correction.db` nur dann, wenn es etwas zu ändern gibt.

- **Projekte mit gespeicherter Aufzeichnung behalten ihre Werte** und stehen
  im Bericht unter `kept`: ihr Lauf wurde damit gerechnet. Die Regel „ein
  Projekt behält seine Werte" gilt damit weiter für alles Aufgezeichnete;
  korrigiert wird nur, was noch nicht gerechnet hat. Gemessen: 519, 520 und
  783 (Datenbank des Anwenders) haben keine Zeitreihen.
- **Ein korrigiertes Projekt sagt es im Log**, beim ersten Öffnen nach dem
  Start.
- Vorlage-Datenbank korrigiert (519, 520). Fehlerliste: `FEHLER.md`, F-01.

### Prozessvorlagen (ab 18.11.2026)

Plan: `Projektplan_Prozessvorlagen.md`. Phase 0 (Gegenlesen), Phase 1
(Datenbank), Phase 2 (Kernlogik, `control/templates.py`), Phase 3
(Speichern), Phase 4 (Laden, Einstellung) und Phase 5 (Dokumentation,
Abnahme) am 18.11.2026. **Abgeschlossen.**

**Abnahme** (`tests/test_process_template_acceptance.py`): ein Prozess, im
Fenster von Projekt 716 entworfen und über `save_process_template`
gespeichert, in einem *neuen* Projekt desselben Modells über
`load_process_template` geladen; ein zweites neues Projekt bekommt dieselben
Phasen von Hand (`add_phase`, dann die Felder). Beide laufen 240 Takte auf dem
eigenen Runner: alle Reihen bitgleich, Phasenzeiten und Parameter gleich, der
Feed hat gerechnet. Gegenprobe: gehen die Parameter beim Laden verloren, ist
er rot.

**Die neuen Tabellen erben keine Altlast** (Abschnitt „Altlasten in der
Datenbank"): `start_operatorID` zeigt auf `process_operatorTab` (Test), jeder
Fremdschlüssel hat einen Index, die Bedingungstypen zeigen auf
`process_conditiontypeTab`.

- **Drei eigene Tabellen**, `process_templateTab` (an `modelID`, kaskadiert),
  `process_template_phaseTab` (Reihenfolge über `position`),
  `process_template_parameterTab`. Nicht `processTab`: dort hängen Status,
  Zeitstempel und eine tabellenweit eindeutige `processID` dran.
- **Das SQL steht einmal**, in `db/migrate.py` (`TEMPLATE_TABLES`).
  `apply_migration` und der Programmstart (`ensure_template_tables`) rufen
  dieselbe Funktion.
- **Bewusste Ausnahme von „zwei DB-Zugriffe je Sitzung"**, im Modulkopf von
  `db/process_templates.py` benannt: Speichern und Auflisten einer Vorlage
  sind eigene kurze Transaktionen aus einem Dialog, die keine Zeile des
  laufenden Projekts berühren.
- **Eine Vorlage ist ein Plan, kein Lauf:** ohne Status, ohne `start.time`
  und `end.time`, und ohne die Ergebnisse einer Feed-Phase (`t{n}j`,
  `cXL{n}j`, `FR{n}j`) — in den mitgelieferten Projekten sind das die
  einzigen Parameter ihrer Fed-Batch-Phasen.
- **Vorlagen sind Anwenderdaten**, nicht im CSV-Satz; `load_defaults`
  verweigert, solange es welche gibt.
- `model_usage` zählt sie, `delete_model` nimmt sie mit und sagt wie viele
  (Löschdialog), `duplicate_model` kopiert sie.
- **Platzieren ist eine reine Funktion** (`place_template`): Liste rein, neue
  Liste raus, die alte bleibt unverändert. Begonnene Phasen bleiben dieselben
  Objekte, damit ihr Protokoll (Zeiten, von einem Feed geschriebene Werte)
  erhalten bleibt. Danach übernimmt `hand_over` die Liste in den Automaten und
  sucht `current` neu.
- **„Begonnen" ist eine Funktion**, `is_started` — der Process Manager sperrt
  damit, das Ersetzen behält damit.
- **Abnahme gemessen:** ein Prozess für Projekt 716, als Vorlage gespeichert,
  geladen und platziert, rechnet bitgleich wie derselbe Prozess von Hand.
- **Speichern in der Oberfläche:** Menü „Process" und Schaltflächen „Save as
  template…" / „Load template…" unten rechts im Process Manager, unter der
  Scrollfläche (immer sichtbar); das „+" steht allein in der Phasenreihe. Erlaubt auch bei laufendem Prozess (ändert nichts am
  Lauf), speichert das Projekt nicht mit, Logeintrag als Operation. Gleicher
  Name → Rückfrage, dann Ersetzen in einer Transaktion.
- **Laden nur bei stehendem Prozess.** Passt eine Vorlage nicht, wird sie mit
  allen Gründen abgewiesen, nie angepasst. Ersetzen fragt zweimal. Die
  Phasenliste wird an Ort und Stelle ersetzt (`setup.phases[:] = …`), nicht
  neu zugewiesen — Automat und Fenster halten dasselbe Objekt.
- **`Settings.process_templates`** (Vorgabe an) blendet Menü „Process" und
  beide Schaltflächen aus. Eine Kursvorgabe, keine Sperre: `settings.yaml` ist
  eine Textdatei.

### Löschen neben einer aktiven Phase startete diese neu (18.11.2026)

Gefunden beim Gegenlesen für die Prozessvorlagen
(`Projektplan_Prozessvorlagen.md`, P0-1). `delete_phase` setzte nach jedem
Löschen `runner.phases.current = None`. Ist dabei eine Phase aktiv, findet
`check_start` keine wartende, nimmt die nach der letzten abgeschlossenen — die
aktive — und startet sie erneut: Startzeit überschrieben, Aktionen ein zweites
Mal angewandt. Gemessen an Projekt 519 (gespeichert mit aktivem „Fed Batch"):
eine kommende Phase gelöscht, ein Takt, Startzeit 3,502 h → 0,0 und `FR1j`
0,0545 → 0 l/h. Jetzt sucht `adopt_active_phase()` die aktive Phase wieder,
dieselbe Funktion wie beim Laden. **`current` ist ein Index in die Liste und
wird nach jeder Änderung der Liste neu bestimmt, nie geleert.**

### Ein fortgesetzter Lauf verliert seine Regler — gemessen

`a` wird nicht persistiert, und `initialize()` läuft beim Fortsetzen erneut
(„rebuild a, keep v"). `init_controller_states` setzt dabei **jeden I- und
D-Anteil auf null**. Das ist die MATLAB-Struktur und war nie gemessen.

Nachgemessen an Projekt 716, eine Stunde rechnen, speichern, neu laden, eine
Stunde weiter — gegen denselben Lauf ohne Unterbrechung:

| | durchgehend | nach Neuladen |
|---|---|---|
| I-Anteil Rührerregler | 0,2194 | **0,0000** |
| Rührerdrehzahl `NSt` | 469 rpm | **1276 rpm** |
| pO2-RMS der zweiten Stunde | 7,06 | **9,85** |
| `cXL` am Ende | 5,802 | 5,652 |

Der Regler fängt also bei null an und fährt den Rührer auf fast das Dreifache,
während der Prozess an derselben Stelle steht. Es ist **nicht** dasselbe wie
die fehlenden Messwerte aus `variable_handlingTab`: dort fehlen Zeitreihen,
hier fehlt der Zustand des Reglers, und der steht in keiner Tabelle.

**Behoben in 3.1.0 (F-12, Auftrag des Anwenders 30.11.2026)** — siehe
„Behobene MATLAB-Fehler in 3.1.0".

### Ein wieder geöffnetes Projekt ist schon beimpft

`a` wird nicht gespeichert, und `initialize` setzt `inoc_occ` nur für einen
frischen Zustand — `init_variables` läuft nicht mehr, sobald Schritte
gespeichert sind. Ein fortgesetzter Lauf kam deshalb mit `inoc_occ` = 0
zurück, während `f_Inoc` noch 1 war: genau das Paar, das das Modell als „jetzt
beimpfen" liest. Der nächste Schritt ersetzte die gewachsene `cXL` durch
`cXL0` und setzte `ToI`, von dem der Antischaumtimer zählt, auf den Moment des
Öffnens. Beides still — sichtbar war nur die Lampe, die erst mit dem ersten
Schritt anging, und genau die hat es gemeldet.

**Die Zeitreihe sagt, was war.** Biomasse im Kessel heißt beimpft, und der
Schritt, der den ersten positiven Wert geschrieben hat, hat `t` des
Vorschritts als Beimpfungszeit vermerkt. `_adopt_inoculation` liest beides
daraus zurück; bei `f_InocStart` bleibt `ToI` auf 0, wie bei einem frischen
Lauf.

**Das Original hatte die Regel, die Portierung hat sie verloren.**
`Escherichia_coli_Initialization.m` schließt mit genau dieser Prüfung:

```matlab
if app.v.cXL(end) > 0
    app.a.inoc_occ = 1; % Flag that activates once inoculation has happened
else
    app.a.inoc_occ = 0;
end
```

Sie steht dort *nach* dem `f_InocStart`-Zweig und außerhalb davon, läuft also
auch für einen geladenen Lauf. Die Portierung hat den Zweig übersetzt und die
Prüfung danach nicht — `initialize()` ruft `init_variables` nur bei
`idx == 0`, und damit fiel beides zusammen weg. Ein Übersetzungsfehler, kein
geerbter: **beim Rückportieren nach MATLAB gehört dieser Punkt nicht auf die
Liste.** Die Lehre daraus ist allgemeiner — was in der Quelle *neben* einem
`if` steht, wird beim Übersetzen leicht Teil davon.

### Der Reglertab

Die Anwendung rechnet jeden Anteil jedes Reglers in jedem Schritt — und zeigte
davon nichts. Wer pO2 schwingen sah, sah nicht den I-Anteil auflaufen, und das
ist das Einzige, was es erklärt. Der Tab „Controllers" zeigt je Regelkreis
Sollwert, Messwert, Abweichung, die drei Anteile als vorzeichenbehaftete Balken
auf gemeinsamer Skala, die zugehörige Verstärkung und die Stellgrößen.

- **Der Organismus sagt, welche Kreise er fährt**, nicht die Oberfläche:
  `OrganismModel.control_loops`, eine Liste von `ControlLoop`. Darin stehen nur
  Namen — Schlüssel in `p`, `v` und `a` —, aufgelöst gegen den laufenden
  Zustand. Ein Modell, das seine Kreise nicht beschreibt, bekommt einen leeren
  Tab statt eines falschen. Beide mitgelieferten Organismen teilen sich
  `shared.CONTROL_LOOPS`; sie greifen dieselben Signale ab.
- **Zwei Anteile lagen nur in lokalen Variablen** — der P-Anteil des
  pH-Masters und P und D der Füllstandsregelung. Sie stehen jetzt zusätzlich in
  `a`. Das ändert keine Zahl: `a` wird vom Modell nicht zurückgelesen und nicht
  gespeichert. Nachgemessen ist es trotzdem — der E.-coli-Referenzlauf ist nach
  der Änderung unverändert.
- **Eine `numpy.float64` ist ein nulldimensionales Array** und antwortet auf
  `size` mit 1. Wer Skalare und Zeitreihen daran unterscheidet, hält jeden
  skalaren Anteil für eine Reihe mit einem Element und liest ab dem zweiten
  Schritt nichts mehr. `ndim` ist das richtige Merkmal.
- **Nur der sichtbare Tab wird neu gezeichnet**, wie bei Variable Pool auch.

### Was eine Phase an Parametern anbietet

`PHASE_PARAMETERS` in `control/phases.py` sagt, womit eine Phase arbeitet —
`{n}` steht für ihr Reservoir. Die Tabelle steht neben den Handlern, die sie
lesen, damit beides nicht auseinanderläuft.

- **Update Parameter Set** bekommt alles Zyklische; dafür ist der Typ da.
- **Exponentialfeed** bekommt die fünf, aus denen er `FRj` rechnet, für sein
  Reservoir und kein anderes. **Pulsfeed** die zwei, die er multipliziert.
  `reading_rate` spielt hier keine Rolle: diese Werte liest der Phasenhandler
  beim Start der Phase, nicht der erste Schritt des Laufs.
- **Manual und Stop** bekommen nichts, und ihre Schaltfläche ist abgeschaltet.
  Eine Liste von Feldern, die nichts bewirken, ist schlechter als keine.
- **Nicht dabei: `t{n}j`, `cXL{n}j`, `FR{n}j`.** Das sind Ergebnisse — die
  Phase schreibt sie beim Start, und sie zum Bearbeiten anzubieten hieße
  anzubieten, ihre eigene Aufzeichnung zu überschreiben.

**Die Abschnitte stehen in Lesereihenfolge**, nicht in Datenbankreihenfolge:
Parameters, Organism, Bioreactor, General (`SECTION_ORDER`). `categoryTab`
sortiert nach ID und schob damit General — Kalibrierkonstanten und Schalter —
über die Sollwerte, wegen derer der Dialog geöffnet wurde. Ein Abschnitt, den
die Liste nicht kennt, folgt hinten, statt sich dazwischenzudrängen.

**Ein Feld, das seinen Wert nicht darstellen kann, meldet eine Änderung, die
niemand gemacht hat.** `KD_gasmix` ist 1e-05, die `QDoubleSpinBox` hatte vier
Nachkommastellen, hielt also 0.0000 und gab das zurück: in jedem Phasendialog
stand „KD_gasmix: 1e-05 → 0", ungefragt. `_decimals_for()` gibt jedem Feld so
viele Stellen, wie sein Wert braucht, und `_differs()` misst in dem, was das
Feld zeigen kann (eine halbe letzte Stelle) statt in 1e-15.

### Die Bedienelemente der Control Options

Nach dem zweiten Anwendertest sind die Schalter und die Modusauswahl neu.
Beide sind selbst gezeichnet, aber **der Zustand liegt immer in einem
Qt-Element**, nie in der Zeichnung — Fokus, Tastatur und der
Accessibility-Baum kommen von Qt, von uns kommt nur die Optik.

- **`SlideSwitch`** trägt die Flags (`f_acid`, `f_alkali`, `f_cooling`,
  `f_heating`, `f_harvest`, `f_feed`). Ein `QAbstractButton` mit einer
  animierten `Property`; `set_state_now()` ist der Ladeweg — ohne Animation
  und ohne Signal, denn ein Schalter, der beim Öffnen eines Projekts von
  allein hinüberfährt, sieht aus, als hätte ihn jemand umgelegt. `ToggleSwitch`
  ist die Zeile darum: Beschriftung links, Schalter rechts, **keine Lampe**.
  Der Schalter ist grau, wenn er aus ist, und grün, wenn er an ist; eine Lampe
  daneben sagt dasselbe ein zweites Mal. Das gilt für den Schalter — der
  Modus-Wähler hat seine Lampe, siehe unten.
- **Zwei Modus-Wähler, dieselben vier Aufrufe.** `SegmentedControl` (Tasten)
  und `RotarySelector` (Drehschalter) beantworten beide
  `addItem`/`findData`/`setCurrentIndex`/`currentData` und heißen ihr Signal
  `currentIndexChanged` — damit tragen `select_data()` und `ControlPanel`
  jede Variante, ohne zu wissen, welche sie halten. **Welcher wo steht, sagt
  die Layoutdatei, je Panel** (`mode_selector:` als Name für alle oder als
  Zuordnung mit `default`); es ist Geschmack, keine Verdrahtung. Fünf Modi
  sind ein anderes Problem als zwei: pO2 trägt den Drehschalter, der Breite
  gegen Höhe tauscht (132 px Quadrat, keine Breite), der Rest die Tasten.
- **Die beiden Signallampen haben Luft nach oben.** Sie sitzen als
  Eckwidget in der Menüleiste, und ohne Rand oben und unten liegt die Lampe
  auf y = 0 — sie liest sich dann als Teil der Titelleiste statt als Teil der
  Anwendung. `LAMP_MARGIN` macht die Leiste um 2 × 7 px höher; eine Menüleiste
  richtet sich nach ihrem Eckwidget.
- **Die Lampe hat nur der Tastenwähler.** Eine Taste sagt, *welcher* Modus
  gewählt ist — blau, nicht grün, denn ob dieser Modus etwas regelt, ist eine
  zweite Frage, und die beantwortet die Lampe daneben. Der Drehschalter
  beantwortet beide selbst: sein Punkt ist grün für einen Regelmodus und rot
  für Handbetrieb, also steht neben ihm keine Lampe. Welcher Wert Handbetrieb
  ist, weiß das Panel: `MANUAL_MODE = 0`, so nummeriert
  `parameter_controlmodesTab` jeden Regler dieser Anwendung.
- **Die Tasten stehen auf einer Reihe, weil die Spalte dafür breit genug
  gemacht wird.** Der Rand je Taste ist beweglich (`PADDING` 12 bis
  `MIN_PADDING` 5), und `one_row_width()` — die Breite bei engstem Rand —
  steht als `setMinimumWidth` auf dem Wähler selbst. Damit kommt sie über
  `minimumSizeHint` mit den echten Rändern zurück, statt über einen
  geschätzten Zuschlag. Fünf Modi brauchen 215 px Text; in einer Viertelbreite
  bleiben 5,6 px Rand, und genau dafür ist die Untergrenze da. Darunter wird
  weiter umgebrochen statt abgeschnitten — die Höhe setzt `resizeEvent`
  selbst, weil `heightForWidth` in einem `QHBoxLayout` nicht beachtet wird.
- **Die pO2-Modi heißen ohne Präfix.** „pO2-agitation" in einem Panel namens
  pO2-Control wiederholt nur den Titel und kostete 170 px auf einer Zeile, die
  alle fünf gleichzeitig zeigen muss. Die gespeicherten Modusnummern sind
  unverändert.
- **Die Anordnung ist eine Textdatei, kein Python.** Sie ging an einem
  Nachmittag durch fünf Runden, und jede Runde war eine Codeänderung — das
  gehört nicht in den Code: es ist Geschmack, es beeinflusst nichts, was die
  Anwendung rechnet, und wer den Geschmack hat, soll dafür kein Python
  anfassen müssen. Mitgeliefert ist
  `resources/layouts/control_options.yaml`, eine `control_options.yaml` neben
  der Datenbank ersetzt sie; **Settings → Panel layout…** legt sie an und
  öffnet sie. Dieselbe Abmachung wie beim Stylesheet.
- **Die Datei *ist* die Anordnung**, und sie sagt auch, wie die Modi
  gezeichnet werden. Ein Raster aus Namen, eine Zeile je Tabzeile; ein
  wiederholter Name deckt die Nachbarzellen ab. Namen werden
  nachsichtig verglichen (`normalise`): `pH`, `pH-Control` und `PH control`
  sind dasselbe Panel. Geprüft wird, dass jedes Panel vorkommt, dass seine
  Zellen ein Rechteck bilden und dass alle Zeilen gleich lang sind.
- **Eine kaputte Datei wirft nie das Tab weg.** `load_layout` fängt alles und
  liefert die Ersatzanordnung (`fallback`: jedes Panel eine Spalte, ohne jede
  Datei) plus den Grund, den das Fenster in den Log schreibt. Ein halbes Tab
  wegen eines Tippfehlers wäre kein Tausch, den jemand eingeht.
- **Gleiche Zellen brauchen eine gemeinsame Mindestgröße, nicht nur gleiche
  Streckung.** `setRowStretch`/`setColumnStretch` verteilen nur, was übrig
  bleibt; zwei Panels brauchen von sich aus unterschiedlich viel, und das
  größere behielte seinen Vorsprung bei jeder Fenstergröße. `_size_panel_grid`
  rechnet beides aus den Platzierungen aus — ein Panel über zwei Zellen
  braucht aus jeder die Hälfte.
- **Wie breit die Panels sein wollen, entscheidet nicht dieses Projekt.** Eine
  `QDoubleSpinBox` bemisst sich an der breitesten Zahl ihres Wertebereichs, und
  der ist ±1e12 — gezeichnet in der Schrift des jeweiligen Systems. Gemessen
  mit derselben Layoutdatei: **1174 px unter macOS, 1538 auf einem
  Windows-Runner**, bei 1440 als schmalstem Zielbildschirm. Eine Mindestbreite,
  die niemand einhalten kann, ist schlimmer als ein Rollbalken, den niemand
  braucht: **Control Options liegt deshalb in einer `QScrollArea`**, wie der
  Process Manager. Das Fenster verspricht nicht, breit genug für seinen Inhalt
  zu sein, sondern auf den Bildschirm zu passen.
  Die Öffnungsgröße wird dabei am Bildschirm begrenzt
  (`_open_at_a_sensible_size`) — 1420 × 680 war eine einmal hingeschriebene
  Zahl und lag unter dem, was der Tab braucht (936 × 672), das Fenster ging
  also von sich aus gerollt auf.
- **Ein einziges nicht umbrechendes `QLabel` macht ein ganzes Fenster
  unverkleinerbar.** Ein `QLabel` ohne `setWordWrap(True)` meldet seine volle
  Zeile als Mindestbreite, und die Überschrift des Info-Tabs ist die längste
  Zeile der Anwendung. Sie wanderte über die About-Box, den Info-Tab und das
  Tab-Widget in das Minimum des Fensters: **1716 px auf dem Windows-Runner**
  gegen einen 1440-px-Bildschirm — und hier 1086 statt 848. Der Scrollbereich
  von Control Options hilft dagegen nichts, weil der Engpass in einem anderen
  Tab saß. Gefunden hat es die CI, gesucht werden musste er von Hand: die
  Meldung sagte nur „1716 <= 1440". **Der Test nennt jetzt den Tab**, bevor er
  das Fenster misst.
- **Pixelgenaue Layoutzusagen halten nur auf einem System.** Die Feldbreiten
  liegen hier innerhalb von 2 px beieinander, unter Windows bei 140/144/148 —
  ein Raster verteilt seine Restpixel, und wie viele übrig bleiben, hängt an
  der Schrift. Der Test misst deshalb ein Verhältnis (kein Feld unter 90 % des
  breitesten) statt einer Pixeldifferenz. Der Fehler, den er bewacht, war 72
  gegen 133.
- **Die Panels füllen ihre Zelle**, ohne Ausrichtung. Der Zwischenraum vor dem
  Knopf sammelt die Luft ein, also steht der Knopf am Fuß jedes Panels und
  alle vier stehen auf einer Linie.
- **Die Modusbeschriftung steht über den Tasten, nicht daneben**, mit der
  Lampe rechts in derselben Zeile. Neben ihr hätten die Tasten rund 60 px
  weniger, und pO2 fiel von zwei Tastenreihen auf vier.
- **Felder und Schalter teilen sich ein Raster aus zwei gleich breiten
  Plätzen.** Ein Sollwert mit Messwert daneben nimmt beide, alles andere
  einen, und eine Zeile wird gefüllt, bevor die nächste beginnt. Ein Schalter
  ist ein Platz breit, nicht ein Panel.
- **`content_width()` fragt das Minimum, nicht den Wunsch.** Eine
  `QDoubleSpinBox` wünscht sich die breiteste Zahl ihres Wertebereichs und die
  Modustasten wünschen sich eine Reihe. Beides muss nicht gewährt werden: die
  Felder haben eine lesbare Untergrenze, und die Tasten brechen um.
- **Eine `ValueRow` hat immer zwei Spalten** — Sollwert links, Messwert
  rechts. Ohne Messwert **spannt der Sollwert über beide**: sonst bekommt ein
  alleinstehendes Feld die halbe Breite eines Feldes mit Messwert daneben,
  gemessen 72 gegen 133 px in derselben Spalte.
- **Das Feed-Panel arbeitet auf einem Reservoir.** `R_feed` sagt auf welchem,
  und eine Phase kann es unter dem Panel wechseln. Deshalb tragen seine
  `FieldSpec`s ein `{n}` im Parameternamen und im Label (`cS{n}Lw`, `FR{n}w`,
  `FR{n}max`), und `ControlPanel.rows` ist nach der **Vorlage** verschlüsselt,
  nicht nach dem aufgelösten Namen — sonst wandern die Schlüssel beim Wechsel.
  Bei einem Reservoir gibt es keinen Wähler; eine Auswahl aus einem ist keine.
- **`cS{n}Lw` ist der Sinn des Closed-Loop-Modus** und fehlte im Panel. Der
  Regler lief gegen einen Sollwert, der nur über die Datenbank erreichbar war.
  `FR{n}max` steht daneben, nur lesbar — es gehört dem Reservoir, nicht dem
  Augenblick, genau wie im Original.

**Abweichung vom Original, bewusst:** Der Variable Pool zeigt `FT1` als
Säurepumpe und `FT2` als Laugenpumpe (so steht es in
`variableTab.description`). Die MATLAB-Version vertauscht die beiden in
diesem Panel — das Feld mit der Beschriftung `F_T1` liest `v.FT2`.

### Offen aus Phase 2

- **E. coli ist verifiziert.** Gegen `MyProject_11.txt`, einen Export der
  Anwendung vom 27.04.2026 — fünf Tage jünger als `Escherichia_coli.m`, also
  derselbe Code. Über die Batch-Phase (Schritte 0–402) stimmen `cXL`, `cS1L`,
  `pHL` und `thetaL` auf ≤ 1,5e-06 überein, `VL` auf 5,5e-14, die Messgrößen
  auf 1e-11. In den ersten zwölf Schritten sind es 1e-09. Eine MATLAB-Lizenz
  war dafür nicht nötig.
- **Pichia wird nicht verifiziert — bewusst.** Die Strategie der Software
  wurde geändert und dabei nur das E.-coli-Modell nachgezogen; Pichia steht
  noch auf dem älteren Ansatz. Eine Vorlage aus der aktuellen Quelle existiert
  daher nicht und ist auch nicht zu erwarten. Der einzige Lauf
  (`Thesis_SimulationAppDB.db`, Projekt 520, 02.03.2025) ist 14 Monate älter
  als `Pichia_pastoris.m` und reproduziert dessen `kLa`-Formel nicht. Der Test
  ist `skip`, nicht `xfail` — nicht fehlgeschlagen, sondern nicht anwendbar.
  Die Pichia-Übersetzung folgt der vorhandenen Quelle zeilengenau und ist über
  Struktur- und Plausibilitätstests abgesichert; das ist keine Verifikation
  und wird auch nicht als solche ausgegeben.
- **Der Vergleich reicht bis Schritt 903.** Die Fed-Batch-Phase des
  gelöschten Projekts ließ sich aus dem Lauf rekonstruieren: `FRj` aus dem
  Zustand bei Schritt 402 trifft den Wert bei 403 auf acht Nachkommastellen,
  und der Feed wächst mit exakt `qXpX1w`. Damit deckt die Verifikation seit
  Phase 3 auch den Exponentialfeed und einen Phasenübergang ab.
- **Pichia-Defaults waren verfälscht — behoben.** `default_modelTab` hatte für
  Pichia je zwei Zeilen für `yXpOgr`, `yCpO` und `qOpXm` (parameterID
  206/207/208). Die jeweils zweite trug Wert *und* Beschreibung der
  Methanol-Toxizitätsparameter `kS2tox`/`kappatox`/`qXpXtox` (309/310/311),
  die daneben korrekt existieren. Die falschen Werte waren in
  `project_parameterTab` gelandet: die Projekte 519 und 520 rechneten mit
  `yXpOgr` = 40 statt 1,773, `yCpO` = 15 statt 1,375 und `qOpXm` = 0,5 statt
  0,0117 — etwa die dreifache Sauerstoffaufnahmerate. `model_parameterTab`
  war durchgehend korrekt; nur `create_project` las von dort, `loadPhases` aus
  `default_modelTab`.

  Bereinigt mit `db/repair.py` (Werkzeug: `tools/repair_database.py`), auf
  Template und CSV-Satz angewendet. Die Erkennung rät nicht: eine Streuzeile
  trägt die Beschreibung eines anderen Parameters neben dessen eigenem Wert,
  und der Projektwert wird aus `model_parameterTab` wiederhergestellt.

  **Die neun halb angelegten Projekte bleiben stehen.** Sie sind nicht zu
  öffnen, aber sie sind auch der einzige verbliebene Beleg dafür, was der
  MATLAB-Anlegepfad getan hat — und die Grundlage der Forensik weiter unten.
  `repair()` löscht sie nur mit `remove_broken_projects=True`.
- **`variable_handlingTab` passt zu keinem der beiden Modelle.** Sieben
  E.-coli- und sechs Pichia-Zeitreihen werden gerechnet, aber keinem
  Organismus zugeordnet und daher nie gespeichert — darunter `xO2` und `xCO2`,
  die ODE-Zustände sind. Ein fortgesetzter Lauf startet sie still neu;
  `load_project_state` meldet sie jetzt in `a.restarted_variables`.
  Umgekehrt sind E. coli 19 Pichia-Variablen zugeordnet, für die es keine
  Bilanz gibt. `xfail(strict=True)` in `test_organisms.py`. (**Behoben in
  3.1.0, F-13** — der Test ist jetzt ein gewöhnlicher, in beide Richtungen.)

  **Gemeldet wurde es lange nur an ein Feld, das niemand las.**
  `load_project_state` rechnet `a.restarted_variables` aus, und der einzige
  Leser war ein Test. `ControlWindow._report_resumed_state()` schreibt es
  jetzt beim Öffnen in den Log — ein Lauf, der still einen ODE-Zustand
  zurücksetzt, ist ein Lauf, dessen Zahlen hinterher niemand mehr erklären
  kann, und die einzige Stelle, die es weiß, muss es sagen.
- **pO2 über 100 % ist kein Fehler.** Die Sonde wird gegen `pGcal` und
  `xOGcal` kalibriert (`cOL100 = pGcal·xOGcal/HO2`) und liest im Gleichgewicht
  `pG·xOGin/(pGcal·xOGcal)·100`. Projekt 519 begast mit 15 l/min Luft **plus
  1 l/min reinem Sauerstoff** (`f_O2` = 1, `FnO2w` = 1) — `xOGin` = 0,2588
  statt 0,2094, Gleichgewicht 124,7 %, gemessen 123,4 %. Die Bilanz rechnet
  richtig, das Projekt begast angereichert. Die früher notierten 1000 %
  stammten aus den verfälschten Pichia-Defaults und sind mit deren Bereinigung
  weg. In allen vier pO2-Modi bleibt pO2 jetzt unter der Grenze, die sein
  eigenes Gasgemisch zulässt.

### Die Verknüpfung auf den Quellbaum

`tools/make_launcher.py` baut ein `.app`-Bündel in `/Applications` (bis
18.11.2026 `~/Applications`, siehe unten), das den
Interpreter *dieser Arbeitskopie* startet — nicht der Verteilungsbau, sondern
das, was man zum Entwickeln und zum Unterrichten aus einem Checkout heraus
will. Drei Dinge daran sind teuer erkauft:

- **Die ausführbare Datei eines Bündels muss ein Mach-O sein.** Ein
  Shell-Skript startet von Hand tadellos und im Finder gar nicht:
  LaunchServices liest die Architekturen aus dem Hauptprogramm, ein Skript hat
  keine, und eine Anwendung ohne jede Architekturangabe gilt als Intel-App.
  Unter macOS 26, wo Rosetta ausläuft, öffnet der Doppelklick daraufhin Apples
  „Rosetta installieren"-Seite; der Interpreter wird nie erreicht, es gibt
  keine Logzeile und nichts, woran man es sieht. Nachweisen lässt es sich in
  einer Zeile — `mdls -name kMDItemExecutableArchitectures "…/Some.app"` gibt
  bei einer laufenden App `x86_64, arm64` und beim Skriptbündel **nichts**;
  `codesign -dvv` nennt das Format dann „app bundle with generic" statt „app
  bundle with Mach-O universal". Der Starter ist deshalb ein kurzes C-Programm
  für beide Architekturen. Das Skript bleibt als Notnagel für eine Maschine
  ohne Compiler.
- **Die Architektur wird vererbt.** Der Interpreter eines venv ist universal,
  und ein über LaunchServices gestartetes Bündel erbt die Architekturvorliebe
  dessen, der es angefordert hat. numpys Erweiterungsmodule gibt es nur für
  eine; passt sie nicht, scheitert der Import und das Fenster kommt nie.
  `LSRequiresNativeExecution` im Plist und `sysctl.proc_translated` im Starter
  sind Gürtel und Hosenträger. **Nicht** `uname -m`: unter Rosetta antwortet
  das x86_64 und wählt damit genau die falsche Hälfte.
- **Das Bündel wird beschrieben, nicht ersetzt.** Ein neu angelegtes Bündel
  bekommt eine neue Inode, und alles, was auf die alte zeigt — ein
  Dock-Eintrag zuerst —, zeigt danach ins Leere. Dazu eine Ad-hoc-Signatur
  (ohne jede Signatur weist Gatekeeper das Bündel ab) und `lsregister -f`,
  damit Finder und Spotlight es sofort kennen.

**Zwei Bündel gleichen Namens (18.11.2026).** Der Anwender startete über eine
Finder-Verknüpfung auf `/Applications/Biofermentation Simulation.app` — ein
Skriptbündel vom 12.09. (Version 0.1.0), also genau der oben beschriebene
Fall: macOS 26.5 warnte, Python nutze Rosetta, und zuletzt startete es gar
nicht mehr. Das Werkzeug hatte seither nur `~/Applications` neu gebaut; das
Bündel, auf das die Verknüpfung zeigte, erreichte es nie. Gemessen: Prozess
vom neuen Bündel nativ (`ps`-Flag `P_TRANSLATED` 0x20000 nicht gesetzt), vom
alten gar keiner. Behoben mit `--into /Applications` — an Ort und Stelle
geschrieben, Inode unverändert, die Verknüpfung blieb gültig. Das Bündel in
`~/Applications` liegt im Papierkorb, und **die Vorgabe des Werkzeugs ist
jetzt `/Applications`**, damit ein erneuter Lauf das Bündel trifft, das
benutzt wird.

### Was ein Release ausliefert

Drei Dinge waren am Ausliefern falsch, und alle drei wären erst am fertigen
Release aufgefallen.

- **Ein `.app` ist ein Verzeichnis, ein Artefakt nicht.** `upload-artifact`
  erhält weder Dateirechte noch Symlinks; das Bündel als Baum hochzuladen
  hätte dem Anwender ein paar hundert lose Dateien ohne Ausführungsrecht
  gegeben, und `files: artefacts/**` hätte jede einzelne davon als eigenes
  Asset angehängt. Gepackt wird jetzt auf dem Build-Rechner mit
  `ditto -c -k --keepParent` — macOS' eigenem Archivierer, dem einzigen, der
  ein Bündel ein Bündel bleiben lässt.
- **Prüfsummen, weil die Doku sie versprochen hat.** `installation.md` sagt
  seit jeher, man solle die Prüfsumme gegen den Release-Eintrag halten, und
  der Release hatte keine. Jetzt `SHA256SUMS.txt` als Asset und derselbe
  Block im Release-Text, dazu in der Doku die zwei Befehle (`Get-FileHash`,
  `shasum -a 256`). Die Liste wird außerhalb des Ordners geschrieben und
  hineingeschoben, sonst steht sie je nach Shell in sich selbst.
- **Provenance darf scheitern.** `actions/attest-build-provenance` beweist,
  dass genau diese Datei aus genau diesem Commit in diesem Workflow kam —
  stärker als jede Signatur, die dieses Projekt sich leisten kann. Sie
  braucht ein **öffentliches** Repository (oder Enterprise Cloud). **Das
  Repository ist öffentlich** (festgestellt am 30.11.2026, als der Release
  3.1.0 als erster beide Nachweise bekam, „Source Repository Visibility:
  public"). Der Schritt bleibt auf `continue-on-error`: wird das Repository
  wieder privat, scheitert er, und der Release soll dann mit den Prüfsummen
  allein erscheinen statt gar nicht.

**Öffentlich heißt auch: jeder kann den Release herunterladen**, ohne
Einladung — der Weg, die Anwendung an einen Kurs zu geben. Wäre es wieder
privat, kämen nur Eingeladene an die Dateien.

**Bauen vor dem Taggen.** `workflow_dispatch` ist genau dafür da: dieselbe
Matrix ohne Release. Ein Tag, dessen Build scheitert, ist ein Release, den man
zurückziehen muss — und weil PyInstaller nicht cross-kompiliert, ist das auch
der einzige Weg herauszufinden, ob die Windows-Datei überhaupt läuft.

**Actions auf Node 24 (01.12.2026).** GitHub erzwang Node 24 schon und
warnte bei jedem Lauf. Gehoben auf `checkout@v7`, `setup-python@v7`,
`upload-artifact@v7`, `download-artifact@v8`, `attest-build-provenance@v4`,
`action-gh-release@v3`; jede benutzte Eingabe gegen die `action.yml` der neuen
Version geprüft. Ein Push auf `main` prüft nur den Testjob. Bau und Release
laufen erst mit `workflow_dispatch` bzw. dem nächsten Tag — **vor dem nächsten
Tag einmal von Hand bauen lassen**. `download-artifact@v8` bricht bei einer
Prüfsummenabweichung jetzt ab, statt zu warnen.

### Offen aus Phase 7

- **Der Windows-Build ist ungetestet.** Cross-Compiling gibt es bei
  PyInstaller nicht; `build/windows.spec` ist geschrieben und geprüft, aber
  nur die CI kann ihn tatsächlich bauen. Das macOS-Bündel ist lokal gebaut
  und gestartet.
- **Nicht signiert**, bewusst — siehe `docs/installation.md`.

### Offen aus Phase 6

- **Zwei Templateeinstellungen wirken noch nicht.** `axisyoffset` (der Abstand
  der gestapelten Y-Achsen ergibt sich aus der Breite ihrer Beschriftungen)
  und `axisylabeloffsetabove`/`-below`. Alles andere im Settings-Dialog
  erreicht die Zeichnung.

### Offen aus Phase 5

- **`PhaseFeedEditor` fehlt noch.** `PhaseEditor` und `PhaseParameterEditor`
  sind übersetzt; der Feed-Editor des Originals nicht.

### Reglereinstellung

Die Verstärkungen der drei pO2-Regler sind experimentell neu bestimmt worden;
`tools/tune_po2.py` ist der Messstand dazu und hält die Zahlen reproduzierbar.
Gemessen an Projekt 716, bewertet über die Wachstumsphase (nach dem
Substratende steigt pO2 zwangsläufig zurück auf ~100 %, das ist keine
Reglerfrage): RMS-Abweichung Rührer 8,3 → 2,0 %, Gasmischung 16,8 → 0,9 %,
Begasung 0,9 → 0,8 %; die Stellwegsummen fallen um zwei Größenordnungen.

Zwei Dinge, die dabei zu wissen sind:

- **Die Regelabweichung wird je Regler anders normiert** — Rührer und
  Begasung durch 99, Gasmischung durch `1 - xOAIR` ≈ 0,79. Zwei
  Größenordnungen Unterschied; `KP_gasmix` stand trotzdem auf 0,4 wie ein
  Faktor für die andere Skala.
- **Der Integrator hat Anti-Windup, aber abgeschaltet.** Er integriert
  weiter, während der Ausgang am Anschlag klemmt — das ist die
  MATLAB-Struktur und die Vorgabe; die Verstärkungen sind so gewählt, dass der
  Aufzug beim Sprung von 100 % auf den Sollwert klein genug bleibt, dass der
  Regler sich wieder erholt. Einschalten lässt es sich je Regelkreis, siehe
  unten.

### Ein Schalter je Regelkreis, im Dialog der Verstärkungen

`shared.integrate()` kann den Integrator anhalten, `anti_windup(p, a, flag)`
beantwortet, ob er darf. Bedienbar war das nicht: die vier Flags standen nur
als Zahlenfeld im großen Parameterdialog, und in der Datenbank eines Anwenders
standen sie gar nicht.

- **`PanelSpec.anti_windup` nennt den Flag je Panel**, und
  `ControllerParametersDialog` baut daraus eine Gruppe „Anti-windup" unter den
  Verstärkungen. Dorthin gehört er: er ändert, wie der Integrator sich
  verhält, nicht was der Bediener vom Prozess verlangt.
- **`SwitchBox` ist dieselbe Abmachung wie `ModeBox`** — `value`, `setValue`,
  `decimals`, `valueChanged` —, also sammelt `_EditorBase` ihn ein, ohne zu
  wissen, was er hält. Ein Flag als Zahlenfeld liest sich wie eine Messung;
  0 und 1 sind keine Menge, sondern eine Stellung.
- **Welches Bedienelement ein Parameter bekommt, sagt die Datenbank.**
  `parameterTab.type`: 22 `switch`, 5 `dropdown`, 287 `editfield`, 9
  `uneditable` — und die Editoren haben jahrelang alles als Zahlenfeld
  gezeichnet. `_field(value, name, modes, kind)` liest die Spalte jetzt, und
  beide Dialoge (Parameterdialog und Phasendialog „Update Parameter Set")
  reichen sie durch. **Geraten wird nichts**: ein Flag, das gerade auf 0 steht,
  ist von einem Sollwert, der auf 0 steht, nicht zu unterscheiden — die
  Spalte weiß es, der Wert nicht.
- **Die Änderungsliste des Phasendialogs liest einen Schalter als Stellung**,
  nicht als Zahl: „f_acid: Off → On". Ein Protokoll, in dem „0 → 1" steht,
  zwingt den Leser, die Bedeutung selbst nachzuschlagen.
- **Mehr als vier Gruppen stehen zu zweit nebeneinander** (`COLUMN_LIMIT`).
  Das betrifft nur pO2: seine fünf Gruppen sind die vier Stellgrößen plus der
  Sensor, und untereinander ergaben sie einen Dialog von 837 px Höhe — mit
  Raster 557 bei gleicher Breite. Eine ungerade letzte Gruppe nimmt die ganze
  Zeile, ebenso das Anti-Windup-Feld darunter: eine halbe Zeile mit nichts
  daneben liest sich als Lücke. pH und Temperatur haben drei Gruppen und
  bleiben einspaltig — die Regel greift nur, wo sie gebraucht wird.
- **Der Einstellungsdialog ist 680 px breit, und seine Höhe kommt vom
  großzügigen Hinweis.** Er besteht überwiegend aus Erklärungen; bei 440 px
  brach jede Notiz auf vier bis fünf Zeilen um. Ein umbrechendes `QLabel`
  meldet seine Höhe, ohne seine künftige Breite zu kennen: `sizeHint()` sagt
  795 px, wo das Layout mit 615 auskäme. Über `heightForWidth` zu gehen klingt
  richtig und schneidet die letzte Notiz um zwei Zeilen ab — die Gruppenkästen
  melden sie zu knapp. Deshalb der großzügige Wert plus ein `addStretch()`,
  das den Überschuss nach unten schiebt: ein Dialog mit Luft ist besser als
  einer, der das Ende eines Satzes verbirgt.
- **Drei Kreise haben einen Schalter, zwei nicht, und die zwei aus
  verschiedenen Gründen.** pH hat keinen Integrator (P-Regler mit Totband).
  Der Temperatur-Master hat einen, **erreicht seine Anschläge aber nie**:
  gemessen über zwei Stunden Batch gegen einen 12 K entfernten Sollwert liegt
  sein Ausgang zwischen −2,3 und +3,2, die Anschläge der Split Range bei
  −100/`KP_temp2c` = −10 und +100/`KP_temp2h` = +10000. Auch mit
  tausendfachem `KI_temp1` ändert sich daran nichts — die innere Schleife
  nimmt die Auslenkung auf. `f_awtemp` hat deshalb keinen Leser und das Panel
  keinen Schalter; ein Bedienelement, das nachweislich nichts tut, ist
  schlechter als keines. `test_the_temperature_master_stays_away_from_its_stops`
  hält die Messung fest: wer die Kaskade neu abstimmt, bis der Master doch
  anschlägt, bekommt einen roten Test statt einer stillen Lücke.
- **Der Test liest die Flags aus der Modellquelle**, statt sie ein zweites Mal
  aufzuzählen: `anti_windup(p, a, "…")` per Regex gegen `PanelSpec`. Ein
  umbenannter Flag ergäbe sonst einen Schalter, der einen Parameter schreibt,
  den niemand liest — und das fällt nie auf, der Lauf rechnet einfach weiter
  wie vorher.
- **Gemessen, was der Schalter bewirkt** (Projekt 716, zwei Stunden, Δt = 2 s):
  mit `f_awpO2` = 1 steigt pO2 von 29,8 auf 32,1 %, `cXL` von 5,805 auf 5,898
  und der I-Anteil des Rührerreglers von 0,118 auf 0,145. Das ist keine
  Verbesserung, die versprochen wird — es ist ein anderer Lauf.
- **`_ensure_switch_parameters` beim Start**, wie `ensure_columns` und
  `ensure_indexes`. Die Datenbank eines Anwenders ist eine Kopie der Vorlage
  von seinem ersten Start; die vier Flags fehlten darin, und ohne sie hat der
  Schalter nichts zu schreiben. Eingetragen wird überall 0 — genau das, was
  ein fehlender Parameter schon bedeutete —, gemessen 28 Zeilen in 0,00 s auf
  der produktiven Datei, und beim zweiten Start keine.
- **Ein Projekt ohne den Parameter sagt es.** Die Gruppe erscheint trotzdem,
  mit einem Satz statt eines Schalters: ein fehlendes Bedienelement ist von
  einem nicht gefundenen nicht zu unterscheiden.
- **Ein Parameter ohne Beschreibung ist ein Name.** Die vier Flags kamen ohne
  eine in die Datenbank — `add_flags` schrieb nur Name, TeX und Wert —, und
  damit stand im Tooltip nur „f_awpO2". Die Beschreibung steht jetzt an den
  Parametern und wird beim Start nachgetragen, wo sie fehlt (40 Zeilen im
  Template, in drei Tabellen: jedes Projekt trägt seine eigene Kopie).

**Pichia bleibt außen vor — und jetzt ist auch klar, warum.**
`tools/tune_pichia.py` ist der Messstand dazu, aufgebaut wie `tune_po2.py`,
und er kommt zu einem anderen Ergebnis: **es gibt dort nichts zu tunen, weil
kein Regelkreis einen Arbeitspunkt hat.** Drei Befunde, alle gemessen, alle
als Test festgehalten.

1. **Das Anti-Windup des Rührerreglers steht in der falschen Einheit.**
   `clamp(cI_agi, 0, NStmax)` begrenzt einen normierten Term mit einer Grenze
   in min⁻¹: die Obergrenze 1500 kann nie greifen, die Untergrenze 0 immer —
   der I-Anteil kann nicht mehr negativ werden. (**Korrigiert 30.11.2026,
   F-06:** dass der Rührer deshalb nicht mehr herunterkommt, stimmt nicht —
   mit I = 0 steht er am Minimum, sobald pO2 über dem Sollwert liegt. Ans
   Maximum stößt ihn der D-Anteil auf der Messung, KD/Δt ≈ 27, gegen den mit
   I = 0 nur P steht. Die Obergrenze ist seit 3.1.0 in der richtigen Einheit,
   [0, 1].) Gemessen an Projekt 519, `Mode_pO2` = 1:
   pO2 endet bei **108,7 %** mit abgeschaltetem Schalter und bei **78,3 %**
   mit eingeschaltetem (RMS gegen 20 %: 96 → 72). Der Schalter **ersetzt** die
   Klammer, er tritt nicht neben sie: aus ist bitgleich die Quelle, an ist
   konditionale Integration an den echten Grenzen [0,3, 1,0]. Nachgemessen über
   alle vier pO2-Modi: mit allen Schaltern aus ist der Lauf bitgleich zu vorher.
   (**Seit 3.2.0, F-37:** beide Läufe enden bei 78,2 %. Der D-Anteil stieß den
   Rührer nur an, weil pO2 numerisch schwang; jetzt steht er am Minimum, die
   Kultur ist versorgungsbegrenzt. Der Test prüft den Schalter jetzt an der
   Obergrenze, Sollwert 115 %.)
2. **Die Verstärkungen des Methanol-Feeds haben das falsche Vorzeichen.**
   `KP_feedR2`/`KI_feedR2`/`KD_feedR2` = −2/−15/−0,009 sind **exakt** die Werte
   von `KP_feedpO2`/`KI_feedpO2`/`KD_feedpO2` — dort ist ein negatives
   Vorzeichen richtig (viel pO2 heißt: es darf mehr gefüttert werden), auf
   einem Substratkreis mit `cS2Lw − cS2L` kehrt es den Regler um: zu wenig
   Methanol ergibt einen positiven Fehler, eine negative Stellgröße und eine
   Pumpe, die zubleibt. Gemessen: Pumpe 100 % der Zeit am Anschlag, `cS2L`
   bleibt bei 0,001 g/l gegen einen Sollwert von 1,5.
3. **Und selbst mit richtigem Vorzeichen regelt der Kreis nichts**, weil er
   auf ein eingefrorenes Signal regelt. `meas_transfer_function` rechnet
   `T = dt / 3600` auf ein dt, das bereits in Stunden vorliegt; ein Schritt
   schließt damit 2,6e-09 des Abstands. **Das ist MATLABs eigene Arithmetik**
   und verifiziert — der E.-coli-Referenzlauf stimmt bei `pHLm`, `thetaLm`,
   `pO2m` und `cS1Lm` auf 1e-12 überein. E. coli fällt es nicht auf, weil sein
   Feed-Regler die *echte* Konzentration liest; Pichias liest die gemessene.
   Mit einmal statt zweimal umgerechneter Schrittweite folgt `cS2Lm` dem
   wahren Wert (1,086 gegen 1,092) und der Kreis schließt sich.

**Punkt 3 ist entschieden — `sensor_lag`, zuerst nur für Pichia** (E. coli
folgt in 3.1.0, F-02), siehe die fünfte
Abweichung oben. Damit ist Punkt 2 prüfbar geworden, und die Verstärkungen
sind gemessen und eingetragen:

| | `KP_feedR2` | `KI_feedR2` | `KD_feedR2` |
|---|---|---|---|
| vorher (= pO2-Feed-Regler) | −2 | −15 | −0,009 |
| **jetzt** | **1** | **5** | **0,005** |

Über acht Stunden Late-Stage-Modell: `cS2L` endet bei 1,38 g/l gegen einen
Sollwert von 1,5, Tail-RMS 0,237, die Pumpe **nie** am Anschlag, Stellweg
0,076 l/h summiert, Biomasse 21,0 g/l. Geprüft gegen Sollwerte von 1,0 bis
3,0 g/l, Schrittweiten 2/5/10 s und die halbe Reservoirkonzentration — Tail-RMS
bleibt bei 0,20 bis 0,55, ohne Anschlag. Die Alternativen: 3/30/0,01 ist beim
RMS besser (0,144), sitzt aber zu 28 % am Anschlag und fährt den dreifachen
Stellweg; 15/500/0,02 (E. coli, Reservoir 1) treibt die Konzentration auf
82 g/l und die Kultur über die Methanoltoxizität auf 10,7 g/l zurück.

Eingetragen über `repair.correct_pichia_feed_gains()` in `default_modelTab`
und `model_parameterTab`, angewendet auf Template und CSV-Satz. **Bestehende
Projekte behalten ihre Werte** — dieselbe Regel wie bei jeder anderen
Default-Änderung, und der Grund, warum ein gespeicherter Lauf reproduzierbar
bleibt. Ersetzt wird nur, was noch auf der Ausgangszahl steht; wer selbst
abgestimmt hat, bleibt unbehelligt.

**Was der Feed für den Rest bewirkt** (acht Stunden, Late-Stage-Modell): die
Kultur wächst von 20 auf 21,0 g/l statt auf 17,4 zurückzufallen, und die
Sauerstoffaufnahme verdreifacht sich fast (OUR 0,585 gegen 0,204). Mit
eingeschaltetem Anti-Windup fällt der pO2-RMS von 61,6 auf **29,6**.

**Der pO2-Kreis bleibt versorgungsbegrenzt, auch mit laufendem Feed.** Der
Rührer sitzt in **100 %** der Schritte an einem Anschlag, und acht
Verstärkungssätze über drei Größenordnungen (KP 0,5 bis 20, KI 30 bis 2000)
liefern **denselben** RMS von 29,6 und dasselbe Endergebnis von 46,2 %.
Gemessen, nicht geschätzt: **an diesem Kreis ist nichts zu tunen**, weil er
keinen Arbeitspunkt hat. Bei 8 l/min Luft plus 1 l/min Sauerstoff in acht
Litern liegt das Gleichgewicht selbst bei der Mindestdrehzahl von 450 min⁻¹
weit über dem Sollwert von 20 %.

Was es ändern würde, ist die Prozessführung, nicht der Regler: 4 l/min Luft
ohne reinen Sauerstoff bringen pO2 auf 24,8 % (RMS 10,6), 1 l/min auf 23,7 %
(RMS 6,1). Ein Sollwert von 60 % ist mit der mitgelieferten Begasung
erreichbar und lässt den Rührer bei 853 min⁻¹ stehen — dort regelt der Kreis
wirklich. Deshalb bleiben `KP_agi`/`KI_agi`/`KD_agi` unverändert: eine
Verstärkung, die an jedem gemessenen Punkt dasselbe Ergebnis liefert, ist
nicht abgestimmt, sondern folgenlos.

### Reglerwerkzeug, Phase 0 (01.12.2026)

Plan `Projektplan_Regleroptimierung.md`, Ergebnis dort unter Phase 0;
Messstand `tools/tuning_phase0.py`. Was davon über das Werkzeug hinaus gilt:

- **`copy.deepcopy((state, automaton))` ist eine vollständige Kopie** —
  12 h nach der Kopie bitgleich, Phasenwechsel eingeschlossen, 3,5 ms.
- **Sprungversuche als Differenz zweier Kopien**, Arbeitspunkt bei 2 s
  angefahren, Δt erst an den Kopien umgestellt, übrige Kreise festgehalten.
  Sonst misst man Wachstum, Arbeitspunkte oder die Rührerwärme (∝ NSt³) mit.
- **F-37:** OTR und OUR gingen als Konstanten des Vorschritts in die ODE. Ab
  kLa·Δt ≈ 1 war die Sauerstoffbilanz im offenen Kreis instabil — bei kLa bis
  615 h⁻¹ also ab Δt ≈ 6 s. **Behoben in 3.2.0** (siehe „Behobene MATLAB-Fehler
  in 3.2.0"); danach Phase 0 neu gemessen, Ergebnis im Plan.
- **Projekt 716 trägt die alten pO2-Verstärkungen**, die abgestimmten stehen
  nur im Modell „Escherichia model". Wer an 716 misst, misst die alten.
- **Phase 1 (Vorausrechnung) steht**, `core/forecast.py`: `fork`,
  `run_blocks` (die Blockschleife des `SimulationRunner`, nicht `run_steps` —
  der prüft nach dem Phasenstart keinen Stopp), `forecast`, `metrics`. Mit
  denselben Verstärkungen bitgleich zum echten Lauf, Phasenwechsel und
  `speedfactor` eingeschlossen (Test).
- **Phase 2 (Katalog) steht**, `control/tuning.py`: acht Kreise wie
  `CONTROL_LOOPS`, je Kreis „wirkt gerade?" mit Grund (der Feed hängt an mehr
  als seinem Modus), Normierung als Quelltext und Wert, Verstärkungen mit
  festem Vorzeichen, log10-Schieber. Tests halten den Katalog gegen die
  Modellquelle, nicht gegen sich selbst.
- **Phase 3 (Sprungversuch, SIMC) steht**, `control/identification.py`.
  θ = L + Δt/2 + 3,6 s Fehlerfilter, τc = θ, PI. Kein Vorschlag mit Grund,
  wo es keinen geben darf (pH, R² < 0,9 in beiden Richtungen, Sollwert
  unerreichbar, Vorzeichen). **Das Füllgewicht rechnet seinen Fehler
  umgekehrt** (Messwert − Sollwert, in kg) — `error_sign` und
  `measurement_factor` im Katalog. Befund: `KI_temp1` = 0,1 1/h (80 h
  Nachstellzeit) ist der Grund, warum Pichia 30 °C nicht hält.
- **Phase 4 (Fenster) steht**, `gui/windows/tuning.py`, über Settings →
  Tune controllers… und „Tune…" je Kreis. Kopiert wird im GUI-Thread,
  gerechnet daneben; `Scheduler` hat einen Wartplatz (neue Anfrage ersetzt
  die wartende). In Tests `TuningWindow.THREADED = False`, dann ist jedes
  Ergebnis da, bevor der Aufruf zurückkehrt.
- **Phase 5 (Übernehmen) steht.** Das Werkzeug schreibt nie selbst: es
  sendet `apply_requested`/`store_requested`, das Steuerfenster schreibt —
  „Apply" über `_set_parameter` (nur Geändertes, geloggt), „Save as model
  default…" nach Rückfrage über `save_model_parameters` (nur neue Projekte).
  `Settings.controller_tuning` blendet Menü und „Tune…"-Knöpfe aus. τc = θ
  bleibt auch für Integratoren (Anwender).
- **Phase 6 (Einsatz, Doku) steht**, Messstand `tools/tuning_cases.py`.
  Der Vorschlag trägt weit, wo die Verstärkungen nicht passen (Pichia-
  Temperatur RMS 1,53 → 0,11 K, Begasung 5 s, Gasmischung 10 s), ist ein
  Startpunkt, wo sie für dieses Δt gesucht wurden, und zu stark für Pichias
  Methanol-Feed (Integrator, nichtlinear) — das Fenster unterscheidet
  „unerreichbar" (beide am Anschlag) von „zu stark" (nur die Schieber).
  Pichias pO2 ist nach F-37 auch bei 60 % versorgungsbegrenzt.
- **Temperaturvorgaben entschieden (01.12.2026):** nur Pichia, als F-38.
- **Pichias Rührerregler sprang zwischen den Anschlägen — das war F-37**,
  nicht `KD_agi`: der D-Anteil antwortete auf eine numerisch schwingende
  Messung. Seit 3.2.0 steht der Rührer am Minimum (versorgungsbegrenzt).

### Offen aus Phase 3

- **`Mode_pH` 0, `Mode_temp` 0 und `Mode_pO2` 2/3/4 sind ungeprüft.** Der
  Referenzlauf benutzt sie nicht.
- **Der Pulsfeed ist nur strukturell getestet**, nicht gegen einen Lauf.

### Offen aus Phase 1

- **Migration auf die produktive `SimulationAppDB.db` anwenden.** Bisher nur
  auf dem Template.
- ~~`processTab.start_operatorID` zeigt auf `process_conditiontypeTab`~~ —
  **behoben in 3.1.0 (F-14).** War nicht unsichtbar: Operator 4 („<") fehlt
  dort, und das Speichern scheiterte.
- **`xCGin` fehlt in `variableTab`.** Das Gegenstück `xOGin` ist vorhanden.

### Versionen ab 3.0.1: ein verifizierter Stand, dann Fehlerbehebung

Entschieden am 18.11.2026 (Anwender), statt eines Kompatibilitätsschalters:

- **3.0.1 ist der abgeschlossene, verifizierte Stand** (annotierter Tag
  `v3.0.1` auf dem Branch `release-3.0`: Commit `324a194` plus die
  Begrenzung `PySide6<6.12`, F-32 — nichts sonst). Das E.-coli-Modell rechnet dort MATLABs
  Arithmetik samt ihrer Fehler; das gemessene Protokoll steht in
  `docs/verification_escherichia_coli.md` („Record for version 3.0.1"),
  erzeugt mit `tools/verification_record.py`, und lässt sich vom Tag aus
  jederzeit wiederholen.
- **Ab 3.1.0 werden MATLAB-Fehler behoben** (`FEHLER.md`). Jede Behebung
  bekommt einen Eintrag in `docs/changes_from_matlab.md` — was MATLAB tat,
  was jetzt, warum, gemessene Wirkung, Version — und wandert in `FEHLER.md`
  nach „Behoben". Ändert sie Größen des Referenzvergleichs, wird der
  Referenztest für genau diese Größen angepasst, mit Verweis auf den Eintrag
  und das Protokoll von 3.0.1 — nicht gelockert, um grün zu bleiben.
- **`CHANGELOG.md`** sagt je Version, was kam. Dritte Stelle: Veröffentlichung
  desselben verifizierten Stands; zweite Stelle: ein Schritt, der ändert, was
  ein Lauf rechnet.
- **Hochladen ist Sache des Anwenders.** Der Push auf `main` braucht
  `BIOFERM_PUSH_MAIN=1` (Hook `tools/pre-push-guard.sh`), und diese Sitzung
  darf den Hook nicht übergehen. Reihenfolge: `main` pushen, CI auf allen drei
  Systemen abwarten (viele GUI-Tests sind neu und liefen nie unter Windows),
  erst dann den Tag pushen — der Tag löst Bau und Release aus.
- **Ein grüner Testlauf ist erst grün mit Exit-Code 0.** Die CI meldete 962
  bestandene Tests und scheiterte trotzdem: PySide6 6.12.0 brachte den
  Interpreter beim Aufräumen zum Absturz (F-32). Lokal lief 6.11.2, die CI
  nahm die neueste Version, weil `pyproject.toml` nur eine Untergrenze hatte.
  Seitdem `PySide6<6.12`, und wer eine neue Version zulässt, prüft den
  Exit-Code der ganzen Suite, nicht nur die Zusammenfassung.
- **Offscreen braucht unter Windows einen Schriftordner.** Die PySide6-Pakete
  für Windows bringen keinen mit; die Offscreen-Plattform sucht über
  `QT_QPA_FONTDIR`, findet nichts und zeichnet jedes Zeichen als Kästchen in
  Schrifthöhe. Gemessen auf dem Runner: ein Lesefeld 172 px breit (14 Zeichen
  × 12 px + 4) gegen 81 px mit echter Schrift — vier Fließbild-Layouttests
  rot, das Fließbild selbst unschuldig. `tests/conftest.py` und
  `gui/screenshots.py` setzen `QT_QPA_FONTDIR` unter Windows auf
  `%WINDIR%\Fonts`; `test_the_test_platform_draws_with_real_fonts` sagt es in
  einer Zeile, falls es je wieder fehlt. Auf dem Mac nimmt Offscreen die
  Systemschriften ohnehin, deshalb war es hier nicht nachzustellen.
- Der lokale `main` verfolgt jetzt `origin/main` (vorher das längst gemergte
  `origin/python-port`).

### Behobene MATLAB-Fehler in 3.1.0

Vorgehen je Fehler: vorher messen, beheben, nachher messen, zwei Arten von
Test in `tests/test_matlab_fixes.py` — der Fehler ist weg, **und** überall,
wo der alte Code nicht falsch war, ergibt der neue bitgleich dieselben Zahlen
(z. B. über eine Unterklasse mit der alten Bedingung). Gegenprobe: mit dem
alten Code wird der Test rot. Dann `tools/verification_record.py` vor und
nach der Behebung vergleichen, Eintrag in `docs/changes_from_matlab.md`,
Zeile in `FEHLER.md` nach „Behoben".

- **F-07** Antischaum: `inoc_occ` statt `ToI != 0`. Die beiden Umwege
  (`a.ToI = 1e-6` in `test_antifoam_reservoir.py` und in der PCS-Probe
  `test_pcs_specs._owned`) sind entfernt — sie gab es nur wegen des Fehlers.
- **F-05** RQ wird im eigenen Schritt korrigiert. Vorher geprüft, dass die
  Rechnung gleich bleibt: `_respiration_quotient` läuft vor `_growth`, dem
  einzigen Leser, und der liest `RQ[prev]` — also denselben Wert, ob MATLAB
  ihn eine Sekunde später oder wir ihn sofort korrigieren.
- **F-10** Pulsfeed schaltet den Handfeed aus (`f_feed` = 0 beim
  Pulsstart, mit Logzeile), entschieden vom Anwender nach der MATLAB-Logzeile.
  Die Gegenprobe ersetzt den Automaten durch eine Unterklasse, die `f_feed`
  nach dem Pulsstart zurücksetzt.
- **F-08** Hauptschalter `f_aeration` schließt das Gas in jedem pO2-Modus
  (`_aeration` beider Modelle prüft ihn zuerst). Die Sperre des
  Begasungsventils im PCS-Tab (Entscheidung 7) und `Lock.complete` sind
  weg. **Folge fürs Fließbild:** die stehende Gassäule vor dem geschlossenen
  Ventil hing am Fehler — die Luftleitung galt als fließend, weil `FnAIR`
  fortgeschrieben wurde. Jetzt `PcsCanvas.charged_pipes()`: Leitung in einen
  Knoten mit offenem eigenem Ventil und ohne Fluss = stehendes Gas, ohne
  Pfeil, Wert und laufende Striche. Gemessen: pO2 während der Pause
  bitgleich (die Bilanz sah schon `xOGin` = 0); OTR wird nicht negativ, es
  wurde also nichts „gestrippt" — die erste Fassung des Kommentars
  behauptete das und ist korrigiert.
- **F-02** E. coli misst mit `sensor_lag` wie Pichia. **Erste Behebung, die
  das Verifikationsprotokoll ändert** — genau die vier Messgrößen, sonst
  bitgleich; der Referenztest verglich sie nie und blieb unverändert. Das
  Protokoll hat dafür den Abschnitt „Since version 3.1.0" in
  `docs/verification_escherichia_coli.md`. Die Gegenprobe tauscht
  `sensor_lag` im Modulnamensraum des Modells per `monkeypatch` gegen die
  Originalformel (die Verzögerung ist keine Methode, eine Unterklasse geht
  nicht). **Dabei gefunden: F-33** — `sensor_lag` lief für Δt > 2τ
  auseinander (Pichia, Δt = 60 s: `pHLm` 1,6e+36, Δt ist im Bedienfeld bis
  3600 s einstellbar). Schrittfaktor jetzt auf 1 begrenzt; bei 2 s bitgleich.
  Nebenbei: `tools/tune_pichia.py lag` war seit der Einführung von
  `sensor_lag` kaputt (suchte `meas_transfer_function` im Pichia-Modul) und
  vergleicht jetzt Original gegen `sensor_lag`. Offen und nicht angefasst:
  bei Δt = 30/60 s läuft auch das Modell selbst weg (E. coli pO2 154/209 %,
  Pichia 360/2764 % nach 2 h) — kein Messwert-, sondern ein Schrittweitenthema.
- **F-03** Index-Verzug an vier Stellen behoben (Feed-P E. coli, Begasungs-P
  Pichia, `QCO2max` und `OTRmax` beider Modelle). **Referenztest:
  Entscheidung des Anwenders (30.11.2026)** — nicht lockern. Jede Behebung,
  die den MATLAB-Referenzlauf ändert, steht in einer eigenen kleinen Methode
  (`_measurements`, `_transfer_capacities`); `tests/matlab_arithmetic.py`
  (`MatlabEscherichiaColi`, nicht registriert) überschreibt genau diese mit
  MATLABs Arithmetik. Die Referenztests und
  `tools/verification_record.py translation` rechnen mit dieser Klasse und
  ergeben das Protokoll von 3.0.1 auf die Stelle; ohne Argument misst das
  Werkzeug das ausgelieferte Modell (Tabelle „Since version 3.1.0").
  **Regel für künftige Behebungen:** ändert eine den Referenzlauf, kommt sie
  in eine eigene Methode und ihr Original als Überschreibung nach
  `matlab_arithmetic.py` — keine Toleranz anfassen. Der Musterscan
  (Wert bei `[i]` geschrieben, in den nächsten Zeilen bei `[prev]` gelesen)
  fand sonst nur PID-Differenzen, Integratoren, durchgehend verzögerte
  Blöcke (Pichias Regler, der OTR-Block, `CER` aus `OUR[prev]` — in beiden
  Modellen gleich) und die Klemmen auf den vorigen Schritt: `thetaL`
  (kommentiert) und **OTR — neu als F-34**, wie F-05. Beim Testen gelernt:
  Pichias Begasungsregler sitzt beim mitgelieferten Sollwert 20 % am
  Anschlag, der P-Anteil ändert dort nichts; Tests nehmen 80 %.
  `test_a_resumed_run_is_not_inoculated_a_second_time` prüfte „`cXL` wächst
  im Schritt nach dem Neuladen" — in der ersten Minute schwingt pO2 bei
  Projekt 716 zwischen 0 und 300 %, und F-03 verschob Schritt 21 in ein
  Tal ohne Sauerstoff, in dem die Lauge verdünnt. Jetzt: der Schritt nach
  dem Neuladen gleicht dem des ununterbrochenen Laufs auf 1e-9.
- **F-34** OTR im eigenen Schritt begrenzt (wie F-05), auch der Startwert
  in `init_common_variables` (pO2₀ > 100 % ergab einen negativen). Bitgleich,
  weil `_growth` vor der ODE läuft und alle Leser `OTR[prev]` nehmen. Die
  Begrenzung von `OTR[prev]` bleibt als Schutz für Projekte aus 3.0.x. Die
  Gegenprobe-Unterklasse ruft `super()._growth` und schreibt danach den
  unbegrenzten Wert neu in `OTR[i]` (alle Eingänge der Formel sind
  Vorschrittwerte).
- **F-35/F-36** Siedegrenze. Entschieden über die **ältere MATLAB-Fassung**
  (`matlab/Pichia_pastoris.m`, `thetaL(end)` nach dem Anhängen, mit
  Logzeile): gemeint war der neue Wert. Der Dampfdruckzweig bleibt bei genau
  100 °C erreichbar (`thetaL[prev] < 100` ist dann falsch). Dabei F-36
  gefunden: `log10(thetaL/TnG)` statt `log10(TL/TnG)`, gegen die
  Wasserdampftafel geprüft. `start_temperature(p)` in `shared.py` hält den
  Startwert und wird von Henry, `thetaL` und `thetaLm` benutzt — ohne Henry
  war ein Start bei 105 °C nicht gleich einem bei 100 °C. Das Modell zählt
  `a.boiling_steps`; `ControlApp._report_boiling` schreibt die Logzeile nur
  lesend (je Block: Zähler gestiegen = gesiedet). Szenario für Tests: Mantel
  150 °C (`thetaD0`, `thetaDJ_WP`), die Heizung allein schafft 48 °C.
- **F-12** Reglerzustände. `core/run_state.py`: `snapshot(state)` nimmt aus
  `a` alle Zahlen, Flags, Texte (ohne `NOT_RUN_STATE`: Anti-Windup-Veto der
  Installation und Sitzungsbuchhaltung), von jeder `a`-Reihe die letzten
  **zwei** Werte (Pichia liest `[back]`) und den letzten Wert **jeder**
  `v`-Reihe; `restore` setzt `a` darüber und füllt aus `v` nur, was die
  Datenbank als NaN zurückgab (also die nicht gespeicherten Reihen, F-13).
  Angewandt nur bei gleicher Prozesszeit des letzten Schritts
  (`abs_tol` 1e-12). `run_stateTab(projectID PK → projectTab CASCADE,
  process_time, state JSON)` legt `_save_run_state` per `CREATE TABLE IF NOT
  EXISTS` selbst an — keine Migration, jede alte Datenbank nimmt es.
  `load_project_state`: mit Schnappschuss kein `_adopt_inoculation`
  (der Schnappschuss weiß es genau), `restarted_variables` leer. Export: im
  Manifest (`run_state`), Import reicht es an `save_project` weiter. Gemessen
  bitgleich gegen den durchgehenden Lauf (`tests/test_run_state.py`).
  **Stolperstein beim Messen:** `load_project_state` rechnet ohne `dt` mit
  `DEFAULT_DT` = 18 s, nicht mit den 2 s der Oberfläche.
- **F-06** Pichia-Rührerregler: `clamp(cI_agi, 0, 1)` statt `NStmax`,
  Entscheidung des Anwenders (Schaltervorgabe bleibt aus). Beim
  mitgelieferten Sollwert bitgleich — bewiesen über „I-Anteil bleibt < 1",
  weil die Klemme inline steht und keine Gegenprobe-Unterklasse ohne Kopie
  der ganzen Methode ginge. Szenario, in dem die Obergrenze greift: Sollwert
  115 %, ab Schritt 1661. Die alte Begründung (Untergrenze hält den Rührer
  oben) war falsch, siehe Befund 1 unter „Pichia bleibt außen vor".
- **F-09** `f_FR1`–`f_FR3` entfernt: in `DEAD_PARAMETERS`, aus dem Template
  mit `remove_dead_parameters`, CSVs danach mit `seed.export_defaults`
  neu geschrieben (nur die 11 Zeilen weg), `definition.yaml` von Hand. Anders
  als `tmax` beim Programmstart auch aus Nutzerdatenbanken
  (`gui/app.py::_remove_dead_parameters`, Kopie `.pre-cleanup.db`), weil die
  Kategorie „Flags" sichtbar ist. Fest eingetragene Parameterzahlen in fünf
  Tests um 1 bzw. 2 kleiner (E.-coli-Modell 254, Projekt 519: 283).
  `test_nothing_reads_the_dead_parameters` prüft die Grundlage der Liste.
- **F-11** Kühlwasser: `clamp(yC/100·mdotCmax·10, 0, mdotCmax)` in beiden
  Modellen. Die Masterarbeit (`additional_files/Iff_Mastersthesis.pdf`)
  enthält zur Temperaturregelung nur den Quelltext im Anhang, keine
  Begründung für den Faktor 10. Entschieden nach Messung: Faktor bleibt
  (Verstärkung, ohne ihn schlechter), Obergrenze kommt (physikalisch). Im
  Normalbetrieb höchstens 590 kg/h → bitgleich. Szenario für Tests:
  Abkühlen 37 → 30 °C (`thetaL0`, `thetaD0`, `thetaLw`). E. coli und Pichia
  unterscheiden sich weiter in der `yC`-Klemme (E. coli nur unten bei −100,
  Pichia `min(100, …)`); nach der Flussgrenze ohne Wirkung.
- **F-13/F-15** `variable_handlingTab` an die Modelle angeglichen:
  `db/additions.py::complete_variable_handling` mit `MODEL_VARIABLES` (sechs
  neue `variableTab`-Zeilen) und `ASSIGNED_SERIES` je `function_file`
  (dazu/weg), angewandt auf jeden Organismus mit diesem `function_file`.
  Beim Start `gui/app.py::_complete_variables` (ohne Kopie: es ändert nur,
  was künftig gespeichert wird). Template und CSVs wie bei F-09,
  `definition.yaml` nur der Abschnitt `variables:` aus dem Template ersetzt
  (die Datei weicht sonst vom Template ab: Verstärkungen, Anti-Windup-
  Schalter — nicht mitgezogen). Folgen in Tests: `xO2` startet nicht mehr
  neu, `test_data_budget` zählt die Werte je Schritt jetzt selbst (716: 65),
  der GUI-Test zur Neustartmeldung entfernt die `xO2`-Zuordnung von Hand.
  `upload_rate` liest die Portierung nicht; die entfernten Zeilen standen
  in MATLAB auf `never`.
- **F-14** `start_operatorID` → `process_operatorTab`. Beim Nachmessen
  gefunden, dass es kein Schönheitsfehler war: `save_project` mit
  Startoperator 4 wirft `IntegrityError`, die ganze Sitzung bleibt
  ungespeichert. Reparatur `migrate.fix_start_operator_reference` baut nur
  `processTab` neu (Text von Tabelle und Index wörtlich wie in
  `migrate_schema.sql`, sonst schlägt `test_migration_is_idempotent` am
  Schematext an), prüft nur `foreign_key_check(processTab)` — ein Verstoß
  anderswo in einer alten Datenbank soll sie nicht bei jedem Start blockieren.
  Läuft beim Start als Erstes. Template danach mit `VACUUM` (ein Test
  erwartet 0 freie Seiten).
- **F-16** `LWw` 14 → 10 kg, Entscheidung des Anwenders. Alle Quellen
  (DB, Excel, Arbeit) hatten 14. `repair.correct_liquid_weight_setpoint`
  neben `correct_pichia_feed_gains`, beide in `_correct_known_errors` mit
  **einer** Kopie; der Bericht trägt `liquid_weight_projects`, das Öffnen
  eines solchen Projekts schreibt `corrected_liquid_weight_note()` ins Log.
  Referenz-CSVs behalten 14 (Beleg des MATLAB-Laufs).
- **F-17** `AAF` umbeschriftet, aus den Formeln begründet (kLa·(1 − AAF),
  `AAF/tauF0` in 1/h). `VAF^(TON/Ttast)` bleibt: Modellannahme „jede Zugabe
  wirkt schwächer", keine Vorlage. `additions.VARIABLE_LABELS` +
  `correct_variable_labels`, beim Start im selben Schritt wie F-13. Im
  Variable Pool an der Stelle des Originals (Gruppe „Liquid Volume")
  belassen, nur die Beschriftung „AF activity [-]". `test_seed` zählt jetzt
  60 leere Beschreibungen statt 61.
- **F-04** pH-Pumpen mit eigener Grenze. Beim Testen gelernt: Pichias Medium
  springt im ersten Schritt von `pH0` = 5,0 auf pH 7,41 (chemisches
  Gleichgewicht); ein Sollwert relativ zu `pH0` liegt dort auf der falschen
  Seite. Tests nehmen pH 3 bzw. 11.
- **F-32** nicht behoben, nachgemessen (30.11.2026): 6.12.0 ist weiter die
  neueste PySide6, alle Tests bestehen, Exit-Code 139; 6.11.3 Exit-Code 0.
  `PySide6<6.12` bleibt. Gemessen in einer eigenen venv im Scratchpad, die
  `.venv` des Projekts bleibt auf 6.11.2.

**3.1.0 abgeschlossen am 30.11.2026** (CHANGELOG datiert). Tag `v3.1.0`
erst nach grüner CI auf allen drei Systemen für den Abschluss-Commit.

### Behobene MATLAB-Fehler in 3.2.0

Gleiches Vorgehen wie in 3.1.0. Die Fehler kommen aus Phase 0 des
Reglerwerkzeugs (`Projektplan_Regleroptimierung.md`).

- **F-37** Sauerstoffbilanz. `OxygenExchange` (`organisms/shared.py`) hält die
  Konstanten des Schritts — genau die Werte, aus denen MATLAB `OTR[i]` und
  `OUR[i]` rechnete (`OTRmax[prev]`, `xOGin[prev]`, `RQ[prev]`, `a.StO`,
  `a.qXpXSgr`, die `_growth` dafür in `a` ablegt) — und rechnet OTR und OUR
  beim `cOL`/`cX`, das der Löser gerade hat. `LuttmannTerms.oxygen` trägt sie
  in die ODE; `None` heißt MATLABs Konstanten. Nach der ODE werden `OTR[i]`
  und `OUR[i]` aus dem Endzustand neu geschrieben. Naht `_oxygen_exchange`,
  Original `None` in `tests/matlab_arithmetic.py`; das Protokoll von 3.0.1
  bleibt auf die Stelle (`verification_record.py translation` vorher/nachher
  identisch). **Folgen in Tests:** die F-34-Tests rechnen beidseitig mit
  MATLABs Sauerstoffarithmetik (`_matlab_oxygen`), denn F-34 ist eine
  Korrektur darin; der Pichia-Anti-Windup-Test prüfte ein Artefakt von F-37
  (D-Anteil auf schwingender Messung) und prüft den Schalter jetzt an der
  Obergrenze (Sollwert 115 %). Gegenprobe: Naht auf `None` → die drei
  Verhaltenstests rot. Rechenzeit +6 bis 11 %. Eine Grenze bleibt bewusst:
  Wachstum und Substrataufnahme sind weiter je Schritt eingefroren (aus
  `cOL[prev]`); steif ist nur der Sauerstoff, und nur der ist umgestellt.
  **Ältere Messzahlen** zu den Reglern in diesem Dokument (Abschnitte
  „Reglereinstellung", „Pichia bleibt außen vor", `tune_po2.py`,
  `tune_pichia.py`) sind vor 3.2.0 gemessen. Wer sich auf eine davon stützt,
  misst sie neu; nachgemessen ist bisher nur Phase 0 des Reglerwerkzeugs.
- **F-38** Pichias Temperaturmaster: `KP_temp1`/`KI_temp1` 8 / 0,1 → 130 /
  1000 (Nachstellzeit 80 h → 0,13 h), gefunden mit dem Reglerwerkzeug (SIMC,
  τc = 4θ, gerundet). `repair.correct_pichia_temperature_gains` teilt sich
  mit `correct_pichia_feed_gains` den Körper (`_correct_pichia_gains`), aber
  **ohne Projekte** — Entscheidung des Anwenders: nur Pichia-Vorgaben und
  -Modelle, Projekte behalten ihre Werte, auch 519/520 der Vorlage. Läuft
  beim Start in `_correct_known_errors` mit derselben einen Kopie. E. coli
  bleibt 8 / 0,1 (fährt 32 °C = `thetaDJ_WP`). τc = θ wurde verworfen: der
  Master steht bei 12 K abwärts am Kühlanschlag, ohne Anti-Windup, und
  unterschwingt 2,5 K (4θ: 0,5–0,8 K). Damit gilt die Begründung „der
  Temperatur-Master erreicht seine Anschläge nie" (Abschnitt „Ein Schalter je
  Regelkreis") nur noch für E. coli und Normalbetrieb; `f_awtemp` bleibt
  unverdrahtet, `test_the_temperature_master_stays_away_from_its_stops` misst
  weiter E. coli.

**3.2.0 abgeschlossen am 01.12.2026** (CHANGELOG datiert). Vor dem Tag
`v3.2.0`: grüne CI für den Abschluss-Commit **und** ein Bau von Hand
(`workflow_dispatch`), weil Bau und Release mit den Actions auf Node 24
noch nie gelaufen sind.

### Eine Versionsnummer, drei Stellen, die sie zeigen

`biofermentation.__version__` ist die Quelle. `pyproject.toml` hat keine
eigene Nummer mehr — hatch liest sie über `[tool.hatch.version]` von dort —,
der Startbildschirm und der Info-Tab zeigen sie, und
`tools/make_launcher.py` stempelt sie in `CFBundleShortVersionString`.

Vorher hielt jede Stelle eine Kopie, und so gehen sie auseinander: das Fenster
sagte 3.0, das Paket 0.1.0, und das gebaute `.app`-Bündel nahm seinen Stempel
vom Paket. `test_packaging.py` hält die drei zusammen.

### Zwei Stände, ein Repository

`github.com/Yumatlab/bioprocesssimulation` enthält bereits die
MATLAB-Anwendung. Dieses Repository hat damit **keine gemeinsame Historie** —
es ist eine eigene Wurzel. Zusammengebracht wird beides bewusst und sichtbar,
nicht durch einen Push:

- **Die Portierung geht auf einen eigenen Branch**, `python-port`, und von
  dort über einen Pull Request. `remote.origin.push` ist fest darauf
  eingestellt und `push.default` steht auf `nothing`, damit ein nacktes
  `git push` überhaupt kein Ziel hat.
- **`tools/pre-push-guard.sh` erzwingt es**, statt es zu versprechen. Der
  Hook weist drei Dinge ab: einen Push auf `main`/`master` der Gegenseite,
  das Löschen eines Remote-Branches, und jeden Push, der Commits der
  Gegenseite nicht als Vorfahren enthält — also genau das, was `--force` und
  `--force-with-lease` sonst durchlassen. Installiert wird er mit
  `tools/install-hooks.sh`; `.git/hooks` ist nicht Teil des Repositorys, ein
  Hook, der zählt, muss also getrackt und von dort kopiert werden.
- **Fünf Fälle durchgespielt** (Push auf main, neuer Branch, Überschreiben
  mit fremden Commits, Löschen, normales Fortschreiben) — die drei
  verbotenen scheitern, die zwei erlaubten laufen.

### Offen aus Phase 0

- **`main` der Gegenseite holen und ansehen**, bevor irgendetwas
  zusammengeführt wird. Erst dann ist zu entscheiden, ob die Portierung in
  ein Unterverzeichnis zieht — `.github/workflows/ci.yml` muss in jedem Fall
  im Wurzelverzeichnis liegen, sonst läuft die Matrix nicht.
- **CI-Matrix** läuft erst nach dem ersten Push (Plan §0.2). Der Workflow
  liegt bereit und baut auf jeden `v*`-Tag beide Installationsdateien.
  **Bis dahin ist der Windows-Build nicht nur ungetestet, sondern nie gebaut
  worden** — Cross-Compiling gibt es bei PyInstaller nicht, die CI ist der
  einzige Weg dorthin.
- ~~**Lizenz**~~ **festgelegt: MIT.** `LICENSE`, `license`-Feld in
  `pyproject.toml`, ein Abschnitt im README und der Info-Tab sagen es jetzt
  alle vier.

  Drei Dinge, die dabei auseinanderzuhalten waren. **Der CC-BY-4.0-Absatz im
  Info-Tab war die Lizenz der MATLAB-Anwendung**, wörtlich von dort
  übernommen — über den Python-Port sagte er nichts, und damit stand der
  rechtlich unter „alle Rechte vorbehalten". CC BY ist kein Copyleft, der
  Port durfte also frei gewählt werden; geschuldet ist nur die Namensnennung,
  und die steht jetzt in `LICENSE` und im Info-Tab: **Lena Sophia Kaletsch**
  als Vorentwicklerin der Anwendung (Version 1.3, 01.03.2024) und das
  BIOSIM-Programm von Prof. Dr.-Ing. R. Luttmann. **CC BY taugt nicht für
  Code** — Creative Commons rät selbst davon ab (keine Patentklausel, keine
  Quell-/Objektcode-Unterscheidung). Und **das gepackte Bündel enthält Qt**:
  PySide6 steht unter LGPLv3, eine Weitergabe der gebauten Datei schuldet
  den Lizenztext und die Möglichkeit, die Qt-Bibliotheken auszutauschen. Für
  die Weitergabe des Quellcodes gilt das nicht. `docs/installation.md` hat
  dafür einen eigenen Abschnitt.

---

## Der PCS-Tab

Plan: `python/Projektplan_PCS_Tab.md`. Phase 0 (Festlegen) am 14.11.2026,
Phase 2 (Spezifikation, Layoutdatei) am 16.11.2026 gegen Commit `5347fe2`.
Phase 1 (Bausteine) am 16.11.2026 nachgeholt; Phase 2 hing nicht von ihr ab. Phase 3 (Tab, nur lesend) am 16.11.2026. Phase 4 (Bedienung) am 16.11.2026. Phase 5 (Feinschliff) am 17.11.2026.

### Elementliste — jede Zeile mit ihrem Leser im Modell

Zeilen: E. coli `organisms/escherichia_coli/model.py`, Pichia
`organisms/pichia_pastoris/model.py`. Beide Modelle lesen jedes Flag an der
gleichen Stelle und unter der gleichen Bedingung; die Unterschiede stehen unter
den Befunden.

| Element | Flag | wird gelesen, wenn | E. coli | Pichia | Rückmeldung |
|---|---|---|---|---|---|
| Säure | `f_acid` | `Mode_pH == 0` | 550 | 577 | `v.FT1` |
| Lauge | `f_alkali` | `Mode_pH == 0` | 549 | 576 | `v.FT2` |
| Feed | `f_feed`, `R_feed` | kein Exponential-/Pulsfeed und `Mode_pO2 != 4` | 325–326 | 350–351 | `v.FR{n}` |
| Ernte | `f_harvest` | `Mode_harvest != 1` | 532 | 562 | `v.FH` |
| Antischaum | `f_antifoam` | `a.ToI != 0` — nie bei Beimpfung zur Zeit 0 (Phase 2) | 537 | 566 | keine Flussreihe |
| Begasung | `f_aeration` | jeder Modus (bis 3.0.1 in 2, 3 nur N2/CO2, F-08) | 368, 476 | 395, 519 | `v.FnG` |
| Luft | `f_air` | `Mode_pO2` nicht 2/3 und `f_aeration == 1` | 477 | 520 | `v.FnAIR` |
| Sauerstoff | `f_O2` | `Mode_pO2` nicht 2/3 und `f_aeration == 1` | 499 | 521 | `v.FnO2` |
| Stickstoff | `f_N2` | `f_aeration == 1`, jeder Modus | 369 | 396 | `v.FnN2` |
| Kohlendioxid | `f_CO2` | `f_aeration == 1`, jeder Modus | 370 | 397 | `v.FnCO2` |
| Rührer | `f_motor` | `Mode_pO2 != 1` | 469 | 513 | `v.NSt` |
| Kühlung | `f_cooling` | `Mode_temp == 0` | 605 | 626 | `a.mdotC` |
| Heizung | `f_heating` | `Mode_temp == 0` | 606, 651 | 627, 659 | Automatik `a.mdotH`; Hand: nicht gespeichert |
| Beimpfung | `f_Inoc` | bleibt der vorhandene Knopf | 227 | 250 | `a.inoc_occ` |

Füllstände werden in `_volume` geschrieben: E. coli 696–697 (`VL`, `VR1`,
`VT2`, `VT1`), Pichia 702–704 (dazu `VR2`). Startwerte der Flüsse setzt
`organisms/shared.py` 249–264 aus `f_motor`, `f_aeration`, `f_air`, `f_O2`,
`f_N2`, `f_CO2`, `f_harvest` — ohne Modusprüfung, nur für Index 0.

### Befunde aus Phase 0

- **`f_FR1`, `f_FR2`, `f_FR3` haben keinen Leser** in `src/` (Suche über den
  ganzen Baum). Kein Ventil dafür. (Seit 3.1.0 entfernt, F-09.)
- **`f_aeration` schaltet in `Mode_pO2` 2 und 3 das Gas nicht ab.**
  `_aeration` kehrt dort sofort zurück (E. coli 474, Pichia 517); Luft, O2 und
  `FnG` schreibt der Regler ohne Blick auf den Hauptschalter (E. coli 419–421,
  464–465; Pichia 462–466, 507–510). Der Hauptschalter wirkt dann nur noch auf
  N2/CO2. Steht er auf 0, bleiben `FnN2[i]`/`FnCO2[i]` auf der NaN-Vorbelegung,
  die Summe `FnG[i]` wird NaN, `xOGin[i]` fällt auf 0 (E. coli 109–112) und
  `carry_forward` setzt am Schrittende `FnG` auf den Vorwert. Der nächste
  Schritt rechnet den Sauerstoffeintrag dann mit `xOGin = 0` bei
  weiterlaufendem `FnG`. Gelesen, nicht gemessen; außerhalb des verifizierten
  Fensters (`Mode_pO2 = 1`). Das Modell bleibt, wie es ist; der PCS-Tab sperrt
  das Begasungsventil in 2/3 (Entscheidung 7). **Seit 3.1.0 behoben (F-08),
  Sperre entfallen.**
- **Feed hängt an `a`, nicht nur an `p`.** Exponential- und Pulsfeed setzt der
  Phasenautomat über `a.switch_exp`/`a.switch_pulse` (`control/phases.py`
  345, 356; zurückgesetzt 283–284, 310–311). Solange einer davon steht, liest
  das Modell `f_feed` nicht. `PcsView.load` bekommt deshalb `state`, nicht
  nur `p`.
- **Welches Reservoir fließt, ist nicht immer `R_feed`.** E. coli schreibt bei
  Exponential-, Pulsfeed und `Mode_pO2 = 4` immer `FR1` (283–323). Pichia
  nimmt bei Exponential- und Pulsfeed `R_feed` (316–329), bei `Mode_pO2 = 4`
  aber ebenfalls `FR1` (347). Die Leitung zeigt den Fluss aus `v`, das Ventil
  den Befehl aus `p` — die Trennung zeigt das richtig, ohne Sonderlogik.
- **Nur sechs Flags haben einen Panelschalter** (`gui/widgets/panel_specs.py`
  33–34, 59–60, 123, 152): `f_alkali`, `f_acid`, `f_cooling`, `f_heating`,
  `f_harvest`, `f_feed`; `f_feed` ohne `modes`. `f_motor`, `f_aeration`,
  `f_air`, `f_O2`, `f_N2`, `f_CO2`, `f_antifoam` stehen nur in `parameterTab`
  (Kategorie 8 „Flags", Typ `switch`). Ihre Bedingung und die Zusatzbedingung
  des Feeds stehen deshalb in `pcs_specs.py`.
- **Ernte:** das Modell prüft `Mode_harvest == 1` und liest sonst das Flag.
  Das Panel bietet nur 0 und 1 an, also gleichwertig zu `== 0`.

### Entscheidungen

1. Tabname „PCS". 2. Direkt nach „Control Options". 3. Reservoirwahl nur im
Feed-Panel; das Fließbild zeigt sie an. 4. Antischaum- und Erntegefäß ohne
Füllstand. 5. Ventilklick schaltet sofort. 6. Beimpfung bleibt der vorhandene
Knopf. 7. Begasungsventil in `Mode_pO2` 2/3 gesperrt, Tooltip nennt den
pO2-Regler — **seit 3.1.0 aufgehoben** (F-08: der Hauptschalter wirkt jetzt in
jedem Modus).

### Regeln

- **Befehl und Rückmeldung getrennt.** Das Ventil zeigt das Flag aus `p`, die
  Leitung den Fluss aus `v`/`a`. Im Automatikbetrieb ist das Ventil gesperrt,
  sein Symbol folgt dem Fluss, der Tooltip nennt den Regler.
- **Ein Schreibweg.** Ventilklick → `_set_parameter` → `load_panels()`;
  Paneländerung → `_set_parameter` → `pcs_view.load(state)`. Kein Panel wird
  nach seiner eigenen Änderung neu geladen.
- **Verdrahtung ist Code, Anordnung ist Text:** `pcs_specs.py` und `pcs.yaml`.
  Kein Ventil für ein Flag, das kein Modell liest.

### Stand nach Phase 2 (16.11.2026)

Neu: `gui/pcs_specs.py`, `gui/pcs_layout.py`, `resources/layouts/pcs.yaml`,
`tests/test_pcs_specs.py` (33 Tests, einer davon braucht Qt).

- **`pcs_specs.py` liegt in `gui/`, nicht in `gui/widgets/`.** Jeder Import aus
  `gui/widgets/` lädt über `widgets/__init__.py` PySide6; die Spezifikation ist
  Daten und wird ohne Fenster getestet. Neben ihr liegt `pcs_layout.py`, wie
  `panel_layout.py` neben `panel_specs.py`.
- **Quellen tragen ihren Behälter:** `"p:Mode_pH"`, `"v:FT1"`, `"a:mdotC"`.
  Bedingungen lesen nur `p` und `a` (`read()`), Flüsse und Füllstände `v` und `a`.
- **`Lock(source, values, owner)`:** das Ventil gehört dem
  Bediener nur, solange der Wert in `values` liegt; sonst nennt
  `ValveSpec.locked_by(p, a)` den `owner` für den Tooltip. Bis 3.1.0 gab es
  `complete=False` für eine Sperre, die nur Entscheidung des Tabs war (nur
  die Begasung, Entscheidung 7); mit F-08 entfallen — jede Sperre ist jetzt
  eine Tatsache über das Modell und wird am Verhalten geprüft.
- **Die Modusbedingung steht zweimal, ein Test hält sie zusammen.** Abweichung
  vom Plan: die sechs Panel-Flags lesen ihre Bedingung nicht aus den
  `SwitchSpec`s, weil `panel_specs.py` Qt lädt.
  `test_the_panel_switches_carry_the_same_conditions` vergleicht Quelle, Werte
  und Paneltitel (läuft nur mit PySide6).
- **Sperren sind am Verhalten geprüft, nicht nur an der Quelle.** Für jedes
  Ventil und jeden Wert jedes `Mode_`-Parameters (aus
  `parameter_controlmodesTab.csv`) laufen zwei kurze Läufe mit Flag 0 und 1,
  gesetzt *nach* `build_state` (sonst wirkt der modusblinde Startwert aus
  `shared.py`). Gesperrt muss das Ventil genau dort sein, wo das Flag nichts
  ändert — bitgleich. Gegenprobe: eine fehlende Rührersperre in
  `Mode_pO2 = 1` und eine zu strenge Gassperre in `Mode_pO2 = 4` fallen beide
  auf. `f_feed` teilen sich die Feed-Ventile; dort zählt nur die eigene Reihe.
- **Leitungen heißen `<x>_line`, Pumpen `<x>_pump`** (seit Entscheidung 8), damit jede Id auf dem Blatt eindeutig ist
  (Alarme zeigen über sie auf ihr Element).
- **Heizleitung zählt nur in `Mode_temp = 1`** (`PipeSpec.counts_when`). Im
  Handbetrieb heizt das Modell elektrisch und schreibt `a.mdotH` nicht
  (E. coli 604–607) — der Wert stünde auf dem letzten Automatikstand.
- **`pcs.yaml`:** `elements` (Pflicht, [x, y] in 0…1) und `pipes` (Knicke,
  optional). Einträge für Reservoirs, die der Organismus nicht hat, sind
  erlaubt (bis `MAX_RESERVOIRS = 3`). Fehler → Kreisanordnung um den Kessel
  plus Grund; `load_pcs_layout` wirft nie.
- **Tests ohne PySide6:** die `conftest.py` überspringt sonst alles.
  `PYTHONPATH=src python -m pytest --noconftest tests/test_pcs_specs.py`.

Befunde aus Phase 2:

- **Antischaum dosiert nie, wenn bei t = 0 beimpft wurde.** Das Modell nimmt
  `a.ToI != 0` als „beimpft"; `f_InocStart` und eine Beimpfung im ersten
  Schritt (`ToI = t[prev] = 0`) lassen `ToI` auf 0. Gelesen und im Probelauf
  bestätigt (das Flag ändert dann nichts); das Modell bleibt. Kein Lock, weil
  `Lock` nur Werte aufzählt; die Probe setzt `a.ToI = 1e-6`.
- **Projekt 519 hat negative Feed-Verstärkungen für Reservoir 2**
  (`KP_feedR2 = -2`, `KI_feedR2 = -15`, `KD_feedR2 = -0.009`; Reservoir 1
  positiv). Der Regler pumpt dann, wenn die Konzentration *über* dem Sollwert
  liegt. Ob Absicht, nicht geprüft.

Verschoben: **Menüeintrag „Settings → PCS layout…" kommt mit Phase 3.** Ohne
Tab öffnete er eine Datei, die nichts bewirkt. `write_user_pcs_layout()`
steht bereit.

### Stand nach Phase 1 (16.11.2026)

Neu: `gui/widgets/pcs_elements.py` (`ValveButton`, `TankGauge`,
`VesselWidget`, `draw_pipe`), `tests/test_pcs.py`; Alarmfarben
`ALARM_WARNING`, `ALARM_ALARM`, `ALARM_COLORS` in `indicators.py`; Bild
`08_pcs_elements.png` in `gui/screenshots.py` (der Rendertest zählt jetzt 9).

**Entscheidung 8 (16.11.2026): Symbole nach R&I, Farben nach ISA-101,
Variante b.**

- **Symbolik nach `matlab/RI.drawio`** (Symbole der DIN EN ISO 10628-2; die
  Norm selbst nicht eingesehen). `pcs_specs.SYMBOLS = ("pump", "valve",
  "control_valve", "motor")`, je `ValveSpec` ein `symbol`. Pumpen überall, wo
  das Modell eine Pumpenrate dosiert (Säure, Lauge, Feed, Antischaum —
  `FT1max` heißt „Pump rate acid"), Regelventile mit Membranantrieb auf den
  Gasen (vor den MFCs), Absperrventile für Begasung gesamt, Kühlung, Heizung,
  ein Motor für den Rührer. **Abweichung vom R&I (Wunsch des Anwenders):** die
  Ernte läuft über ein Ventil am Reaktorboden (`harvest_valve`), nicht über
  die Pumpe `FH` des Schemas. Ids: `acid_pump`, `alkali_pump`,
  `antifoam_pump`, `feed{n}_pump`, `harvest_valve`; Gase `<gas>_valve`.
- **Farben nach ISA-101, Variante b** (Leitgedanke aus Sekundärquellen, nicht
  aus der Norm): Ausrüstung grau; Zustand ist Form — gefüllt dunkel = läuft
  bzw. offen, hohl = steht bzw. zu; gesperrt = blasser plus Kennzeichen „A"
  (Automatik). Gesättigte Farbe nur für Alarme. Eine aktive Leitung bekommt
  eine gedeckte Medienfarbe; ein Test hält jede Medienfarbe unter Sättigung
  0,45 und jede Alarmfarbe über 0,8.
- **`ValveButton(label, symbol)`** ist ein checkbarer `QAbstractButton`.
  `set_state_now()` lädt ohne Signal (wie `SlideSwitch`). `set_locked(owner)`
  schaltet ab, zeichnet „A" und schreibt den Besitzer in den Tooltip; geladen
  werden kann ein gesperrtes Element weiterhin, damit es dem Fluss folgt.
- **`TankGauge`** ist eine Flasche (Schulter = 100 %), **`VesselWidget`** ein
  Behälter mit gewölbtem Boden, max-/min-Marke, Welle bis zur Oberkante (dort
  setzt das Layout den Motor), Rührer (gefüllt = dreht) und Begasungsring
  tief im Behälter, Ablaufstutzen an der tiefsten Stelle des Klöpperbodens
  (der Kessel läuft vollständig leer) bis zur Unterkante; Name links, Zahlen
  rechts davon. `VesselWidget.outlet()` liefert den Endpunkt des Stutzens:
  dort beginnt in Phase 3 die Ernteleitung (senkrecht hinunter bis zur Höhe
  des ersten Knicks in `pcs.yaml`), nicht in der Kesselmitte. Die min-Marke
  steht bei `VLmin / VLmax` (Projekt 716: 5 von 11 l, 45 %) — Daten, kein
  Layout; der Anwender hat entschieden, sie so zu lassen, weil sie sich über
  `VLmin` steuern lässt.
- **Das M im Motor ist ein Pfad**, um die Mitte seines Umrisses zentriert.
  Nach Schriftmetrik zentriert saß es sichtbar daneben (Platz für Akzente und
  Unterlängen, plattformabhängig). Motor 28 px, Pumpe 26 px (Test: der Motor
  ist nicht kleiner).
  Beide: ▽ auf der Oberfläche, darunter Name und „3.20 l · 64 %" (wahrer
  Anteil, Füllstand auf 0…1 begrenzt). Ohne Maximum (0, None, NaN) kein
  Füllstand und kein Text — für Antischaum und Ernte.
- **Leitungen** sind kein Widget, sondern `draw_pipe(painter, points, medium,
  live, share=0.5)` für die Zeichenfläche in Phase 3. Aktiv: Medienfarbe,
  4 px, Pfeil; inaktiv: grau, 1,5 px, kein Pfeil. Das R&I setzt den Pfeil an
  den Eintritt ins Ziel — `share` erlaubt das; die Stelle kennt erst die
  Zeichenfläche (Phase 3).
- **`set_alarm(None | "warning" | "alarm")`** an jedem Baustein, sonst
  `ValueError`. Warnung: gestrichelter Rahmen, Alarm: durchgezogen; beide mit
  kleinem Dreieck und Ausrufezeichen. Noch ruft es niemand (Plan 5.6).
- Keine Mindestbreite über 120 px (Test); Texte werden gekürzt.

### Stand nach Phase 3 (16.11.2026) — der Tab, nur lesend

Neu: `gui/widgets/pcs_view.py` (`PcsCanvas`, `PcsView`, `read_value`,
`FLOW_EPSILON = 1e-6`), `tests/test_pcs_view.py`; eingehängt in
`control_app.py`; „PCS" in `HIDEABLE_TABS`; Menü **Settings → PCS layout…**
(teilt sich `_open_layout_file` mit „Panel layout…"); Bild `09_pcs_tab.png`
(der Rendertest zählt jetzt 10). Abnahme erfüllt: die Werte an den Leitungen
sind die des Variable Pool (`test_the_numbers_are_the_variable_pool_numbers`,
gleiches Format `.4g`).

- **Einhängen:** `self.pages["PCS"]` als erster Eintrag, also direkt nach
  Control Options; gebaut auch wenn ausgeblendet. `load_panels()` ruft
  `pcs_view.load(state)`, `refresh()` ruft `pcs_view.refresh(state)` nur, wenn
  der Tab sichtbar ist. Ein Problem mit `pcs.yaml` steht im Log.
- **`load(state)`**: Besitzer je Element aus `ValveSpec.locked_by(p, a)`;
  gehört es einem Regler, zeigt es „A" und den Regler im Tooltip, sonst sein
  Flag. **`refresh(state, alarms=())`**: Flüsse, Füllstände, Rührer; ein
  Element eines Reglers zeigt, ob seine Leitung fließt. Alle Elemente sind
  abgeschaltet — Bedienung ist Phase 4.
- **Platzierung:** Positionen sind Anteile der Fläche; Behälter skalieren mit
  Unter- und Obergrenze, Pumpen und Ventile haben feste Größe. Ein Ventil
  setzt `ValveButton.line_point()` auf die Position, nicht seine Mitte —
  beim Regelventil sitzt die Leitung unter Stange und Antrieb. Der Reaktor hat
  immer eine gerade Breite, und der Motor wird an seiner Wellenmitte
  ausgerichtet (`_align_motor`): einzeln gerundet hatte die Welle einen
  Halbpixel-Knick.
- **Leitungen:** Die Ernteleitung beginnt an `VesselWidget.outlet()` (tiefste
  Stelle) und fällt senkrecht bis zum ersten Knick. Gas in den Reaktor endet
  an `VesselWidget.gas_inlet()` (Lanze im Deckel), waagerecht vom letzten
  Knick, dann senkrecht; die Lanze führt im Kessel zum Begasungsring.
  Die Anordnung folgt dem R&I: Vorlagen unten in einer Reihe, Leitungen
  treppenförmig, die linke am höchsten, Pumpen in einer Spalte — keine
  Kreuzungen.
- **Pfeil** dort, wo die Leitung ins Ziel eintritt (`arrow_share`); bei einem
  Punkt als Ziel (Gasverteiler) am Ende des eigenen Leitungsstücks, vor der
  gemeinsamen Sammelleitung.
- **Werte an Leitungen** (`value_boxes`): starten neben dem Pfeil und wandern
  in 8-px-Schritten stromaufwärts, bis sie kein Element, keinen Namen und
  keinen anderen Wert berühren; findet sich entlang der Leitung keine Lücke
  (Heizleitung bei 1000 px zwischen Kessel, Ventil und „Heating water"),
  rücken sie in 6-px-Schritten von der Leitung ab und wandern erneut. Jeder
  feste Versatz lag irgendwo auf etwas.
  Getestet mit allen Gasen und Feed an, drei Fenstergrößen.
- **Namen:** Ein Element auf einer Leitung von einem benannten Behälter oder
  einer benannten Versorgung trägt keinen eigenen Namen (`shows_label`); der
  Rührer steht rechts neben dem Motor, darunter läuft die Welle.
- **Einheiten:** aus `variableTab` für `v:`-Reihen; `PipeSpec.unit` für
  `a:`-Werte — Kühl- und Heizwasser in kg/h wie `mdotCmax`/`mdotHmax`.
- **Füllstandstext** mit drei signifikanten Stellen und höchstens zwei
  Nachkommastellen: unter der schmalen Flasche wurde sonst abgeschnitten.

Offen aus Phase 3:

- **`v.AAF` heißt im Variable Pool „added AF [l]"** — vielleicht doch ein
  Volumen, aus dem sich ein Füllstand der Antischaumvorlage ergäbe
  (Entscheidung 4). Nicht geprüft.
- Unter etwa 1000 px Breite rücken die Vorlagen der unteren Reihe aneinander;
  die Fläche selbst geht bis 480 px.


### Stand nach Phase 4 (16.11.2026) — Bedienung

Geändert: `gui/widgets/pcs_view.py` (Signal `PcsView.parameter_changed(str,
float)`), `control_app.py` (`_panel_changed`, `_pcs_changed`),
`tests/test_pcs_view.py`. Abnahme: ganze Suite grün (741 bestanden, 1
übersprungen, 1 xfail wie zuvor), darin der E.-coli-Referenzlauf.

- **Bedienbar ist ein Element genau dann, wenn es dem Bediener gehört.**
  `PcsView.load(state)` ruft `set_locked(owner)`; das schaltet frei oder
  sperrt. Vor dem ersten `load` ist alles gesperrt.
- **Das Fließbild schreibt nie selbst in `p`.** `ValveButton.toggled` →
  `PcsView.parameter_changed(name, 0.0 | 1.0)` → `ControlWindow._pcs_changed`
  → `_set_parameter` (`runner.editing()`, Logeintrag) → `load_panels()`, das
  auch das Fließbild neu lädt (die Feedpumpen teilen sich `f_feed`).
  `toggled` statt `clicked`: es trägt den neuen Zustand, und
  `set_state_now` blockiert es — Laden meldet nichts.
- **Panels melden jetzt an `_panel_changed`**, nicht mehr direkt an
  `_set_parameter`: schreiben, dann nur `pcs_view.load(state)`. Kein
  `load_panels()` nach einer Paneländerung (Test) — es fasste das Feld an, in
  das gerade jemand tippt.
- **Besitzerwechsel** laufen über dieselben zwei Wege: Moduswechsel im Panel
  (`_panel_changed`) und Phasenwechsel (`_phase_changed` → `load_panels()`),
  auch `a.switch_exp`/`a.switch_pulse`.
- **Der Tab rechnet nichts** (`test_the_tab_computes_nothing`): Laden,
  Aktualisieren und Zeichnen lassen `p` und `v` unverändert. Ein Klick auf
  die Feedpumpe ergibt bitgleich den Lauf, in dem `f_feed` im selben Schritt
  von Hand gesetzt wurde.
- Entscheidung 3 bleibt: das Reservoir wird im Feed-Panel gewählt; die Pumpe
  des nicht gewählten Reservoirs ist gesperrt.


### Anpassungen nach dem ersten Ausprobieren (16.11.2026)

Dreizehn Wünsche des Anwenders nach dem ersten Ausprobieren. Im Chat
geschrieben, wo Qt nicht lief; am 17.11.2026 zum ersten Mal mit Qt gelaufen.

1. Kessel kleiner (`REACTOR_SHARE = (0.22, 0.50)`), Begasungsleitung ohne
   Bogen: `aeration_line: []`, die Fläche führt sie waagerecht bis über die
   Lanze und senkrecht hinein.
2. Reservoirzahl aus dem Organismus (`runner.organism.metadata.n_reservoirs`),
   nicht aus dem Projekt — Pichia zeigt immer zwei.
3. Blasen nur, wenn Gas in den Kessel fließt (`VesselWidget.set_gassing`).
4. Blasen-Animation: drei Arten (`BUBBLE_STREAMS`), `PcsView.bubble_timer`
   (80 ms) läuft nur bei sichtbarem Tab; bewegt wird nur, wenn der Prozess
   läuft (`set_running`, aus `ControlWindow.refresh`) und Gas fließt.
5. Kühlwasser in l/min über `rhoH2O`, Heizung in kg/h. **Am 17.11.2026
   ersetzt:** beide in g/h, auf Wunsch des Anwenders (Phase 5 unten).
6. Flusswerte springen nicht: Feld fester Breite (`READING_TEMPLATE`),
   Ausrichtung zur Pfeilseite; `value_boxes()` liefert Dreier-Tupel
   `(box, text, alignment)`.
7. Aktive Leitungen werden nach den inaktiven gezeichnet.
8. `O₂`, `N₂`, `CO₂` als Beschriftung; Einheiten über `pretty_unit`
   („l min⁻¹"). Hoch- und Tiefstellung sind in der Systemschrift von macOS
   darstellbar (im Bild geprüft); unter Windows nicht geprüft.
9. Lanze bei Gasfluss und Ablaufstutzen bei Ernte in Leitungsfarbe
   (`set_gassing`, `set_draining`).
10. Ernteleitung: `harvest_line: []`, fällt aus dem Stutzen und läuft
    waagerecht in die Seite des Erntegefäßes.
11. Rührer zeigt die Drehzahl („Stirrer · 400 rpm", `stirrer_reading`).
12. Keine Leitung im Bereich eines Symbols (`_outside_symbols`,
    `ValveButton.symbol_rect`).
13. Brühe färbt sich: `BrothSpec` in `pcs_specs.py` (beige mit `cXL`, voll bei
    100 g/l; bei Pichia grün mit `cP1L`, voll bei 1 g/l — beide Werte
    geschätzt), `broth_color` in `pcs_elements.py`.

Was der erste Lauf mit Qt ergeben hat (771 bestanden, 1 übersprungen,
1 xfail):

- **Das Feld fester Breite (Punkt 6) passte nicht mehr zwischen Gasventil und
  Sammelleitung.** 85 px Feld gegen 60 px Lücke bei einer 762 px breiten
  Fläche (Fenster 1000 px): der Wert lag auf dem Stellantrieb des O₂-Ventils,
  `test_no_reading_covers_an_element_a_name_or_another_reading[size1]` schlug
  fehl. Bei 1280 px bestand der Test, aber nur, weil der Wert über den Namen
  der Versorgung auswich — links vom Ventil, weit weg vom Pfeil. Behoben in
  `pcs.yaml`, nicht im Code: Sammelleitung von x = 0,26 auf 0,32,
  Begasungsventil von 0,40 auf 0,43. Jetzt steht jeder Gaswert bei allen drei
  Größen zwischen Ventil und Pfeil. **Wer eine eigene `pcs.yaml` neben der
  Datenbank hat, behält die alte Anordnung.**
- **„Liegt auf nichts" ist nicht „steht richtig".** Der Überdeckungstest war
  bei 1280 px grün, während der Wert neben dem falschen Bauteil stand.
  `test_a_gas_reading_stands_between_its_valve_and_the_collector` hält die
  Absicht fest; mit der alten Anordnung schlägt er bei 1000 und 1280 px fehl
  (Gegenprobe gelaufen).
- **Zwei Zähltests in `test_dialogs.py` kannten die Antischaum-Vorlage noch
  nicht** (Kessel 60 → 62 Parameter, Modell 253 → 255: `VT30`, `FT3max`). Der
  Test war falsch, nicht der Code; im Chat waren diese Tests ohne Qt nicht
  gelaufen.
- Die Fläche ist schmaler als das Fenster: die Laufspalte rechts nimmt
  238 px. „1000 px" im Test heißt 762 px Fließbild.


### Stand nach Phase 5 (17.11.2026) — Feinschliff

Abnahme: ganze Suite grün (804 bestanden, 1 übersprungen, 1 xfail).

- **Kühl- und Heizwasser in g/h** (Wunsch des Anwenders). `PipeSpec.factor`
  (1000) ersetzt `PipeSpec.density`; die Umrechnung über `rhoH2O` in l/min ist
  weg. **Gemessen, wie groß die Zahlen werden:** in zwei Stunden Automatik
  kühlt Projekt 716 mit bis zu 68 128 g/h, 519 mit 121 618; von Hand ist es
  `mdotCmax` = 1 500 000 g/h. `.4g` schreibt daraus „6.813e+04" —
  `value_text` schreibt deshalb ab 10 000 die ganze Zahl mit schmalen
  Leerzeichen als Tausendertrennung („68 128"). Alles, was auch der Variable
  Pool zeigt, bleibt weit darunter und behält dessen Format (Test).
  `PipeSpec.widest` gibt den beiden Mantelleitungen ein Feld für sieben
  Stellen, damit der Wert von 12 bis 1 500 000 g/h nicht springt (Test).
- **Messwerte am Kessel:** pH, pO₂, ϑ als Block unter „Stirrer · … rpm",
  rechts der Welle zwischen Motor und Deckel — dem einen Streifen, den keine
  Leitung kreuzt. `VESSEL_READINGS` in `pcs_specs.py` nennt **dieselben
  Reihen und Nachkommastellen wie die Istwertfelder der Panels** (`pHL`,
  `pO2`, `thetaL`, also die wahren Werte; die Messreihen stehen bei E. coli
  still, siehe fünfte Abweichung). Zwei Tests halten das zusammen, einer gegen
  `CONTROL_PANELS`, einer gegen den angezeigten Text der Panels. Die Kästen
  zählen zu `label_boxes`, die Flusswerte weichen ihnen also aus; frei von
  Bauteilen und unter dem Deckel geprüft bei 700, 1000, 1280 und 1600 px.
- **Strichanimation:** helle, halbtransparente Striche laufen auf jeder
  aktiven Leitung in Flussrichtung (`draw_pipe(..., travel=)`,
  `FLOW_DASH`, 24 px/s). Ein Timer für Striche und Blasen
  (`PcsView.animation_timer`, vorher `bubble_timer`), der nur läuft, solange
  das Fließbild zu sehen ist — auch herausgelöst (Test) — und der nur bewegt,
  solange der Prozess rechnet. Ein stehender Prozess mit laufenden Strichen
  behauptete einen Fluss, den das Modell nicht rechnet.
- **Packaging-Test** `test_the_pcs_layout_ships_with_the_bundle`: `pcs.yaml`
  liegt im Ordner, den `build/specs.py` ins Bündel nimmt. Ohne die Datei
  zeigte die gebaute Anwendung still die Kreisanordnung.
- **Handbuch:** eigener Abschnitt 6 „The plant at a glance: the PCS tab",
  PCS in der Tabelle der Tabs und der Textdateien; die folgenden Abschnitte
  rücken um eins, ein Querverweis („see section 9" → 10) ist nachgezogen.
  `architecture.md`: ein Absatz zum PCS-Tab, einer zu den herauslösbaren Tabs.
- **Die Farben bleiben benannte Konstanten in `pcs_elements.py`, nicht in
  der QSS — bewusst, gegen den Plan.** Die Bausteine zeichnen selbst; QSS
  erreicht sie nur über eine `Q_PROPERTY` je Farbe (`qproperty-…`), also rund
  zwanzig Eigenschaften für ein Bild, dessen Farben eine Entscheidung sind
  (ISA-101, Entscheidung 8) und von einem Test bewacht werden (Medien unter
  Sättigung 0,45, Alarme darüber). Eine `style.qss` neben der Datenbank könnte
  diese Regel still brechen. Plan 2.5 lässt „bzw. als benannte Konstanten"
  ausdrücklich zu.

### Nach Phase 5: Ernte, Lanze, Rührer (17.11.2026)

- **Das Erntegefäß zeigt das gesamte geerntete Volumen**, ohne Füllstand.
  Keine neue Zeitreihe und nichts auf dem Blatt aufsummiert, sondern die
  Volumenbilanz: `ode_volume` beider Modelle hat `FH` als einzigen Abfluss
  aus `VL`, also ist geerntet, was aus `VL0` und den Vorlagen (`VR{n}0`,
  `VT10`, `VT20`) kam und nicht mehr dort ist (`PcsSpec.harvest_balance`,
  `harvested_volume`). Das bleibt richtig nach dem Wiederöffnen eines
  ausgedünnt gespeicherten Projekts, wo Σ `FH·Δt` über die gespeicherten
  Punkte falsch wäre. Gegen Σ `FH[i]·Δt` geprüft auf 1e-9 (E. coli und
  Pichia); ohne den Laugenterm schlägt der Test fehl (Gegenprobe gelaufen).
  `VAF`/`VT3` gehören nicht hinein: die Antischaum-Vorlage geht nicht in `VL`.
  **`p.VH` ist nicht das Erntegefäß**, sondern gehört zur Heizung
  (`a.mHmax = VH · rhoH2O`); eine Kapazität des Erntegefäßes steht in keiner
  Tabelle, deshalb kein Füllstand.
- **Gasstriche bis zum Ring:** die Lanze im Kessel bekommt dieselben Striche
  (`flow_dash_pen`, gleiches Muster in Pixeln) mit `travel` minus der Länge
  der Begasungsleitung — ein Strich, der die Leitung verlässt, tritt im selben
  Moment in die Lanze ein (`PcsCanvas.lance_travel`).
- **Rührer dreht sich:** vier Blätter von der Seite, je so lang, wie ihr
  Winkel sie zeigt, die hinteren blasser (`IMPELLER_TURNS = 0.8` Umdrehungen/s
  — ein Symbol, nicht die Drehzahl). Bei Drehung 0 ist es das bisherige Bild.
  Steht der Rührer, die alten zwei hohlen Blätter.
- **Blasen werden mitgenommen**, wenn gerührt und begast wird: eine seitliche
  Schwingung, die mit der Steighöhe wächst (`BUBBLE_SWIRL`). Höhe und Größe
  bleiben, nur x ändert sich; alles bewegt sich nur bei laufendem Prozess.
- **Befund dabei: Werte ohne Einheit.** Das Fließbild nahm Einheiten nur aus
  den *sichtbaren* Variablen (`lookups.variable`, `visible = 1`). `FH` ist
  nicht sichtbar — der Erntefluss stand als nackte „1" da, bei E. coli auch
  `FR2`. Jetzt aus `lookups.variable_units` (alle Zeilen von `variableTab`);
  `test_every_reading_carries_its_unit`.

### Doppelmantel, Gas vor dem Ventil, Heizung von Hand (17.11.2026)

- **Doppelmantel rechts** (`VesselWidget.jacket_polygon`, `jacket_span`):
  ein flaches Trapez im 10-px-Rand des Widgets, 9 px dick
  (`JACKET_WIDTH`), innen von 16 % bis 76 % der Kesselhöhe (`JACKET_RANGE`),
  die Außenwand an jedem Ende 7 px kürzer (`JACKET_SLANT`). Die Leitungen
  treffen die Wand bei 24–29 % und 63–66 % (gemessen bei 700 bis 1600 px),
  also mit über 10 px Abstand auf der geraden Außenwand. Erste Fassung
  (6 px, vom max-Strich bis zum Boden) war dem Anwender zu dünn und zu hoch. Kühl- und Heizleitung werden unter dem Kessel gezeichnet und
  enden damit an der Außenwand des Mantels; ihre Höhe liegt bei drei
  Fenstergrößen im Mantel (Test). Der Mantel nimmt die aufgehellte Farbe des
  Mediums an, das fließt, bei beiden (von Hand) die Mischung.
- **Gas vor geschlossenem Begasungsventil** (`standing_stretches`): die
  Gase laufen weiter in den Verteiler, die Strecke von dort bis
  `STANDING_GAP` = 6 px vor dem Ventilsymbol wird aktiv gezeichnet, ohne Pfeil
  und ohne Wert. Nur für Leitungen, die an einem Knoten beginnen — die
  Ernteleitung hinter dem geschlossenen Ventil bleibt leer (Test).
  **Befund dabei:** mit `f_aeration = 0` zeigt die Luftleitung weiter
  7,5 l/min — `FnAIR` wird nicht neu geschrieben und von `carry_forward`
  fortgeschrieben. Das ist das Modell, nicht das Fließbild; nicht geändert.
  **Seit 3.1.0 (F-08) fließt dort nichts mehr**; die stehende Gassäule kommt
  aus `charged_pipes()` (offenes eigenes Ventil, kein Fluss).
- **Heizung von Hand** (`PipeSpec.instead`, `Substitute`): das Modell heizt im
  Handbetrieb elektrisch (`PH = PHmax` bei `f_heating = 1`) und schreibt
  kein `mdotH`. Die Heizleitung ist dann aktiv und zeigt die Leistung
  („10 000 W", aus `p:PHmax`). Gelesen, nicht gerechnet: der Tab ändert am
  Lauf nichts (Test). **Kühlung von Hand floss schon**, aber erst ab dem
  nächsten gerechneten Schritt — `mdotC` setzt nur der Schritt, und die
  Leitung zeigt den Fluss, nicht den Befehl. Bei pausiertem Prozess sieht man
  nach dem Klick deshalb nichts; das bleibt so und steht im Handbuch.

### Die Datengrenze (17.11.2026)

Wunsch des Anwenders: die maximal erlaubte Datenmenge ermitteln, bei 90 %
anhalten und warnen, nach Bestätigung bis 99 % weiter. `core/data_budget.py`
(ohne Qt), Prüfung in `ControlWindow._check_data_limit` nach jedem Block und
in `_may_run` beim Drücken von Run.

**Eine harte Grenze gibt es nicht.** SQLite 3.45.1 endet bei
`max_page_count` = 4 294 967 294 Seiten zu 4 KiB, rund 17,6 TB. Begrenzend
sind die Kosten, und die wachsen linear mit den *gespeicherten* Werten.
Gemessen an Projekt 716, Speichern und Öffnen in getrennten Prozessen:

| | 8 h, 835 258 Werte | 24 h, 2 505 658 Werte | je Wert |
|---|---|---|---|
| Speichern | 2,2 s, +97 MB | 6,9 s, +287 MB | 2,8 µs, ~115 B |
| Wieder öffnen | 0,8 s, Spitze 326 MB | 2,3 s, Spitze 831 MB | 0,9 µs, ~300 B |
| Datei | 56 MB | 168 MB | 67 B |

Pichia (519, 74 Werte je Schritt) kostet je Wert dasselbe. Die Reihen im
Speicher sind klein (10 MB nach 8 h). **Am teuersten ist das Wiederöffnen**,
weil `load_project_variables` alle `dataTab`-Zeilen holt, bevor es pivotiert.

**`MAX_STORED_VALUES = 5 000 000` ist eine Wahl auf diesen Messungen**, nicht
eine Eigenschaft von SQLite: Wiederöffnen bleibt unter etwa 1,5 GB (Spielraum
auf einem 8-GB-Laptop), Speichern bei etwa 14 s hier, Datei etwa 335 MB. Das
sind 48 h E. coli bei Δt = 2 s und jedem Schritt, 37 h Pichia. Der 14-h-Lauf
des Anwenders liegt bei 29 % (1 461 600 Werte); ein Test hält ihn unter 90 %. Unter Windows ist nichts gemessen.
Würde das Öffnen auf Streaming umgebaut, fiele die Spitze und die Grenze
dürfte steigen.

- **Gezählt wird nach der Regel von `_save_series`**: was beim Öffnen im
  Speicher war, ganz; danach jeder Schritt mit `i % n == 0` und immer der
  letzte. Der erste Entwurf rundete stattdessen auf und zählte bei 121
  Schritten in Siebenerschritten 18 statt 19 — gefunden vom Test, der die Zahl
  gegen `save_project(...)["values"]` hält. Ein zweiter Test hält sie über
  Speichern, Wiederöffnen und erneutes Speichern gegen die Zeilen in `dataTab`.
- **Gezählt werden nur Variablen, die auch in `v` stehen.**
  `variable_handlingTab` ordnet E. coli 77 zu, gespeichert werden 58 — die 19
  Pichia-Variablen ohne Bilanz (siehe Offen aus Phase 2). Dafür neu:
  `Lookups.stored_variables`, beim Öffnen mitgelesen wie alles andere.
- **Mit der Speicherauflösung der Einstellungen**, mit der das Fenster
  geöffnet wurde. Eine gröbere, erst beim Speichern gewählte kennt die Prüfung
  nicht; die Warnung kommt dann früh, nicht spät.
- **Die 90-%-Frage kommt einmal je Fenster**, wenn sie bestätigt wurde. Wer
  „Stay paused" wählt, wird beim nächsten Run wieder gefragt. Bei 99 % hält
  der Lauf an und startet nicht mehr; beides steht im Log.
- Die Dialoge sind eigene Methoden (`_ask_past_data_warning`,
  `_tell_data_limit_reached`), damit die Tests sie ersetzen — ein modaler
  Dialog im Test ist ein hängender Lauf.

### Liquid-Weight-Regler überarbeitet (16.11.2026)

**Bewusste Abweichung von MATLAB, vom Autor gewünscht** — die sechste neben
den vier in der Begasung und `sensor_lag`. In `_liquid_weight` beider Modelle:
im Automatikbetrieb (`Mode_harvest = 1`) verlässt nur dann Flüssigkeit den
Kessel, wenn das Gewicht `VL[prev] * rhoL` über dem Sollwert `LWw` liegt. An
oder unter dem Sollwert ist `FH[i] = 0` und der I-Anteil `cI_LW[i]` beginnt
wieder bei null. Im Original hielt der I-Anteil die Erntepumpe auch unter dem
Sollwert am Laufen, bis er abgebaut war. Handbetrieb (`FHrelw` bei
`f_harvest = 1`) und der Referenzlauf (`Mode_harvest = 0`) sind unberührt.
Tests: `tests/test_liquid_weight.py` (ohne Qt lauffähig); Gegenprobe ohne
die Sperre schlägt fehl.

Zu wissen: in den Vorlageprojekten ist `LWw = 14 kg` bei `VLmax = 11 l` und
`rhoL = 1 kg/l` — mit diesen Werten lässt der Regler nie etwas ab.


### Antischaum-Vorlage (16.11.2026) — Erweiterung des Modells

Das Original kennt kein Antischaum-Volumen: `AAF` ist trotz der Beschriftung
„added antifoam [l]" eine Wirkgröße, die abklingt und den kLa mindert; die
Dosierung hat keine Pumpenrate, `VAF` ist dimensionslos. (Beschriftung seit
3.1.0 „antifoam activity [−]", F-17.) Vom Autor gewünscht
und nach Säure/Lauge (T1, T2) benannt:

| Name | Art | Bedeutung | Vorgabe |
|---|---|---|---|
| `VT30` | Parameter, Kategorie Instrumentation | Volumen der Vorlage bei t = 0 [l] | 0,5 (geschätzt) |
| `FT3max` | Parameter, Kategorie Instrumentation | Rate der Antischaumpumpe [l/h] | 0,1 (geschätzt) |
| `VT3` | Reihe | Restvolumen [l] | Start `VT30` |
| `FT3` | Reihe | Fluss der Pumpe [l/h] | Start 0 |

- **Modell:** `organisms/shared.antifoam_reservoir(state, prev, i)`, von beiden
  Modellen direkt nach `_antifoam` gerufen. Die Pumpe läuft unter genau der
  Bedingung der Dosierung (`f_antifoam == 1` und `a.ToI != 0`) und stoppt bei
  leerer Vorlage. **Reine Anzeige:** die Wirkung `AAF` sieht die Vorlage nicht,
  das Volumen geht nicht in `VL` ein — jede andere Reihe bleibt bitgleich
  (Test). Die Eigenheit „bei Beimpfung zur Zeit 0 dosiert nichts" gilt damit
  auch für die Pumpe.
- **Datenbank:** `db/additions.add_antifoam_reservoir(db, dry_run=True)` nach
  dem Muster von `repair.add_flags`: eine Transaktion, wiederholbar, zuerst
  Probelauf. Schreibt `parameterTab`, `default_bioreactorTab` (je Kessel),
  `model_parameterTab` (je Modell), `project_parameterTab` (je vollständigem
  Projekt), `variableTab`, `variable_handlingTab` (je Organismus). Auf die
  Vorlage angewendet (danach `VACUUM`, sonst bleibt eine freie Seite und
  `test_the_size_of_a_database…` schlägt fehl) und die Default-CSVs mit
  `export_defaults` neu erzeugt — rein additiv, 18 Zeilen.
- **Eine Datenbank von vorher läuft weiter:** die Modelle lesen beide Parameter
  mit Vorgabe 0 (`p.get`), also keine Pumpe und kein Füllstand. Wer den
  Füllstand will, ruft die Funktion einmal auf seiner Datenbank auf.
- **Fließbild:** `TankSpec("antifoam", …, "v:VT3", "p:VT30")`, Pumpe und
  Leitung melden `v:FT3`.
- Zählende Tests um zwei erhöht (`test_db`, `test_repair`, `test_transfer`).
- **Offen:** ob `VAF ** (TON / Ttast)` in der Dosierung schon eine sich
  leerende Vorlage beschreibt (0,975 je 0,3 s) — nicht geklärt; die neue
  Bilanz steht unabhängig daneben.

### Herauslösbare Tabs (17.11.2026)

Neu: `gui/widgets/detachable_tabs.py` (`DetachableTabs`, `DetachedWindow`),
`tests/test_detachable_tabs.py` (13 Tests). `ControlWindow.tabs` ist jetzt ein
`DetachableTabs`.

- **Auslösen:** Kontextmenü auf dem Reiter („Detach" / „Bring back") oder
  Doppelklick auf den Reiter (heraus, und wieder herein). Keine Drag-Geste.
  Gilt für jeden eingehängten Tab, auch Control Options und Information.
- **Die Seite wird umgehängt, nicht kopiert.** Der Zustand jeder Seite liegt
  in ihren Widgets; es gibt sie einmal. `detach(title)` ersetzt die Seite am
  selben Index durch einen Platzhalter (ein Satz, Schaltfläche „Bring back")
  und setzt sie in ein `DetachedWindow`; `attach(title)` tauscht zurück.
  Reiter, Index und Titel bleiben stehen.
- **Fenster schließen = zurückholen.** `DetachedWindow.closeEvent` meldet
  `closing`, das `attach` ruft. `attach` nimmt den Eintrag zuerst aus
  `_detached` und schließt dann das Fenster — der zweite Aufruf über das
  Signal findet nichts mehr und tut nichts.
- **Aktualisiert wird, was der Anwender sieht:** `ControlWindow.refresh()`
  fragt `tabs.visible_pages()` — der vordere Tab und jede herausgelöste
  Seite. Ein Tab, der hinten liegt und nicht herausgelöst ist, wird weiter
  nicht gezeichnet (Test). `detached_changed` ruft `refresh()`, damit eine
  Seite beim Herauslösen sofort den aktuellen Stand zeigt.
- **Hauptfenster schließen:** `closeEvent` ruft nach der Schließen-Frage
  `tabs.attach_all()` — erst zurück, dann zu. Wird die Frage abgebrochen,
  bleiben die Fenster offen.
- **Ausgeblendete Tabs** stehen nicht im Tab-Widget; `detach` findet den
  Titel nicht und liefert `False`.
- **Fenstertitel** „<Tabname> — <Projektname>"; das Layout des Fensters hat
  keine Ränder, also ist seine Mindestgröße die der Seite (Test). Geöffnet
  wird in der Größe, die die Seite im Tab hatte.
- **`tabs.reveal(page)`** statt `setCurrentWidget` für „Information zeigen":
  eine herausgelöste Seite ist kein Kind des Tab-Widgets mehr, ihr Fenster
  wird nach vorn geholt.
- Der Zustand „herausgelöst" wird nicht gespeichert.
- **Der Reiter sagt, dass es geht** (`DETACH_HINT` als Tooltip der
  Tableiste): weder Doppelklick noch Kontextmenü sind zu sehen. Das
  herausgelöste Fenster schließt mit Strg+W / Cmd+W
  (`QKeySequence.StandardKey.Close`).
- **Das herausgelöste Fenster hat kein Elternfenster.** Unter macOS zeigt es
  deshalb die Menüleiste des Hauptfensters nicht, solange es vorn ist; die
  Kürzel des Hauptfensters (Plot, Datentabelle) wirken dort nicht. Aus der
  Qt-Dokumentation gefolgert, nicht am Bildschirm geprüft; ob ein Kindfenster
  mit Elternteil besser wäre, ist offen.
- Schreibwege unverändert: ein Ventilklick im herausgelösten Fließbild läuft
  über `parameter_changed` → `_pcs_changed` → `runner.editing()` (Test).

Nicht geprüft: das Kontextmenü selbst (ein `QMenu.exec` im Test hängt; seine
beiden Einträge rufen `detach`/`attach`, die getestet sind) und das Verhalten
auf einem zweiten Bildschirm.

---

## Kessel und Organismen anlegen — ohne Python

Zwei Dialoge derselben Bauart, **Library → Bioreactors…** und **Organisms…**
auf dem Startbildschirm. Liste links, das Objekt rechts, vier Handlungen:
auswählen, aus einem bestehenden einen neuen machen, bearbeiten, löschen.

- **Neu heißt kopieren.** Welche Parameter einen Kessel oder einen Organismus
  ausmachen, ist nichts, wonach ein Formular fragen sollte — das Objekt
  daneben weiß es. Ein leeres Formular hieße, den Anwender das Datenmodell
  auswendig können zu lassen.
- **Eine Änderung erreicht nur Neues.** `create_model` kopiert die Werte in
  `model_parameterTab`, `create_project` von dort in `project_parameterTab`:
  zwei Lagen Kopie, und beide sind der Grund, warum ein gespeicherter Lauf
  reproduzierbar ist. Beide Dialoge sagen es in der Kopfzeile, sonst würde es
  jemand anders herum erwarten.
- **Was benutzt wird, wird nicht gelöscht.** Die Kaskade die Modelle
  mitnehmen zu lassen ist der Weg, auf dem die MATLAB-Version Projekte
  verloren hat; beide `delete_*` fragen vorher `*_usage`.
- **Die Kinetik ist kein Datensatz.** `organismTab.function_file` zeigt auf das
  Modell-Plugin; der Dialog zeigt den Namen und lässt ihn nicht ändern. Eine
  Kopie behält die Kinetik, aus der sie kopiert wurde — neue Bilanzgleichungen
  sind ein Plugin, kein Formular. Genau an dieser Linie verläuft die Grenze
  zwischen „ohne Python" und „mit".
- **Ein Umbenennen ist ein `UPDATE`.** Modelle und Projekte zeigen auf
  `organismID`, nicht auf den Namen. Über `import_definition` zu gehen würde
  auf den Anzeigenamen schlüsseln und den alten Organismus neben dem neuen
  stehen lassen.
- **`save_organism_parameters` fasst nur die Werte an.** Kategorien,
  Variablen und Modelle beim Speichern von vier Zahlen mitzuschreiben wäre
  viel Risiko für wenig.
- **`default_modelTab.organismID` ist die einzige Referenz ohne
  `ON DELETE CASCADE`** — diese Zeilen löscht `delete_organism` deshalb
  selbst. Kein von Hand nachgebautes Kaskadieren, sondern die eine Stelle, für
  die das Schema keines erklärt.

**Ein neuer Kessel oder Organismus allein ist nicht auswählbar.** Ein Projekt entsteht aus
einem **Modell** — Organismus × Kessel —, und `create_project` liest nichts
außer `model_parameterTab`. Bis dahin konnte niemand ein Modell anlegen: der
Import schreibt `modelTab`-Zeilen ohne `bioreactorID`, und MATLABs
ModelCreator ist nicht portiert. `create_model()` macht die drei Schritte in
**einer** Transaktion, und beide Dialoge haben den Knopf „Make selectable…"
neben dem Objekt, das er betrifft — der eine fragt nach dem Organismus, der
andere nach dem Kessel.

**Der Kessel gewinnt, wenn beide Seiten denselben Parameter nennen.** Er darf
nur einmal vorkommen: `project_parameterTab` ist `UNIQUE (projectID,
parameterID)`, ein Modell mit einem doppelten Parameter ergäbe ein Projekt,
das sich nicht anlegen lässt. MATLAB hängt die beiden Tabellen aneinander und
merkt es nicht.

### Der dritte Dialog: die Modelle selbst

**Library → Models…**, gleiche Bauart wie die anderen beiden. Ein Modell
konnte bisher nur *nebenbei* entstehen — über „Make selectable…" neben einem
Organismus oder einem Kessel —, und danach gab es keine Stelle, an der man
eines ansehen, umbenennen, korrigieren oder entfernen konnte. Dabei ist
`model_parameterTab` die einzige Tabelle zwischen einer Definition und einem
Lauf: `create_project` liest nichts anderes.

- **Die Paarung ist nicht editierbar.** Organismus und Kessel stehen als
  Beschriftung da, nicht als Auswahlfeld. Sie zu tauschen hieße, Werte aus
  einem Kessel stehen zu lassen, den das Modell nicht mehr nennt — der
  Parametersatz wurde beim Anlegen aus beiden kopiert. Eine andere Paarung
  ist ein anderes Modell, und dafür gibt es `create_model`.
- **Parameter lassen sich weder hinzufügen noch entfernen**, nur ändern.
  Welche ein Modell trägt, entscheiden Organismus und Kessel;
  `save_model_parameters` meldet einen unbekannten Namen zurück, statt eine
  Zeile anzulegen.
- **`model_parameters` sagt, woher jeder Wert kommt** — Organismus, Kessel
  oder beide (dann hat der Kessel gewonnen). Das ist das Einzige, was ein
  Modell gegenüber den beiden Sätzen, aus denen es gebaut ist, hinzufügt, und
  es steht im Tooltip jedes Feldes.
- **Duplizieren kopiert den Ist-Zustand**, nicht die Vorgaben. Eine Variante
  entsteht aus dem Modell, nicht aus dem, woraus das Modell einmal entstand —
  sonst wäre „Duplicate" dasselbe wie ein zweites `create_model` auf
  derselben Paarung, und die bearbeiteten Werte fielen weg.
- **`projectTab.modelID` ist die einzige Referenz ohne `ON DELETE`-Klausel.**
  SQLite weist das Löschen also von sich aus ab; `model_usage` wird trotzdem
  vorher gefragt, damit ein Satz dasteht statt eines Constraint-Fehlers — und
  damit der Knopf grau sein kann, bevor jemand darauf drückt.
- **Ein Filterfeld über den Parametern**, als einziger der drei Dialoge. Ein
  Kessel hat 60 Parameter, ein Modell 253; das ist der Unterschied zwischen
  Blättern und Suchen. Gefiltert wird über Name, Symbol, Kategorie und
  Beschreibung.
- **`isVisibleTo(parent)`, nicht `isVisible()`** — der Test dazu wäre sonst
  immer grün und immer leer: in einem nie gezeigten Dialog meldet jedes
  Widget `False`. Dieselbe Falle wie in UX-Punkt 7.

### Platz zurückgeben: die eine Stelle ohne `get_connection`

Ein gelöschtes Projekt macht die Datei nicht kleiner — SQLite merkt die Seiten
als frei vor und behält sie. Gemessen auf einer Arbeitskopie: 119 MB ohne ein
einziges Projekt darin, und die produktive MATLAB-Datenbank bestand zu 98,9 %
aus freien Seiten. `db/maintenance.py` gibt sie zurück, **Load Project →
Compact Database…** ist der Knopf dazu.

- **`VACUUM` läuft nicht in einer Transaktion**, und `get_connection` öffnet
  genau eine. Deshalb ist das die einzige Stelle im Projekt mit einer eigenen
  `sqlite3.connect(..., isolation_level=None)` — die Regel wird gebrochen und
  im Modulkopf benannt, statt still umgangen zu werden.
- **Ohne Checkpoint schrumpft nichts.** Im WAL-Modus schreibt VACUUM die neu
  gebauten Seiten ins Log; die Hauptdatei behält ihre Größe, bis
  zurückgefaltet und abgeschnitten wird. Gemessen ohne die Zeile: 78,88 MB
  vorher, 78,88 MB nachher, Freiliste leer — die Arbeit war getan und
  unsichtbar. `PRAGMA wal_checkpoint(TRUNCATE)` gehört dazu, und der Test
  prüft die **Dateigröße auf der Platte**, nicht die Freiliste.
- **Vorher eine Kopie**, über die Backup-API wie überall sonst. VACUUM ist
  atomar und rollt zurück wie jede Anweisung, schreibt aber jede Seite der
  Datei neu; dieses Projekt schreibt keine Datenbank ohne Kopie daneben um.
- **Die Zeile über der Liste sagt, was zu holen ist** („78,88 MB, davon etwa
  78,31 MB ungenutzt"). „78,88 MB" allein gibt niemandem einen Grund, etwas zu
  drücken.
- Gemessen: 82,7 MB → 0,6 MB in 0,06 s, Projektliste, `dataTab`-Zeilen und
  `integrity_check` unverändert.

## Projekte, Organismen und Bioreaktoren übertragen

Drei Pakete, alle über **Namen** verschlüsselt, nie über IDs — die
unterscheiden sich zwischen Installationen, und ein Paket mit IDs ließe sich
nur dort wieder einlesen, wo es herkommt.

| Paket | Modul | Enthält |
|---|---|---|
| Organismus | `db/definitions.py` | `organismTab`, `categoryTab`, `parameterTab`, `variableTab`, `variable_handlingTab`, `default_modelTab`, `process_variableTab` **und `modelTab`/`model_parameterTab`** |
| Bioreaktor | `db/bioreactors.py` | `bioreactorTab` und `default_bioreactorTab` |
| Projekt | `db/transfer.py` | Manifest `project.yaml` neben den lesbaren Tabellen des Exports |

Drei Dinge, die dabei gelernt wurden:

1. **Ein Organismus ohne Modell ist ein halber Organismus.** `create_project`
   liest den Parametersatz aus `model_parameterTab`; ein Import ohne
   `modelTab` sieht erfolgreich aus und scheitert beim ersten Projekt.
2. **`modelTab.name` ist tabellenweit `UNIQUE`, nicht je Organismus.** Ein
   neben seiner Vorlage importierter Organismus kollidiert auf dem Modell;
   `_free_model_name` hängt den Organismus in Klammern an.
3. **Ein Modell setzt Parameter, die der Organismus nicht definiert.** Der
   Kessel steuert seine eigenen bei, der Parametersatz eines Projekts ist die
   Vereinigung beider. Modellparameter werden deshalb gegen die ganze
   `parameterTab` aufgelöst, nicht nur gegen den Organismus.

**Der Export ist beides.** Die CSVs sind für Menschen — Phasentyp, Status,
Bedingung und Einheit ausgeschrieben statt als ID —, das Manifest ist die
Maschinenkopie davon und die einzige Datei, die der Importer liest. Prosa
zurückzuparsen wäre der falsche Weg.

**Pichia lässt sich zurzeit nicht als Organismus exportieren.** Die doppelten
Zeilen in `default_modelTab` (siehe Altlasten, Phase 2) machen es unmöglich zu
sagen, welcher Wert gilt; `export_definition` verweigert die Auskunft, statt
zu raten. Festgehalten als `xfail(strict=True)` in `test_transfer.py`.

## Projekt anlegen und löschen — in Phase 4 erledigt

Die beiden Pfade, über die die produktive Datenbank zerstört wurde, sind in
`db/project.py` neu gebaut, weil die Fenster aus Phase 4 sie brauchen.
`create_project` schreibt Projektzeile und Parametersatz in **einer**
Transaktion, `delete_project` löscht die Projektzeile und überlässt das
Kaskadieren SQLite. Kein `PRAGMA foreign_keys = OFF`, kein Nachbauen von Hand.
Die Anforderung unten bleibt als Begründung stehen.

## Anforderung an Phase 5: Projekt anlegen und löschen

Die produktive Datenbank ist über diese beiden Pfade zerstört worden. Die
Forensik ist eindeutig: von 733 je vergebenen Projekten sind 14 übrig, von
11,3 Millionen `dataTab`-Zeilen keine einzige, 98,9 % der Seiten sind frei.
Beide Pfade in der Python-Version **müssen** anders gebaut werden.

**Was in MATLAB passiert ist**

`ClosingScreen.deleteProject` schaltet die Fremdschlüssel ab
(`PRAGMA foreign_keys = OFF`, Kommentar „Manual cascade for speed"), löscht
dann von Hand aus `dataTab`, `timeTab` und `project_parameterTab`, schaltet
sie wieder ein und löscht zuletzt aus `projectTab`. Fünf einzeln
committende Anweisungen ohne Transaktion. Bricht etwas dazwischen ab, sind
alle Daten weg und die Projektzeile bleibt stehen. Das `catch` stellt das
Pragma wieder her, kann aber nichts zurückrollen — es gibt keine Transaktion.
Drei benutzte Projekte (707, 708, 712) stehen genau so in der Datenbank.

`CreateProject.CreateButtonPushed` fügt die Projektzeile ein und schreibt
danach 250 Parameterzeilen per `sqlwrite` — ebenfalls ohne Transaktion.
Projekt 732 hat 42 davon, lückenlos, endend exakt auf der höchsten je
vergebenen ID. Fünf weitere Projekte haben null.

Dazu vier verwaiste `.db-wal`-Dateien ohne zugehörige Datenbank: im
WAL-Modus committete Transaktionen stehen zunächst nur im WAL, und beim
Kopieren der `.db` ohne WAL sind sie verloren.

**Was Phase 5 daraus zu machen hat**

- `create_project` und `delete_project` sind **je eine** Transaktion über
  `get_connection`. Kein Zwischenzustand darf committet werden.
- **Das Kaskadieren macht SQLite.** Kein Nachbauen von Hand, und unter keinen
  Umständen `PRAGMA foreign_keys = OFF`. Ist das Löschen zu langsam, ist der
  Index das Mittel, nicht das Abschalten der Integritätsprüfung.
- Vor dem Löschen ein Backup über `save_project_with_backup` — die
  sqlite3-Backup-API, nie `shutil.copy`, damit das WAL mitkommt.
- Ein Test muss belegen, dass ein Abbruch mitten im Löschen **nichts**
  hinterlässt: entweder das Projekt ist vollständig weg oder vollständig da.

---

## Konventionen des Simulationskerns

- **Preallokation bleibt, die Blockgröße nicht.** `np.append` je Schritt ist
  O(n²) und kostet 7,3 s über 20 000 Schritte; MATLABs fester 20er-Block ist
  ebenfalls noch O(n²) (1,7 s bei 50 000 Schritten). `ensure_capacity`
  verdoppelt stattdessen und liegt bei 0,25 µs pro Schritt.
- **NaN heißt „nicht gerechnet".** `carry_forward` schreibt am Ende jedes
  Schritts Reihen fort, die das Modell nicht neu berechnet, statt eine Lücke
  zu hinterlassen.
- **`LSODA`, nicht `BDF`.** Über ein Fenster von 0,005 h ist das System nicht
  steif. LSODA bei rtol 1e-8 ist 6,7-mal schneller als BDF bei 1e-10 und weicht
  um 1e-6 ab. Begründung und Messreihe stehen in `core/integrate.py`.
  numba ist damit nicht nötig — 24 h Prozesszeit rechnen in 2,3 s.
- **MATLAB-Eigenheiten werden wörtlich übersetzt, nicht repariert.** Wo das
  Original einen Wert bei `idx` schreibt und im nächsten Ausdruck den bei
  `idx-1` liest, stand im Python-Code `# MATLAB lag`. Eine Korrektur vor dem
  Referenzlauf würde jede Abweichung unzuordenbar machen. **Seit 3.1.0
  behoben (F-03)**, siehe „Behobene MATLAB-Fehler in 3.1.0".

  **Vier Ausnahmen, alle in der Begasung und alle außerhalb des verifizierten
  Fensters.** Verifiziert ist der *Lauf*, nicht die Datei: Projekt 716 fährt
  `Mode_pO2` = 1 mit `f_O2` = 1, und keiner dieser Zweige wird dort betreten.
  Der Vergleich bei Schritt 403 ist nach jeder der vier Änderungen bitgleich
  geblieben — nachgemessen, nicht angenommen:

  1. `FnO2 = FnGw - FnAIR(previdx)` mischt einen aktuellen Sollwert mit einem
     vorherigen Fluss. Bei 100 % Sauerstoffanforderung geht `FnAIR` richtig
     auf null und `FnO2` wird dann `FnGw - FnGw` = 0 — **das Gas geht im
     Moment des höchsten Bedarfs aus**, gemessen 27 von 2000 Schritten. Auf
     dem Weg dorthin wird der Fluss negativ (−9 l/min bei Pichia) und `xOGin`
     verlässt [0, 1] (bis −0,48). In der Quelle steht an genau dieser Zeile
     `% HIER NOCHMAL CHECKEN`. Jetzt `FnAIR(idx)`.
  2. Die Pichia-Quelle summiert `FnG` an **allen drei** Stellen aus den
     Flüssen des vorigen Schritts, die E.-coli-Quelle an allen drei aus denen
     des aktuellen. `xOGin` teilt durch diese Summe und benutzt dabei die
     aktuellen Komponenten — gemessen fiel `xOGin` auf 0,079, wo nur Luft und
     Sauerstoff flossen und 0,209 die Untergrenze ist. Pichia rechnet jetzt
     wie E. coli.
  3. Die E.-coli-Quelle prüft `FnG(previdx) > 0` und teilt dann durch
     `FnG(idx)`. Ein Schritt ohne Gas ergibt `0/0`; das NaN wird anschließend
     von `carry_forward` durch das vorige Gemisch ersetzt und fällt nirgends
     auf. Geprüft wird jetzt der Index, durch den geteilt wird — so wie die
     Pichia-Quelle es schon tut.

  4. Die E.-coli-Quelle hat für die beiden Gase zwei Blöcke derselben Form
     untereinander, und der zweite trägt die Variable des ersten:

     ```matlab
     if app.p.f_O2 == 1
         app.v.FnO2(idx) = app.p.FnO2w;
     else
         app.v.FnAIR(idx) = 0;      % müsste FnO2 sein
     end
     ```

     Reinen Sauerstoff abzuschalten schaltete damit die **Luft** ab — und
     ließ `FnO2` ungeschrieben. Das Präallokations-NaN vergiftet die Summe
     eine Zeile weiter, `carry_forward` reicht daraufhin `FnO2` *und* die
     Gesamtmenge aus dem Vorschritt nach, und die friert auf ihrem Startwert
     ein: gemessen `FnAIR` = 0 und `FnO2` = 0 neben `FnG` = 7,5 l/min, ein
     Gasstrom, den keine Komponente speist. `xOGin` geht auf 0, `kLa` rechnet
     mit den 7,5 l/min weiter, `OTR` wird negativ, und pO2 fällt auf 0 —
     während die Oberfläche den Reaktor als begast anzeigt. `f_O2` ist ein
     `cyclic`-Flag und im Parameterdialog während des Laufs erreichbar. Die
     Pichia-Quelle hat die Zeile richtig.

  Festgehalten in `test_organisms.py`: das Einlassgemisch bleibt in
  [`xOAIR`, 1], kein Fluss wird negativ, `FnG` nie null, **`FnG` ist immer die
  Summe seiner Komponenten**, jedes Flag schreibt seinen eigenen Fluss, und
  pO2 bleibt unter dem Gleichgewicht seines eigenen Gasstroms. Die
  Summenprüfung ist die schärfste davon — sie hätte beide Defekte gefunden.

  **Die fünfte Abweichung: die Messwertverzögerung, zuerst nur bei Pichia.**
  Sie ist von anderer Art als die vier oben — kein Logikfehler, sondern ein
  Einheitenfehler. **Seit 3.1.0 (F-02) gilt sie für beide Organismen**; der
  Text unten beschreibt die Begründung von 3.0.x, warum E. coli damals das
  Original behielt.

  `meas_transfer_function` rechnet

  ```python
  T = dt / 3600          # dt liegt bereits in Stunden vor
  return previous + (T / tau) * (K * current - previous)
  ```

  Das Original übergibt `app.a.deltat` und teilt durch 3600, um von Sekunden
  auf Stunden zu kommen. In der Portierung ist `dt` schon in Stunden, also
  wird ein zweites Mal geteilt — und `tau` steht daneben in Sekunden. Ein
  Schritt schließt damit `dt/3600/tau` = **2,6e-09** des Abstands zwischen
  wahrem und gemessenem Wert: **jede Messgröße bleibt auf ihrem Anfangswert
  stehen.** Richtig wäre `dt/(tau/3600)` = 1/30 je Schritt bei tau = 60 s und
  Δt = 2 s. Die beiden liegen nicht einen, sondern **zwei** Umrechnungen
  auseinander, Faktor 3600² = 12 960 000 — die naheliegende Vermutung 3600 ist
  falsch, und `test_the_lags_differ_by_the_conversion_squared` (in
  `test_matlab_fixes.py`) schreibt es deshalb hin.

  **E. coli behielt bis 3.0.1 die Originalarithmetik.** Der Referenzlauf verifiziert sie:
  `pHLm`, `thetaLm`, `pO2m` und `cS1Lm` stimmen auf 1e-12 mit MATLAB überein.
  Das Original friert seine Messwerte also genauso ein, und eine Korrektur
  hier würde genau das kaputtmachen, wofür die Verifikation da ist. E. coli
  merkt nichts davon: sein Feed-Regler liest die *echte* Konzentration.

  **Pichia bekommt `sensor_lag`** — dieselbe Formel mit einer statt zwei
  Umrechnungen. Begründung, in dieser Reihenfolge:

  1. **Es gibt genau einen Leser einer Messgröße in dieser Anwendung**, und
     der steht im Pichia-Modell: `cSL = v[f"cS{n}Lm"][prev]` im Closed-Loop-
     Feed. Alle anderen Messreihen werden geschrieben und nie zurückgelesen —
     sie sind für Plot, Datentabelle und Export da. Die Abweichung berührt
     also genau einen Regelkreis und sonst keine Rechnung.
  2. **Ein Regler auf einer Konstanten regelt nichts.** Mit dem Original
     bleibt `cS2Lm` bei 0,000006 g/l, während `cS2L` auf 1,6 steigt; der
     Fehler bleibt bei seinem Sollwert stehen und der I-Anteil rampt die
     Pumpe weiter, bis die Kultur an der Methanoltoxizität stirbt.
  3. **Pichia ist nicht verifiziert** (kein Referenzlauf aus der aktuellen
     Quelle, siehe `docs/verification_escherichia_coli.md`). Hier ist also
     nichts zu verlieren, was es gibt — anders als bei E. coli.

  Seit 3.1.0 ruft auch E. coli `sensor_lag` (F-02, siehe „Behobene
  MATLAB-Fehler in 3.1.0"); `meas_transfer_function` ist aus `shared.py`
  entfernt. `test_both_organisms_measure_with_sensor_lag` bewacht beide
  Aufrufstellen.
- **Qt bleibt aus `core/` heraus, bis auf eine Datei.** `core/runner.py`
  läuft ohne Oberfläche und ohne PySide6; nur `core/simulation_runner.py`
  importiert Qt, und `core/__init__.py` zieht sie nicht mit herein. Ein
  Referenzlauf oder ein Test darf nie eine GUI-Abhängigkeit brauchen.
- **Fenster öffnen keine Fenster.** Jedes gibt über ein Signal bekannt, was
  der Anwender wollte; `gui/app.py` entscheidet, was aufgeht. Nur so ist ein
  Fenster einzeln testbar.
- **Das Plot-Layout wird von Hand gebaut, nicht von `PlotItem` genommen.**
  `PlotItem` hält seine linke Achse in Spalte 0 und die ViewBox in Spalte 1,
  und `QGraphicsGridLayout` kann keine Spalte davor einfügen. Zusatzachsen in
  einer eigenen Layoutzeile umfassen auch Titel und x-Achse und sitzen dann
  ein paar Pixel versetzt. Deshalb: Zeile 1 trägt alle y-Achsen *und* die
  ViewBox, Zeile 2 nur die x-Achse. Damit sind alle Achsen exakt so hoch wie
  die Plotfläche.
- **Alle y-Achsen bekommen dieselbe Anzahl Teilungen** (`axisytick` aus dem
  Template), damit ihre Striche auf gleicher Höhe liegen und die Skalen
  quer lesbar sind. Die Zeitachse nicht — sie wächst mit dem Lauf, und
  erzwungene Teilungen ergäben dort krumme Zahlen.
- **Eine erzwungene Teilung ergibt krumme Werte, und pyqtgraph beschriftet
  sie falsch.** Die Zahl der Nachkommastellen kommt dort aus
  `ceil(-log10(spacing))` — richtig, solange der Schritt rund ist. Gemessen
  an einem echten Plot: µ lief von −0,1 bis 0,5, fünf Teilungen legten die
  Striche auf 0 / 0,12 / 0,24 / 0,36 / 0,48, und beschriftet wurden sie mit
  **0 / 0,1 / 0,2 / 0,4 / 0,5**. Die „fehlende" 0,3 ist 0,36 aufgerundet, und
  ein Wert von 0,10 sitzt sichtbar *unter* der Linie, die 0,1 zu sein
  behauptet. Die Kurve war richtig, die Beschriftung nicht.

  `HonestTicksAxis.tickStrings` zählt die Stellen deshalb aus den Zahlen
  selbst: so wenige wie möglich, aber keine Beschriftung weiter als ein
  Hundertstel des Schritts von ihrem eigenen Strich entfernt. Runde Schritte
  bleiben rund (0 / 400 / 800), 0,12 wird 0,12, und ein Schritt, der sich gar
  nicht schreiben lässt (Zeitachse in Dritteln), wird so weit gerundet, dass
  er eindeutig bleibt.

  **Nachgerechnet aus dem Bildschirmfoto des Anwenders**: Teilstriche bei
  y = 149,5 / 391,5 / 633,5 / 875,5 / 1117,5, gleichabständig und oben wie
  unten eingerückt; aus der Nachbarachse (θ_L, 0…50) ergibt sich die
  Plotfläche 109,5…1318,5 px, und der Bereich [−0,1, 0,5] sagt genau diese
  fünf Positionen voraus — auf ein halbes Pixel.

  **Warum die Achse bei −0,1 begann, war keine Abweichung.**
  `auto_limits` folgt `calculateYLimits` wörtlich: ein negativer Messwert
  zieht die Untergrenze auf `-ceil(|min|/scale)*scale` mit der Dekade der
  Obergrenze. Ein einziger Schritt knapp unter null kostet damit eine ganze
  Dekade Achse. Das ist die Quelle, nicht die Portierung.

  **Seit 17.11.2026 eine bewusste Abweichung, nur in der Anzeige:
  `aligned_limits`** (in `db/plots.py`, `auto_limits` bleibt unverändert und
  getestet). Zweiter Bildschirmfoto-Befund des Anwenders: die Teilstriche von
  µ lagen 40 px versetzt zu allen anderen Achsen. **Ursache:**
  `setTickSpacing` legt die Striche auf Vielfache des Schritts, nicht ab der
  Untergrenze — bei [−0,1; 0,5] und fünf Teilungen auf 0 / 0,12 / … / 0,48,
  und auf −0,1 keiner. Jetzt wird der Schritt aus runden Werten gewählt
  (`ROUND_STEPS`: 1; 1,2; 1,25; 1,5; 2; 2,5; 3; 4; 5; 6; 8 × 10ⁿ), so klein
  wie möglich, dass ganze Teilungen unter null den tiefsten Wert und die
  übrigen die Obergrenze von `calculateYLimits` erreichen; alle Teilungen
  werden benutzt. µ wird [−0,125; 0,5]. Die Obergrenze kann dabei steigen
  ([−30; 95] → [−30; 120]), nie fallen; ohne negativen Wert ändert sich
  nichts. Ein Test baut einen echten Plot mit N_St und µ und verlangt die
  Striche beider Achsen auf denselben Höhen; mit der alten Rechnung schlägt
  er fehl (Gegenprobe gelaufen). Die Tests stehen in
  `tests/test_axis_alignment.py`, nicht in `test_plots.py` — dort liegen
  laufende Änderungen des Anwenders. In `plot_view.py` geändert: der Import
  und die eine Zeile in `update_data`; von Hand gesetzte Grenzen bleiben, wie
  sie sind.
- **Die Zeitachse endet bei `tend`** (seit 18.11.2026, Wunsch des Anwenders).
  Vorher zog `update_data` sie nach, sobald die Prozesszeit `tend`
  überschritt, und das Max-Feld bedeutete ab dann nichts mehr. Jetzt gilt
  `tend` als Grenze; nur mit „Extend t max with the run"
  (`MultiAxisPlot.set_follow_time`, `FigureWindow.follow_box`) reicht die
  Achse bis zur Prozesszeit. Solange der Haken sitzt, ist das Max-Feld
  gesperrt, und `template.tend` wird **nicht** verändert — Abhaken führt
  genau auf den eingestellten Wert zurück. Der Schalter gehört zum Fenster,
  nicht zur Vorlage: keine neue Spalte in `plot_templateTab`. Tests in
  `tests/test_time_axis.py`; mit dem alten Verhalten schlagen drei fehl.
- **Kein Gitter im Plot** und kein `(×0.001)` über den Achsen
  (`enableAutoSIPrefix(False)`).
- **Kurvenendlabels mit `ignoreBounds=True`**, sonst zieht das Label hinter
  dem letzten Datenpunkt die Achse bei jedem Schritt weiter.
- **Jeder Qt-Stift muss kosmetisch sein.** Ein `QPen` von Hand ist es nicht,
  seine Breite gilt dann in Datenkoordinaten und wird von der
  ViewBox-Transformation skaliert — aus einer 1,5-pt-Linie wird ein 50 px
  breites Band, und jede Kurve sieht aus wie eine Fläche. `pg.mkPen` setzt
  das Flag, ein selbst gebautes `QPen` nicht.
- **Kein `findData` mit einem `IntEnum`.** Qt vergleicht über eine QVariant,
  und die enthält einen `int` — `findData(EndCondition.TIMER)` liefert `-1`,
  wo `findData(7)` die 0 liefert. Jede ID in dieser Anwendung kommt aus einer
  Lookup-Tabelle und hat ein `IntEnum` daneben, die Falle liegt also überall
  eine Zeile entfernt. Dafür gibt es `widgets.select_data()`.
- **Jeder Schreibzugriff der Oberfläche läuft durch `runner.editing()`.**
  Ein Sollwert, der geändert wird, während ein Timer-Tick mitten im Schritt
  steht, ist genau der Fall, für den das Guard-Flag existiert.
- **Die Optik ist eine Textdatei.** `resources/styles/default.qss`; eine
  `style.qss` neben der Datenbank ersetzt sie. Farben, Abstände und Schriften
  ohne Python und ohne Neuübersetzung.
- **Die Anwendung hat ein eigenes Zeichen — und daneben zwei fremde.**
  `resources/icons/` trägt das eigene; es sagt, *was* das Programm ist.
  `resources/logos/` trägt die beiden Marken der HAW Hamburg und ihres Labors
  für Bioprozessautomatisierung; sie sagen, *woher* es kommt, und stehen
  deshalb im Info-Tab unter dem Satz, der die Hochschule nennt, und nicht
  neben dem eigenen Zeichen — nebeneinander läse sich das, als hätte die
  Hochschule das erste gezeichnet.

  **Die MIT-Lizenz überträgt keine Marke.** Das steht in `LICENSE` unter
  „Trademarks", und es steht dort, weil das Repository öffentlich werden
  kann: ein Fork nähme die Logos sonst einfach mit. Ein Fork, der nicht mehr
  die Software der HAW ist, löscht den Ordner — die Zeile im Info-Tab bleibt
  dann leer, und nichts geht kaputt.

  **Ein CMYK-JPEG bringt sein ICC-Profil mit.** Das BPA-Logo war 2,0 MB groß,
  davon 1,79 MB Farbprofil. Nach `convert("RGB")` steckt es weiter in
  `im.info` und landet wieder in der Ausgabedatei — ein 137 × 128 großes PNG
  wog damit 1354 KB. Verworfen sind es 18 KB. Qt zeichnet CMYK ohnehin nicht
  zuverlässig, die Umwandlung ist also nicht nur eine Größenfrage. Dieselbe
  Falle beim HAW-Logo: 557 KB Profil in einer 783-KB-Datei, das fertige PNG
  wiegt 15 KB. `test_no_logo_carries_a_colour_profile` prüft es jetzt für
  beide.

  **Ein Logo misst sich in Gerätepixeln, nicht in denen des Layouts.** Die
  Spalte im Info-Tab ist 128 *logische* Pixel breit, auf einem Retina-Schirm
  also 256 echte. Ein Pixmap, dem sein `devicePixelRatio` nicht gesagt wird,
  wird beim Zeichnen auf diese Breite gezogen — von Qt, stumm, unabhängig
  davon wie groß die Datei ist. **Das** war die Unschärfe des HAW-Logos, und
  die frühere Notiz hier („nie hochskalieren, die Quelle hat nur 274 × 77")
  benannte die falsche Hälfte: hochskaliert wurde nicht beim Laden, sondern
  beim Zeichnen. `scaled_mark(pixmap, column, ratio)` skaliert auf
  `column × ratio` und setzt das Verhältnis; die Obergrenze bleibt, was die
  Datei hergibt — eine zu kleine Quelle wird kleiner gezeichnet, nicht
  weicher. Die Quelle ist inzwischen die offizielle Marke in 1606 × 591,
  abgelegt mit 512 px Breite.

  **Die Funktion steht außerhalb des Fensters, weil `QLabel.pixmap()` lügt.**
  Es gibt eine geräteunabhängige Kopie zurück: für genau das Pixmap, das
  256 px breit mit Verhältnis 2 hineingegeben wurde, meldet es 128 und 1.
  Ein Test über das Label hätte die Regression nie gesehen — vor dem Label
  ist die einzige Stelle, an der sie sichtbar ist. Quelle ist `logo.png` (1024², transparent),
  daneben die Kantenlängen 32–512, `icon.ico` und `icon.icns`. Zu erreichen
  über `resources.app_icon_path(size)` und `platform_icon_path()`; gesetzt
  wird es einmal auf der `QApplication`, alle Fenster erben es. Beide
  PyInstaller-Spezifikationen stempeln es über `specs.icon_file()`.
- **Plugins brauchen einen Eintrag in `build/specs.py`.** Die Registry
  findet sie über `pkgutil.iter_modules`, also importiert sie niemand beim
  Namen und PyInstallers Analyse sieht sie nicht. Fehlt einer, startet die
  gebaute Anwendung **ohne Fehlermeldung** mit leerer Organismusliste.
  `tests/test_packaging.py` vergleicht die Liste gegen `discover_organisms()`.
- **Ressourcen über `resources.resource_root()`**, nie über
  `Path(__file__).parent` — im gepackten Zustand liegen sie unter
  `sys._MEIPASS`.
- **Die mitgelieferte Vorlage wird nie beschrieben.** `default_database()`
  legt beim ersten Start eine Kopie im Benutzerverzeichnis an — über die
  sqlite3-Backup-API, damit ein etwaiges WAL mitkommt. Im PyInstaller-Bundle
  ist die Vorlage schreibgeschützt.
- **Die beiden Organismen sind nicht vereinheitlicht.** Pichias MATLAB-Datei
  ist eine spätere Revision mit anderen Reglerabgriffen, D-Anteil auf der
  Messgröße und Anti-Windup. Jede Datei ist die Referenz für ihren Organismus.
- **Referenzvergleiche brauchen ein Fenster, keine globale Toleranz.** Der
  pH-Regler hat ein hartes Totband (`|pHw - pHL| < 0.1`), und der Prozess
  sitzt praktisch darauf: in 19 % aller Schritte liegt MATLAB näher als 1e-3
  an der Schaltschwelle. Bei Schritt 785 entscheidet eine pH-Differenz von
  1,0e-04 über die Laugenpumpe, und 1016 von 2983 Schritten fallen danach
  unterschiedlich aus. Bit-genaue Langzeitübereinstimmung ist hier **prinzipiell**
  unmöglich — kein Toleranzwert kann gleichzeitig aussagekräftig und
  erfüllbar sein. Deshalb: scharfes Fenster vor dem ersten Umschalten, danach
  nichts. Die Toleranzen in `test_organisms.py` sind gemessen, nicht geraten.

### Phase 8: Dokumente, je eines pro Frage (seit 3.0.1 sechs)

`docs/` beantwortet fünf Fragen und keine zweimal. Ein Wegweiser
(`docs/README.md`) sagt, welche welche ist.

**Die Dokumentation ist englisch, diese Datei nicht.** Der Studiengang wird auf
Englisch gehalten; ein Handbuch, das die Hälfte der Leser nicht lesen kann, ist
keines. Übersetzt wurde an Ort und Stelle, mit englischen Dateinamen — zwei
Sprachfassungen nebeneinander laufen nach der dritten Änderung auseinander, und
dann weiß niemand, welche gilt. `CLAUDE.md` bleibt deutsch: sie ist die
Arbeitsdatei dieses Projekts und keine Abgabe. `docs/README.md` und
`docs/development.md` sagen beide, dass sie es ist.

| Datei | Frage |
|---|---|
| `manual.md` | Wie bediene ich das? |
| `installation.md` | Wie installiere und verteile ich das? |
| `architecture.md` | Wie ist das gebaut? |
| `development.md` | Wie entwickle ich es weiter? |
| `verification_escherichia_coli.md` | Stimmen die Zahlen? (mit gemessenem Protokoll je abgeschlossener Version) |
| `changes_from_matlab.md` | Was ist anders als in MATLAB, und warum? |

- **Diese Datei bleibt das Warum.** `architecture.md` ist die Landkarte und
  verweist hierher, statt die Begründungen zu wiederholen — zwei Texte über
  dieselbe Sache laufen nach der dritten Änderung auseinander, und dann weiß
  niemand mehr, welcher gilt.
- **Nichts wird behauptet, was nicht nachschlagbar ist.** Die
  Parameterbeschreibungen im Handbuch kommen aus `default_modelTab`, nicht aus
  dem Gedächtnis, und alle 34 dort genannten Parameternamen sind maschinell
  gegen `parameterTab` und `variableTab` geprüft worden. Ein Treffer kam
  zurück und hat einen Absatz korrigiert: `xO2` und `xCO2` haben in
  `variableTab` **gar keine Zeile** — die frühere Formulierung „die Datenbank
  ordnet sie keinem Organismus zu" war zu freundlich.
  Ebenso nachgemessen: die Schrittweite ist 2 s aus `deltatsec` und nicht die
  18 s aus `DEFAULT_DT` — `gui/app.py` überschreibt sie beim Öffnen.
- **`development.md` enthält den Startprompt für eine Version 4.** Er
  ist nicht Beiwerk, sondern der Kern des Dokuments: er nennt die sieben
  Regeln, deren Verletzung hier schon Schaden angerichtet hat, und verlangt
  Messungen statt Behauptungen. Die Zielgruppe ist eine Masterstudentin der
  Pharmazeutischen Biotechnologie, keine Informatikerin — Git und virtuelle
  Umgebungen werden so weit erklärt, wie man sie braucht, und nicht weiter.
- **Der Abschnitt „Wie Sie eine Änderung absichern" ist der wichtigste.** Er
  sagt, was die Anwendung selbst prüfen kann — ob sie dasselbe rechnet wie
  gestern — und was nicht: ob das Modell die Biologie richtig beschreibt.

### Arbeitsweise

Eine Konversation pro Phase. Zu Beginn: Phase nennen, `CLAUDE.md` ist der
Einstieg. Am Ende jeder Phase: diese Datei aktualisieren (Stand, neue
Konventionen), committen, kurze Zusammenfassung.

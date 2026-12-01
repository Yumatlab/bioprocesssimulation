"""The Control App (plan section 5).

Five tabs, as the original has them: Control Options, Variable Pool, Process
Manager, Log and Information. The layout follows the screenshot on page 54 of
the thesis.

Two rules the window keeps to:

  * Every write into the simulation state goes through the runner's guard.
    A setpoint changed while a timer tick is halfway through a step is what
    the guard exists for.
  * The window reads the state, it never computes. Everything shown comes out
    of v and p; nothing is derived here.
"""

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QGuiApplication, QPalette, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ...control import PhaseStatus
from ...core import data_budget
from ...core.run_state import snapshot
from ...core.simulation_runner import SimulationRunner
from ...db import load_project_log, save_project_with_backup
from ...db.models import ProjectSetup
from ...resources import app_icon_path
from ..settings import load_settings
from ..values import format_value, mode_table
from ..widgets import CONTROL_PANELS, ControllerView, ControlPanel, PhaseGrid, StatusLamp
from ..widgets.detachable_tabs import DetachableTabs
from ..widgets.log_view import OPERATION_EVENT, PARAMETER_EVENT, LogView
from ..widgets.pcs_view import PcsView
from ..widgets.variable_pool import VariablePool

#: Provenance and licence. The middle paragraph is the one the original's
#: Information tab carries, kept verbatim — it is the licence of the MATLAB
#: application, and the attribution it asks for has to travel with every copy.
#: What it never said is which licence *this* port is under, which left the
#: question open in the one place someone would look it up.
ABOUT_TEXT = """
<p><b>Author:</b> Philipp Yuma Iff. MATLAB application 18.07.2025,
Python port 2026.</p>

<p>The Python port is licensed under the <b>MIT License</b>; the full text and
the attribution below travel with it in the LICENSE file.</p>

<p>It is a port of the Biofermentation Simulation MATLAB App Designer
application, which is licensed under the
<a href="http://creativecommons.org/licenses/by/4.0/">Creative Commons
Attribution 4.0 International License</a>. To view a copy of this license,
visit http://creativecommons.org/licenses/by/4.0/ or send a letter to
Creative Commons, PO Box 1866, Mountain View, CA 94042, USA.</p>

<p>That application continues the work of the previous developer of this
software, <b>Lena Sophia Kaletsch</b>, who developed Version 1.3 of the
Biofermentation Simulation App (01.03.2024). It rests in turn on the BIOSIM
program conceived by Prof. Dr.-Ing. R. Luttmann, and was developed for the
laboratory of Bioprocess Automation at the University of Applied Sciences
Hamburg.</p>

<p style="color:#6a6a6a">A packaged build also contains Qt by way of PySide6,
under the GNU Lesser General Public License v3. The two institutional marks
shown here belong to the HAW Hamburg and are not covered by the MIT licence
of this software.</p>
"""


#: The gap between two panels of Control Options. Where the panels sit is not
#: here — it is a text file the user can edit; see gui/panel_layout.py.
PANEL_SPACING = 6

#: Air above and below the two signal lamps in the menu bar. It makes the bar
#: taller, which is the point: flush against the window frame they read as
#: part of the title bar rather than as part of the application.
LAMP_MARGIN = 7


def scaled_mark(pixmap: QPixmap, column: int, ratio: float) -> QPixmap:
    """A logo at `column` logical pixels, drawn at the screen's resolution.

    `column` is in the pixels a layout counts in; on a Retina screen each one
    is two real pixels, and a pixmap that is not told so is stretched to fill
    them — by Qt, at drawing time, without a warning. That is what made the
    HAW mark look smeared, and it had nothing to do with the size of the file.

    **Never scaled up**: the width is capped by what the file itself can fill
    at this ratio, so a source too small for the screen comes out smaller
    rather than soft. A sharp small logo reads as a logo; a blurred large one
    reads as a mistake.

    Kept out of the window because a QLabel hands back a device-independent
    copy of whatever it was given — `label.pixmap()` reports width 128 and
    ratio 1 for the very pixmap that is 256 wide at ratio 2. Before it goes in
    is the only place the difference can be seen.
    """
    ratio = max(1.0, float(ratio or 1.0))
    width = min(column, pixmap.width() / ratio)
    drawn = pixmap.scaledToWidth(round(width * ratio), Qt.TransformationMode.SmoothTransformation)
    drawn.setDevicePixelRatio(ratio)
    return drawn


class ControlWindow(QMainWindow):
    """The running process: setpoints on the left, the run controls on the right."""

    closed = Signal()
    requested_new_project = Signal()
    requested_open_project = Signal()

    def __init__(
        self,
        setup: ProjectSetup,
        runner: SimulationRunner,
        db_path: Path | str,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setup = setup
        self.runner = runner
        self.db_path = Path(db_path)
        self.figure_windows: list = []
        self.data_tables: list = []
        self.tuning_window = None
        # What this installation shows, read once here. A window keeps what it
        # was built with; the dialog says so rather than pretending otherwise.
        self.settings, self._settings_problem = load_settings()
        # What the mode numbers are called. parameter_controlmodesTab is the
        # only place that knows, and both the dialogs and the log need it.
        self.modes = mode_table(setup.p_modes)
        # Set once the closing question has been answered, so the answer is
        # not asked for twice on the way out.
        self._leave_confirmed = False
        # The data limit (core/data_budget.py). What was in memory when the
        # project opened is stored already and counts whole; the warning at
        # 90 % is asked once and, once accepted, not again in this window.
        self._steps_at_open = runner.state.idx + 1
        self._data_warning_accepted = False
        # Boiling, for the log (see _report_boiling).
        self._boiling_steps_seen = int(runner.state.a.get("boiling_steps", 0))
        self._was_boiling = False

        info = setup.info
        # The student view is named in the title because it is the one setting
        # that changes what the window can do. Someone looking at a screenshot
        # of a locked Δt should not have to guess why it is locked.
        title = f"Control App - {info.name} - {info.organism_name} - {info.bioreactor_name}"
        if self.settings.student_view:
            title += " - Student View"
        self.setWindowTitle(title)
        self._open_at_a_sensible_size()

        central = QWidget()
        self.setCentralWidget(central)
        outer = QHBoxLayout(central)

        self._build_menus()

        # Any tab can be taken out into a window of its own (detachable_tabs).
        self.tabs = DetachableTabs(info.name)
        outer.addWidget(self.tabs, 1)
        outer.addWidget(self._build_run_column())

        self.panels: dict[str, ControlPanel] = {}
        # Built either way, added only if the settings show it: the window
        # refreshes them by name, and a tab that exists but is not shown is
        # less trouble than one that does not exist at all.
        self.tabs.addTab(self._build_control_options(), "Control Options")
        # Held on the window, not only in the tab bar: a page that is built
        # and not added has no parent, and Python collecting it would take the
        # log view and the phase grid down with it.
        self.pages = {
            # Right after Control Options (PCS decision 2): the sheet and the
            # panels are two views of the same switches.
            "PCS": self._build_pcs(),
            "Controllers": self._build_controllers(),
            "Variable Pool": self._build_variable_pool(),
            "Process Manager": self._build_process_manager(),
            "Log": self._build_log(),
        }
        for title, page in self.pages.items():
            if self.settings.shows(title):
                self.tabs.addTab(page, title)
        self.information_tab = self._build_information()
        self.tabs.addTab(self.information_tab, "Information")
        self._style_tab_pages()
        # Connected only now: adding a tab fires currentChanged, and refresh
        # reads widgets the later tabs have not built yet.
        self.tabs.currentChanged.connect(lambda _: self.refresh())
        self.tabs.detached_changed.connect(self.refresh)

        runner.block_completed.connect(self.refresh)
        runner.phase_started.connect(self._phase_changed)
        runner.phase_ended.connect(self._phase_changed)
        runner.stopped.connect(self._on_stopped)
        runner.failed.connect(self._on_failed)

        self.load_from_state()
        self.load_log()
        self._report_resumed_state()
        if self._settings_problem:
            self.note(f"Settings not used — {self._settings_problem}", "Error")
        if self._layout_problem:
            # Said here rather than in a box at startup: the tab is drawn
            # either way, and the log is where the session keeps its record.
            self.note(f"Panel layout not used — {self._layout_problem}", "Error")
        if self.pcs_view.layout_problem:
            self.note(f"PCS layout not used — {self.pcs_view.layout_problem}", "Error")

    # ------------------------------------------------------------ build --

    def _open_at_a_sensible_size(self) -> None:
        """Wide enough for the panels, and never wider than the screen.

        1420 x 680 was typed in once and then stopped being true. What the
        Control Options tab needs depends on the layout file and on the
        system's font: measured 936 x 672 here, and half as much again on a
        Windows runner. Opening below that means opening already scrolled.

        So: ask for what the panels want plus the run column, and let the
        screen have the last word — a window larger than the display is the
        one size that helps nobody. Anything still left over scrolls.
        """
        wanted = QSize(1420, 770)
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry().size()
            wanted = wanted.boundedTo(QSize(available.width() - 40, available.height() - 80))
        self.resize(wanted.expandedTo(QSize(900, 560)))

    def _style_tab_pages(self) -> None:
        """Let the stylesheet paint the pages.

        A plain QWidget ignores a background from a style sheet unless it is
        told to draw itself through the style — QFrame and friends do it on
        their own, QWidget does not. The colour stays in default.qss; only the
        permission is given here.
        """
        for index in range(self.tabs.count()):
            page = self.tabs.widget(index)
            page.setObjectName("tabPage")
            page.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            if isinstance(page, QScrollArea):
                self._style_scroll_area(page)
        # The Process Manager is a scroll area with a bar below it, so its
        # scroll area is one level down.
        self._style_scroll_area(self.process_area)

    def _style_scroll_area(self, page: QScrollArea) -> None:
        """Give a tab's scroll area the look of the plain pages."""
        page.setFrameShape(QScrollArea.Shape.NoFrame)
        # The viewport is a widget of its own and paints its palette
        # over the page — that is why the Process Manager stayed
        # grey. Neither a style sheet rule nor a transparent viewport
        # reaches it reliably, so it is pointed at the palette role
        # that is white: Base, the ground of an editable surface.
        # Renaming it is not an option, Qt looks the viewport up by
        # its own object name internally.
        page.setBackgroundRole(QPalette.ColorRole.Base)
        page.viewport().setBackgroundRole(QPalette.ColorRole.Base)
        page.viewport().setAutoFillBackground(True)
        inner = page.widget()
        if inner is not None:
            inner.setObjectName("tabPage")
            inner.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

    def _build_menus(self) -> None:
        """The menu bar of the original: Project, Export, Settings.

        Quick start is gone — it did the same as Start new project (point 2),
        so the submenu it lived in collapsed into one entry.
        """
        bar = self.menuBar()
        # macOS lifts the menu bar out of the window by default, which puts
        # it a screen away from the app it belongs to.
        bar.setNativeMenuBar(False)
        self.actions_by_name: dict[str, QAction] = {}

        def add(menu, text, slot, shortcut: str = "", tip: str = "") -> QAction:
            action = QAction(text, self)
            if shortcut:
                action.setShortcut(shortcut)
            if tip:
                action.setStatusTip(tip)
            action.triggered.connect(slot)
            menu.addAction(action)
            self.actions_by_name[text] = action
            return action

        project = bar.addMenu("Project")
        add(project, "Start new project", self.start_new_project)
        add(project, "Open project", self.open_project)
        project.addSeparator()
        add(project, "Parameters…", self.open_parameters, "Ctrl+P")
        add(project, "Project information", self.show_information)
        project.addSeparator()
        add(project, "Save", lambda: self.save(), "Ctrl+S")
        add(project, "Save and exit", self.save_and_exit)
        add(project, "Exit", self.close, "Ctrl+W")

        # Only templates live in this menu, so it goes with them when the
        # settings switch them off (decision E4).
        if self.settings.process_templates:
            process = bar.addMenu("Process")
            add(
                process,
                "Save process as template…",
                self.save_process_template,
                tip="Store the phases under a name for later projects of this model",
            )
            add(
                process,
                "Load process template…",
                self.load_process_template,
                tip="Add a stored process of this model to the phases",
            )

        export = bar.addMenu("Export")
        add(export, "Open data table", lambda: self.open_data_table(), "Ctrl+T")
        add(export, "Export project…", self.export_project, "Ctrl+E")

        plots = bar.addMenu("Plots")
        add(plots, "Open plot", lambda: self.open_plot(), "Ctrl+G")
        self.template_menu = plots.addMenu("Open plot from template")
        self.template_menu.aboutToShow.connect(self._fill_template_menu)

        settings = bar.addMenu("Settings")
        if self.settings.controller_tuning:
            add(settings, "Tune controllers…", lambda: self.open_tuning())
        add(settings, "Reset controller parameters", self.reset_controller_gains)
        add(settings, "Panel layout…", self.edit_panel_layout)
        add(settings, "PCS layout…", self.edit_pcs_layout)

        # Held on the window: setCornerWidget does not take ownership of a
        # temporary, and the lamps were collected out from under it.
        self.signal_lights = self._build_signal_lights()
        bar.setCornerWidget(self.signal_lights, Qt.Corner.TopRightCorner)

    def _build_signal_lights(self) -> QWidget:
        """The two state lamps, in the empty right half of the menu bar.

        They used to head the run column, which put them below the tab bar
        with a strip of nothing above them — while the menu bar ran the whole
        width of the window with four entries on it. This is the same height
        as the menus and costs no room at all.

        No "Connected" lamp: there is no standing connection to report. The
        database is read once at the start and written once at the end, and a
        lamp that is green for the life of the window says nothing.

        The margins are the whole point of the corner widget being this tall:
        a menu bar sizes itself around its corner widget, so the padding here
        lifts the lamps off the window frame instead of leaving them pressed
        against it.
        """
        strip = QWidget()
        row = QHBoxLayout(strip)
        row.setContentsMargins(0, LAMP_MARGIN, 10, LAMP_MARGIN)
        row.setSpacing(6)
        self.lamps: dict[str, StatusLamp] = {}
        for name in ("Process Running", "Inoculated"):
            row.addWidget(QLabel(name))
            lamp = StatusLamp()
            self.lamps[name] = lamp
            row.addWidget(lamp)
            row.addSpacing(8)
        return strip

    def _fill_template_menu(self) -> None:
        """Filled on opening, as the original's context menu is."""
        from ...db.plots import list_plot_templates

        self.template_menu.clear()
        try:
            templates = list_plot_templates(self.db_path)
        except Exception as error:  # a template table that will not read
            self.template_menu.addAction(f"unavailable: {error}").setEnabled(False)
            return
        for template in templates:
            action = self.template_menu.addAction(template["name"] or "unnamed")
            action.setToolTip(template.get("description") or "")
            action.triggered.connect(
                lambda _=False, tid=template["templateID"]: self.open_plot(tid)
            )

    def _build_control_options(self) -> QWidget:
        """The controller panels, arranged the way the layout file says.

        In a scroll area, like the Process Manager, and for the same reason:
        **the window has to be able to be narrower than its contents.** What
        the panels need is not a fixed number — it is however wide the
        system's font draws five panels side by side, and that is a different
        number on every platform. Measured: 1174 px here against 1538 on a
        Windows runner, where the screen this is meant for is 1440. Without
        the scroll area the window simply cannot be made to fit, and a
        minimum width nobody can satisfy is worse than a scrollbar nobody
        needs.

        It also keeps the arrangement a matter of taste. The layout file may
        put all five panels on one row; whether that fits is then the screen's
        question, not the application's.
        """
        from ..panel_layout import load_layout

        page = QWidget()
        layout = QGridLayout(page)
        layout.setSpacing(PANEL_SPACING)
        reservoirs = int(self.setup.info.reservoirs or 1)
        specs = {spec.title: spec for spec in CONTROL_PANELS}
        layout_file, self._layout_problem = load_layout(list(specs))
        self.placements = layout_file.places

        for title, place in self.placements.items():
            panel = ControlPanel(
                specs[title],
                reservoirs=reservoirs,
                mode_selector=layout_file.selector_for(title),
            )
            panel.setObjectName("controlPanel")
            panel.parameter_changed.connect(self._panel_changed)
            panel.parameters_requested.connect(self.open_controller_parameters)
            self.panels[title] = panel
            # No alignment: every panel fills its cell, and the stretch above
            # its button turns the slack into one gap at the foot of the
            # panel instead of an empty strip under the whole tab.
            layout.addWidget(panel, place.row, place.column, place.row_span, place.column_span)

        self._size_panel_grid(layout)

        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(page)
        self.control_options = page
        return area

    def _size_panel_grid(self, layout) -> None:
        """Equal columns, equal rows — whatever the arrangement turns out to be.

        A panel covering two cells needs half of what it asks for out of each,
        and two panels sharing a column only come out equal if they are given
        the same minimum: stretch alone shares out the slack, and the taller
        one would keep its head start at every window size.
        """
        columns = max(p.column + p.column_span for p in self.placements.values())
        rows = max(p.row + p.row_span for p in self.placements.values())

        width = max(
            self.panels[title].content_width() // place.column_span
            for title, place in self.placements.items()
        )
        for column in range(columns):
            layout.setColumnMinimumWidth(column, width)
            layout.setColumnStretch(column, 1)

        height = max(
            self.panels[title].minimumSizeHint().height() // place.row_span
            for title, place in self.placements.items()
        )
        for row in range(rows):
            layout.setRowMinimumHeight(row, height)
            layout.setRowStretch(row, 1)

    def _build_run_column(self) -> QWidget:
        column = QWidget()
        column.setFixedWidth(210)
        layout = QVBoxLayout(column)

        time_row = QHBoxLayout()
        time_row.addWidget(QLabel("Process Time [h]"))
        self.time_label = QLabel("0.000")
        self.time_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        time_row.addWidget(self.time_label)
        layout.addLayout(time_row)
        layout.addSpacing(10)

        self.run_button = QPushButton("Run")
        self.run_button.setObjectName("runButton")
        self.run_button.setMinimumHeight(44)
        font = self.run_button.font()
        font.setPointSize(font.pointSize() + 4)
        self.run_button.setFont(font)
        self.run_button.clicked.connect(lambda: self.toggle_run())
        layout.addWidget(self.run_button)

        self.inoculate_button = QPushButton("Inoculate")
        self.inoculate_button.setCheckable(True)
        self.inoculate_button.clicked.connect(lambda: self.inoculate())
        layout.addWidget(self.inoculate_button)

        self.parameters_button = QPushButton("Parameters…")
        self.parameters_button.setToolTip(
            "All parameters of the project. Before the first step everything "
            "is editable, afterwards only what the model re-reads each cycle."
        )
        self.parameters_button.clicked.connect(lambda: self.open_parameters())
        layout.addWidget(self.parameters_button)
        layout.addSpacing(20)

        form = QFormLayout()
        self.dt_box = QSpinBox()
        self.dt_box.setRange(1, 3600)
        self.dt_box.setValue(int(self.runner.state.p.get("deltatsec", 2) or 2))
        self.dt_box.valueChanged.connect(self._set_dt)
        form.addRow("Δt [s]", self.dt_box)

        self.speed_box = QSpinBox()
        self.speed_box.setRange(1, 1000)
        self.speed_box.setValue(self.runner.speedfactor)
        self.speed_box.valueChanged.connect(self.runner.set_speedfactor)
        if self.settings.student_view:
            # Shown but locked: the step width decides what the numbers mean,
            # and a room that ran at one Δt can compare its results. The speed
            # factor is not shown at all — it changes nothing about the result
            # and everything about how long one waits for it.
            self.dt_box.setReadOnly(True)
            self.dt_box.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
            self.dt_box.setToolTip("Fixed for this installation — see Settings")
        else:
            form.addRow("Speed factor [x]", self.speed_box)
        layout.addLayout(form)

        layout.addStretch()
        self.plot_button = QPushButton("Open Plot")
        # clicked(bool) would arrive as template_id; the same trap as
        # QAction.triggered(bool) in the menus below.
        self.plot_button.clicked.connect(lambda: self.open_plot())
        layout.addWidget(self.plot_button)

        self.save_button = QPushButton("Save")
        self.save_button.clicked.connect(lambda: self.save())
        layout.addWidget(self.save_button)
        self.exit_button = QPushButton("Exit")
        self.exit_button.clicked.connect(lambda: self.close())
        layout.addWidget(self.exit_button)
        return column

    def _build_pcs(self) -> QWidget:
        """The plant as a flow sheet (PCS plan). Read only until phase 4."""
        # The organism's reservoirs, not the project's: a Pichia project
        # saved with one reservoir still computes FR2 and VR2.
        organism = self.runner.organism.metadata
        # Units from every row of variableTab, not only the visible ones: the
        # harvest flow FH is not shown in the Variable Pool, and its reading
        # on the sheet stood there as a bare number.
        units = [
            {"name": name, "unit": unit} for name, unit in self.setup.lookups.variable_units.items()
        ]
        self.pcs_view = PcsView(organism.n_reservoirs, units, organism=organism.name)
        self.pcs_view.parameter_changed.connect(self._pcs_changed)
        return self.pcs_view

    def _build_controllers(self) -> QWidget:
        """What every loop is doing — the tab the control panels lead to.

        The loops come from the organism, not from here: which signals a
        controller taps is the model's business, and a model that does not
        describe them gets an empty tab rather than a wrong one.
        """
        self.controller_view = ControllerView(
            getattr(self.runner.organism, "control_loops", ()),
            self.setup.info.reservoirs or 1,
        )
        self.controller_view.tune_requested.connect(lambda name: self.open_tuning(name))
        self.controller_view.set_tuning_offered(self.settings.controller_tuning)
        return self.controller_view

    def _build_variable_pool(self) -> QWidget:
        self.variable_pool = VariablePool(
            self.setup.lookups.variable, self.setup.info.reservoirs or 1
        )
        return self.variable_pool

    def _build_process_manager(self) -> QWidget:
        area = QScrollArea()
        area.setWidgetResizable(True)
        self.phase_grid = PhaseGrid()
        self.phase_grid.force_start_requested.connect(self.force_start)
        self.phase_grid.delete_requested.connect(self.delete_phase)
        self.phase_grid.edit_requested.connect(self.edit_phase)
        self.phase_grid.add_requested.connect(self.add_phase)
        self.phase_grid.save_template_requested.connect(self.save_process_template)
        self.phase_grid.load_template_requested.connect(self.load_process_template)
        self.phase_grid.set_templates_offered(self.settings.process_templates)
        area.setWidget(self.phase_grid)
        # Held for _style_tab_pages: the page is no longer the scroll area
        # itself, and the viewport needs its background all the same.
        self.process_area = area

        # The phase row scrolls; the bar with Save and Load sits below it at
        # the bottom right and stays in view.
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(area, 1)
        column.addWidget(self.phase_grid.template_bar)
        return page

    def _build_log(self) -> QWidget:
        self.log_view = LogView()
        return self.log_view

    def _build_information(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        box = QGroupBox("Project")
        form = QFormLayout(box)
        info = self.setup.info
        for label, value in (
            ("Name", info.name),
            ("Description", info.description),
            ("Author", info.author),
            ("Created on", info.created_on),
            ("Last used", info.recent_use),
            ("Organism", info.organism_name),
            ("Bioreactor", info.bioreactor_name),
            ("Reservoirs", info.reservoirs),
            ("Parameters", len(self.setup.p)),
            ("Phases", len(self.setup.phases)),
        ):
            form.addRow(f"{label}:", QLabel(str(value if value not in (None, "") else "-")))

        # Side by side, not stacked: the project form is ten short rows and
        # the about text is a column of prose. Under one another they left a
        # band of nothing down the right of the tab.
        row = QHBoxLayout()
        row.setSpacing(PANEL_SPACING * 2)
        row.addWidget(box, 2)
        row.addWidget(self._about_box(), 3)
        layout.addLayout(row)
        layout.addStretch()
        return page

    def _about_box(self) -> QGroupBox:
        """Provenance and licence, as the original's Information tab has them.

        The application's own mark sits at the left of the text; the two
        institutional logos stand at the foot, apart from it and from each
        other. Which is the point: `app_icon_path()` says what this program
        is, the two below say where it comes from, and running them together
        would suggest the university drew the first one.
        """
        from .starting_screen import VERSION

        box = QGroupBox("About")
        outer = QHBoxLayout(box)

        # The left column: this application's own mark, and beneath it the two
        # marks of the institution it was written in. Beneath, not beside —
        # side by side they would read as one set, and the university did not
        # draw the first one.
        column = QVBoxLayout()
        column.setSpacing(14)
        mark = QLabel()
        mark.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        icon = app_icon_path(128)
        if icon.is_file():
            mark.setPixmap(QPixmap(str(icon)))
        column.addWidget(mark, 0, Qt.AlignmentFlag.AlignHCenter)
        column.addWidget(self._institutional_marks(), 0)
        column.addStretch(1)
        outer.addLayout(column, 0)

        layout = QVBoxLayout()
        outer.addLayout(layout, 1)

        heading = QLabel(
            f"<b>Biofermentation Simulation</b><br>Version {VERSION} "
            "(Python port of the MATLAB App Designer application 2.x)"
        )
        heading.setTextFormat(Qt.TextFormat.RichText)
        # **Without this the whole window cannot be made narrow.** A QLabel
        # that does not wrap reports its full line as its minimum, and this
        # one is the longest line in the application: 541 px here, more in a
        # wider font. It travelled up through the About box, the Information
        # tab and the tab widget into the window's own minimum — measured
        # 1716 px on a Windows runner against a 1440 px screen.
        heading.setWordWrap(True)
        layout.addWidget(heading)

        body = QLabel(ABOUT_TEXT)
        body.setTextFormat(Qt.TextFormat.RichText)
        body.setWordWrap(True)
        body.setOpenExternalLinks(True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        layout.addWidget(body)
        layout.addStretch(1)
        return box

    #: How wide the left column of the About box is — the width of the
    #: application mark, which the institutional logos below it match.
    MARK_COLUMN = 128

    def _institutional_marks(self) -> QWidget:
        """Where this software comes from: the HAW Hamburg and the BPA lab.

        **A logo is measured in device pixels, not in the ones it is laid out
        in.** `MARK_COLUMN` is 128 *logical* pixels, and on a Retina screen
        those are 256 real ones: a pixmap scaled to 128 was being stretched to
        twice its size at drawing time, by Qt, silently. That — not the size
        of the file — is what made the HAW mark look smeared, and the earlier
        note here blamed the wrong half of it.

        So each mark is scaled to `width x ratio` and then told its ratio;
        Qt lays it out at `width` and draws it at full resolution.

        **Still never scaled up.** The cap is what the file itself holds, so a
        source too small for this screen comes out smaller rather than soft. A
        sharp small logo reads as a logo; a blurred large one reads as a
        mistake.

        A missing file leaves an empty column rather than a broken image —
        these are the one resource here that a fork is expected to delete.
        """
        from ...resources import institutional_logos

        strip = QWidget()
        column = QVBoxLayout(strip)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        ratio = max(1.0, float(self.devicePixelRatioF() or 1.0))
        for path in institutional_logos():
            pixmap = QPixmap(str(path))
            if pixmap.isNull():
                continue
            label = QLabel()
            label.setPixmap(scaled_mark(pixmap, self.MARK_COLUMN, ratio))
            label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            column.addWidget(label, 0, Qt.AlignmentFlag.AlignHCenter)
        return strip

    # ------------------------------------------------------------ state --

    def load_log(self) -> None:
        """Put the stored log back, so a reopened project keeps its history.

        A log that cannot be read back is only half a log — the phase
        transitions and parameter changes of the run so far are exactly what
        someone reopening a project wants to see.
        """
        try:
            rows = load_project_log(self.db_path, self.setup.info.projectID)
        except Exception as error:  # a logTab that will not read
            self.note(f"Log could not be loaded: {error}", "Error")
            return
        if rows:
            self.log_view.load(rows)

    def _report_resumed_state(self) -> None:
        """Say what a resumed run could not bring back with it.

        `load_project_state` works this out and then says nothing — the window
        is where a session keeps its record, and for two years this was
        recorded into a field that nothing read.

        It matters because of what is in the list. `variable_handlingTab`
        assigns neither organism the offgas fractions, so `xO2` and `xCO2`
        never reach the database; a continued run restarts them at the
        composition of air. They are ODE states. A run that quietly resets an
        ODE state is a run whose numbers nobody can account for afterwards,
        and the one place that knows has to say so.
        """
        state = self.runner.state
        if state.idx == 0:
            return  # nothing was resumed; there is nothing to report
        if not state.a.get("restored_state", False):
            # F-12: saved before 3.1.0, or the stored series end at another
            # step than the saved state. Same words as the run is in.
            self.note(
                f"Resumed at step {state.idx} without the controller states of that step "
                "(saved before version 3.1.0): every controller starts from zero",
                "Error",
            )
        restarted = list(state.a.get("restarted_variables") or ())
        if restarted:
            self.note(
                f"Resumed at step {state.idx}: {', '.join(restarted)} are not stored for "
                "this organism and restart from their initial values",
                "Error",
            )
        skipped = list(state.a.get("skipped_variables") or ())
        if skipped:
            # The other direction, and harmless: the table is wider than the
            # model, and those columns come back empty.
            self.note(
                f"Stored series this organism does not compute, left aside: {', '.join(skipped)}",
                "Project",
            )

    def load_panels(self) -> None:
        """Re-read every panel from p: modes, setpoints, switches, reservoir.

        Called whenever something other than the panel itself has written into
        the parameter set — a dialog, or a phase. `refresh()` deliberately
        does not do this: it runs after every block, and re-reading a spin box
        the operator is typing into would take the half-typed number away.
        """
        p = self.runner.state.p
        for panel in self.panels.values():
            panel.load(p)
        # The flow sheet shows the same switches, and who owns them depends on
        # the modes — so it is re-read at the same moments as the panels.
        self.pcs_view.load(self.runner.state)

    def load_from_state(self) -> None:
        self.load_panels()
        self.refresh_phases()
        self.refresh()

    def refresh(self, *_) -> None:
        """Everything the running simulation changes. One place, one moment."""
        self._drain_phase_log()
        # First, so that what is drawn below already shows a paused run.
        self._check_data_limit()
        self._report_boiling()
        state = self.runner.state
        index = state.idx
        self.time_label.setText(f"{float(state.v.t[index]):.3f}")
        self.lamps["Process Running"].set_on(self.runner.running)
        self.pcs_view.set_running(self.runner.running)
        self.phase_grid.set_editable(not self.runner.running)
        self.lamps["Inoculated"].set_on(bool(state.a.get("inoc_occ", 0)))
        self.run_button.setText("Pause" if self.runner.running else "Run")
        self._update_inoculate_button()

        for panel in self.panels.values():
            panel.update_actuals(state.v, index)

        # Redrawn is what the operator sees: the front tab, as the original's
        # timerFcn does, and every tab that is out in a window of its own.
        visible = self.tabs.visible_pages()
        for view in (self.variable_pool, self.controller_view, self.pcs_view):
            if view in visible:
                view.refresh(state)

        for table in list(self.data_tables):
            table.refresh()

    def refresh_phases(self) -> None:
        # A phase changed under a running automaton would take effect halfway
        # through a block; the process is paused for that, not guarded.
        self.phase_grid.set_editable(not self.runner.running)
        self.phase_grid.rebuild(
            self.setup.phases,
            {row["process_typeID"]: row["type"] for row in self.setup.lookups.process_type},
            {row["process_statusID"]: row["status"] for row in self.setup.lookups.process_status},
            {row["variableID"]: row for row in self.setup.lookups.process_variable},
            {
                row["process_operatorID"]: row["condition"]
                for row in self.setup.lookups.process_operator
            },
        )

    # ---------------------------------------------------------- actions --

    def _set_parameter(self, name: str, value: float) -> None:
        """Every write goes through the guard, so no tick sees it half done.

        Typed as a parameter change, like the dialog path. It used to take the
        default type and land under "Process", so "Include parameter updates"
        could not hide a setpoint someone had turned on a panel — the one kind
        of parameter change that happens most often.
        """
        with self.runner.editing() as state:
            old = state.p.get(name)
            state.p[name] = value
            self.note(
                f"Parameter {name} changed from {self._named(name, old)}"
                f" to {self._named(name, value)}",
                PARAMETER_EVENT,
            )

    def _panel_changed(self, name: str, value: float) -> None:
        """A panel wrote: the flow sheet follows.

        Only the sheet is loaded again, not the panels. Re-reading a panel
        after its own change would touch the field somebody is typing into —
        the very thing refresh() avoids.
        """
        self._set_parameter(name, value)
        self.pcs_view.load(self.runner.state)

    def _pcs_changed(self, name: str, value: float) -> None:
        """An element on the flow sheet was clicked: the panels follow.

        load_panels() also loads the sheet again, which is wanted: the feed
        pumps share f_feed, and a mode decides who owns what.
        """
        self._set_parameter(name, value)
        self.load_panels()

    def _set_dt(self, seconds: int) -> None:
        with self.runner.editing() as state:
            state.p["deltatsec"] = float(seconds)
            state.dt = seconds / 3600
        # Only as the settings ask. Tied, the pace follows the step width so
        # that a speed factor of 1 stays real time; untied the operator set it
        # themselves and a change to Δt must not overwrite it.
        self.runner.set_interval(self.settings.interval_ms(seconds))
        self.note(
            f"Δt set to {seconds} s, refresh every {self.runner.interval_ms} ms",
            OPERATION_EVENT,
        )

    def toggle_run(self) -> None:
        if self.runner.running:
            self.runner.pause()
            self.note("Process paused", OPERATION_EVENT)
        else:
            if not self._may_run():
                return
            self.runner.start()
            self.note("Process started", OPERATION_EVENT)
        self.refresh()
        self.refresh_phases()

    # ------------------------------------------------------- data limit --

    def stored_values(self) -> int:
        """The values this project will hold once the run is saved.

        Counted with the stored resolution this window was opened with; the
        closing dialog may still choose another.
        """
        state = self.runner.state
        series = sum(1 for name in self.setup.lookups.stored_variables if name in state.v)
        return data_budget.stored_values(
            self._steps_at_open, state.idx + 1, self.settings.storage_interval, series
        )

    def data_share(self) -> float:
        return data_budget.share_of_limit(self.stored_values(), data_budget.MAX_STORED_VALUES)

    def _report_boiling(self) -> None:
        """One log line when the liquid reaches 100 °C, as the original wrote.

        The model holds the temperature at 100 °C and counts the steps it did
        (F-35 in FEHLER.md). A block in which the count grew is a block in
        which it boiled; the line is written at the first such block and
        again only after a block without.
        """
        steps = int(self.runner.state.a.get("boiling_steps", 0))
        boiling = steps > self._boiling_steps_seen
        if boiling and not self._was_boiling:
            self.note("Temperature >100 °C was reached; the liquid is held at 100 °C", "Process")
        self._was_boiling = boiling
        self._boiling_steps_seen = steps

    def _check_data_limit(self) -> None:
        """After every block: pause at 90 % and ask, stop at 99 %."""
        if not self.runner.running:
            return
        share = self.data_share()
        if share >= data_budget.STOP_SHARE:
            self.runner.pause()
            self._data_limit_reached(share)
        elif share >= data_budget.WARN_SHARE and not self._data_warning_accepted:
            self.runner.pause()
            if self._data_warning(share):
                self.runner.start()

    def _may_run(self) -> bool:
        """Run pressed: refused at 99 %, asked at 90 % unless asked before."""
        share = self.data_share()
        if share >= data_budget.STOP_SHARE:
            self._data_limit_reached(share)
            return False
        if share >= data_budget.WARN_SHARE and not self._data_warning_accepted:
            return self._data_warning(share)
        return True

    def _data_warning(self, share: float) -> bool:
        values = self.stored_values()
        self.note(
            f"Process paused at {share:.0%} of the data limit"
            f" ({values:,} of {data_budget.MAX_STORED_VALUES:,} values)"
        )
        self._data_warning_accepted = self._ask_past_data_warning(values, share)
        if self._data_warning_accepted:
            limit = f"{data_budget.STOP_SHARE:.0%}"
            self.note(f"Data limit warning confirmed, running on up to {limit}")
        return self._data_warning_accepted

    def _data_limit_reached(self, share: float) -> None:
        values = self.stored_values()
        self.note(
            f"Process stopped at {share:.0%} of the data limit"
            f" ({values:,} of {data_budget.MAX_STORED_VALUES:,} values)",
            "Error",
        )
        self._tell_data_limit_reached(values, share)

    def _ask_past_data_warning(self, values: int, share: float) -> bool:
        """The question at 90 %. True: carry on up to 99 %."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Data limit")
        box.setText(f"<b>This run has reached {share:.0%} of the data a project can hold.</b>")
        box.setInformativeText(
            f"Once saved, the project will hold about {values / 1e6:.2f} million values; "
            f"the limit is {data_budget.MAX_STORED_VALUES / 1e6:.0f} million. Beyond it, "
            "reopening the project needs more memory than a laptop can be counted on to "
            "give (about 1.5 GB at the limit).<br><br>"
            "<b>Save the project now.</b> You can let the run carry on up to "
            f"{data_budget.STOP_SHARE:.0%}; there it stops for good."
        )
        go_on = box.addButton(
            f"Continue to {data_budget.STOP_SHARE:.0%}", QMessageBox.ButtonRole.AcceptRole
        )
        stay = box.addButton("Stay paused", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(stay)
        box.exec()
        return box.clickedButton() is go_on

    def _tell_data_limit_reached(self, values: int, share: float) -> None:
        """The message at 99 %: the run does not start again."""
        QMessageBox.warning(
            self,
            "Data limit",
            f"<b>The run has reached {share:.0%} of the data a project can hold and is "
            "stopped.</b><p>Once saved, the project will hold about "
            f"{values / 1e6:.2f} million values of "
            f"{data_budget.MAX_STORED_VALUES / 1e6:.0f} million. Save it now.</p>"
            "<p>A coarser stored resolution (Settings → Stored resolution) lets the next "
            "project run longer on the same number of values.</p>",
        )

    def _update_inoculate_button(self) -> None:
        """Toggle before the run, one shot during it, dead afterwards.

        The model reads two flags. f_InocStart is the setting the initial
        values are built from — inoculated at t = 0 or not. f_Inoc is the
        event: the step that sees it replaces cXL once and lets the growth
        terms out of the gate. Before the first step the button writes both,
        afterwards only the event.
        """
        state = self.runner.state
        happened = bool(state.a.get("inoc_occ", 0))
        started = state.idx > 0
        # Once it has been pressed during a run it stays dead, whether or not
        # the next step has already set inoc_occ.
        requested = started and bool(state.p.get("f_Inoc", 0))

        self.inoculate_button.setEnabled(not (started and (happened or requested)))
        self.inoculate_button.setCheckable(not started)
        if not started:
            self.inoculate_button.blockSignals(True)
            self.inoculate_button.setChecked(bool(state.p.get("f_InocStart", 0)))
            self.inoculate_button.blockSignals(False)
            self.inoculate_button.setToolTip(
                "Start the process with the culture already inoculated"
            )
        elif happened:
            self.inoculate_button.setToolTip("Already inoculated")
        else:
            self.inoculate_button.setToolTip("Inoculate now")

    def inoculate(self) -> None:
        state = self.runner.state
        if state.idx == 0:
            # Still a setting: on and off as often as you like. cXL at t = 0
            # has to follow, because initialize() has already run.
            wanted = self.inoculate_button.isChecked()
            with self.runner.editing() as editable:
                editable.p["f_InocStart"] = float(wanted)
                editable.p["f_Inoc"] = float(wanted)
                editable.a["inoc_occ"] = 1 if wanted else 0
                editable.v.cXL[0] = float(editable.p["cXL0"]) if wanted else 0.0
            self.note(f"Inoculation at start {'armed' if wanted else 'disarmed'}", "Process")
        else:
            with self.runner.editing() as editable:
                editable.p["f_Inoc"] = 1.0
            # Dead immediately, not only once the next step has set inoc_occ:
            # the press is the feedback that it was taken.
            self.inoculate_button.setEnabled(False)
            self.inoculate_button.setToolTip("Inoculating…")
            self.note("Inoculation requested", "Process")
        self.refresh()

    def open_controller_parameters(self, title: str) -> None:
        """The "Parameters" button of one controller panel (point 3)."""
        from ..dialogs import ControllerParametersDialog

        panel = self.panels[title]
        dialog = ControllerParametersDialog(
            panel.spec,
            self.runner.state.p,
            reservoirs=self.setup.info.reservoirs or 1,
            editable=True,  # controller gains are cyclic, so always editable
            parent=self,
        )
        with self.runner.editing():
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
        if accepted:
            self._apply_changes(dialog.changes, f"{title} parameters")

    def open_parameters(self) -> None:
        """The whole parameter set (point 4).

        What stays editable during a run is decided by categoryTab.reading_rate,
        not by this window.
        """
        from ..dialogs import ParameterDialog

        dialog = ParameterDialog(
            self.setup.p_meta,
            self.runner.state.p,
            started=self.runner.state.idx > 0,
            modes=self.modes,
            parent=self,
        )
        with self.runner.editing():
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
        if accepted:
            self._apply_changes(dialog.changes, "Parameters")

    def _named(self, name: str, value) -> str:
        """A parameter's value as it is read: a mode by name, else a number."""
        return format_value(name, value, self.modes)

    def _apply_changes(self, changes: dict[str, float], what: str) -> None:
        """One guarded write for a whole dialog, not one per field."""
        if not changes:
            self.note(f"{what}: nothing changed", "Parameter Value Change")
            return
        with self.runner.editing() as state:
            for name, value in changes.items():
                old = state.p.get(name)
                state.p[name] = value
                self.note(
                    f"Parameter {name} has been changed from {self._named(name, old)}"
                    f" to {self._named(name, value)}",
                    "Parameter Value Change",
                )
        self.load_panels()
        self.refresh()

    def _drain_phase_log(self) -> None:
        """What the automaton wrote — feed summaries, parameter updates.

        It cannot emit a signal of its own; core/ stays free of Qt.
        """
        if self.runner.phases is None:
            return
        for message in self.runner.phases.drain_log():
            kind = (
                "Phase Event"
                if "] started" in message or "] ended" in message
                else ("Phase Information")
            )
            self.note(message, kind)

    def _phase_changed(self, _index: int) -> None:
        """A phase started or ended: take the automaton's notes and redraw.

        The window used to write its own "X started at t = …" next to the
        automaton's, which says the same thing from the place that knows. One
        of the two had to go, and it was this one.
        """
        self._drain_phase_log()
        # A phase writes into p — setpoints, modes, the feed reservoir — and
        # until now nothing re-read them. An "Update Parameter Set" phase that
        # switched the feed to closed loop left the tab showing Manual, and
        # the tab is the one place someone looks to find out what the process
        # is doing. The parameters are already applied when this signal
        # arrives: check_start writes them, then the runner emits.
        self.load_panels()
        self.refresh_phases()

    def force_start(self, index: int) -> None:
        """The arrow between two panels: end the current phase, start the next."""
        with self.runner.editing():
            if index > 0:
                self.setup.phases[index - 1].statusID = PhaseStatus.COMPLETED
            self.setup.phases[index].statusID = PhaseStatus.PENDING
            if self.runner.phases is not None:
                self.runner.phases.current = None
        self.note(f"Phase {index + 1} forced to start")
        self.refresh_phases()

    def edit_phase(self, index: int) -> None:
        """exec() blocks the way waitfor(dialog) does, so nothing races it."""
        from ..dialogs import PhaseEditor

        phase = self.setup.phases[index]
        dialog = PhaseEditor(
            phase,
            self.setup.lookups,
            reservoirs=self.setup.info.reservoirs or 1,
            parent=self,
            p_meta=self.setup.p_meta,
            p=self.runner.state.p,
            modes=self.modes,
        )
        with self.runner.editing():
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
        if accepted:
            self.note(f"Phase {index + 1} edited: {phase.name}")
            self.refresh_phases()

    def add_phase(self) -> None:
        from ...control import EndCondition, PhaseType, StartCondition
        from ...control import PhaseStatus as Status
        from ...db.models import Condition, Phase

        with self.runner.editing():
            phase = Phase(
                processID=self.setup.next_process_id,
                projectID=self.setup.info.projectID,
                statusID=Status.UPCOMING,
                typeID=PhaseType.MANUAL,
                name=f"Phase {len(self.setup.phases) + 1}",
                reservoirID=1,
                start=Condition(typeID=StartCondition.PREVIOUS_ENDED),
                end=Condition(typeID=EndCondition.TIMER, value=1.0),
            )
            self.setup.phases.append(phase)
            self.setup.next_process_id += 1
            if self.runner.phases is not None:
                self.runner.phases.phases = self.setup.phases
        self.note(f"Phase {phase.name!r} added")
        self.refresh_phases()

    def delete_phase(self, index: int) -> None:
        """Remove a phase that has not started.

        The automaton's `current` is an index into the list, so it is found
        again rather than cleared. Clearing it — what this did until
        18.11.2026 — left an active phase without its marker, and the next
        tick took it for the next one to start: deleting an upcoming phase of
        project 519 restarted its running Fed Batch, moved its start time
        and recomputed FR1j to 0. The same search that resumes a saved
        project finds it here.
        """
        with self.runner.editing():
            phase = self.setup.phases.pop(index)
            if self.runner.phases is not None:
                self.runner.phases.phases = self.setup.phases
                self.runner.phases.adopt_active_phase()
        self.note(f"Phase {phase.name!r} deleted")
        self.refresh_phases()

    # -------------------------------------------------- process templates --

    def save_process_template(self) -> int | None:
        """Store the phases as a template of this project's model.

        Projektplan_Prozessvorlagen.md, phase 3. The phases are copied under
        the guard, so a tick cannot change them halfway through; the run is
        not paused — saving a plan changes nothing in it. Writing is one
        transaction of its own (db/process_templates.py says why that is
        allowed mid-session); the project itself is not saved.

        Returns the templateID, or None when nothing was stored.
        """
        import copy

        with self.runner.editing():
            phases = copy.deepcopy(self.setup.phases)
        if not phases:
            QMessageBox.information(
                self, "Save process as template", "There are no phases to save yet."
            )
            return None
        details = self._ask_template_details(phases)
        if details is None:
            return None
        return self._store_template(phases, **details)

    def _ask_template_details(self, phases) -> dict | None:
        """The dialog: name, description, author. None if cancelled."""
        from ..dialogs.process_templates import SaveTemplateDialog

        dialog = SaveTemplateDialog(
            phases,
            {row["process_typeID"]: row["type"] for row in self.setup.lookups.process_type},
            model_name=self.setup.info.model_name or "",
            author=self.setup.info.author or "",
            parent=self,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return dialog.values()

    def _confirm_overwrite(self, name: str) -> bool:
        """A template of this name exists for this model: replace it? (E3)"""
        answer = QMessageBox.question(
            self,
            "Save process as template",
            f"This model already has a process template named {name!r}.\n\n"
            "Replace it with these phases?",
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _store_template(self, phases, *, name: str, description: str = "", author: str = ""):
        from ...db import TemplateExistsError, save_process_template

        model_id = self.setup.info.modelID
        try:
            try:
                template_id = save_process_template(
                    self.db_path, model_id, name, description, phases, author=author or None
                )
                replaced = False
            except TemplateExistsError:
                if not self._confirm_overwrite(name):
                    return None
                template_id = save_process_template(
                    self.db_path,
                    model_id,
                    name,
                    description,
                    phases,
                    author=author or None,
                    replace=True,
                )
                replaced = True
        except (LookupError, ValueError) as error:
            # An unknown parameter name, an empty name: said, not swallowed.
            QMessageBox.warning(self, "Save process as template", str(error))
            return None
        self.note(
            f"Process {'replaced' if replaced else 'saved'} as template {name!r}"
            f" ({len(phases)} phases)",
            OPERATION_EVENT,
        )
        return template_id

    def load_process_template(self) -> int | None:
        """Place a stored process of this model into the phases.

        Projektplan_Prozessvorlagen.md, phase 4. Only on a standing process
        (E6). A template that does not fit is refused with its reasons, not
        adapted. With phases that have not started, the operator chooses
        between appending and replacing them; started phases are never
        touched. The new list goes to the automaton through hand_over, which
        finds the active phase again (P0-1).

        Returns the templateID that was loaded, or None.
        """
        from ...control.templates import (
            APPEND,
            REPLACE,
            check_template_for,
            end_moves_with_replacement,
            hand_over,
            phases_from_template,
            place_template,
            removable,
        )
        from ...db import list_process_templates, load_process_template

        title = "Load process template"
        if self.runner.running:
            QMessageBox.information(self, title, "Pause the process to load a template.")
            return None
        if not list_process_templates(self.db_path, self.setup.info.modelID):
            QMessageBox.information(
                self,
                title,
                "This model has no process templates yet.\n\n"
                "Design a process and store it with Process → Save process as template…",
            )
            return None
        template_id = self._choose_template()
        if template_id is None:
            return None
        template = load_process_template(self.db_path, template_id)

        problems = check_template_for(
            template, self.setup, self.runner.organism.metadata.n_reservoirs
        )
        if problems:
            QMessageBox.warning(
                self,
                title,
                f"The template {template.name!r} does not fit this project and was not "
                "loaded:\n\n" + "\n".join(f"• {problem}" for problem in problems),
            )
            return None

        going = removable(self.setup.phases)
        mode = APPEND
        if going:
            moving = end_moves_with_replacement(self.setup.phases, REPLACE)
            mode = self._ask_placement(template, going, moving)
            if mode is None:
                return None
            if mode == REPLACE and not self._confirm_replace(going):
                return None

        with self.runner.editing():
            new = phases_from_template(
                template, self.setup.next_process_id, self.setup.info.projectID
            )
            placed = place_template(self.setup.phases, new, mode)
            # In place: every holder of the list sees the new plan.
            self.setup.phases[:] = placed.phases
            self.setup.next_process_id += len(new)
            hand_over(self.runner.phases, self.setup.phases)

        if placed.removed:
            names = ", ".join(repr(phase.name) for phase in placed.removed)
            how = f"replacing {len(placed.removed)} phase(s): {names}"
        else:
            how = "appended"
        self.note(
            f"Process template {template.name!r} loaded: {len(new)} phases, {how}",
            OPERATION_EVENT,
        )
        self.refresh_phases()
        return template_id

    def _choose_template(self) -> int | None:
        """The list of this model's templates. None if cancelled."""
        from ..dialogs.process_templates import LoadTemplateDialog

        dialog = LoadTemplateDialog(
            self.db_path,
            self.setup.info.modelID,
            {row["process_typeID"]: row["type"] for row in self.setup.lookups.process_type},
            model_name=self.setup.info.model_name or "",
            parent=self,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return dialog.selected_template_id()

    def _ask_placement(self, template, going, moving) -> str | None:
        """Append behind every phase, or replace those not started? None: cancel."""
        from ...control.templates import APPEND, REPLACE

        names = ", ".join(repr(phase.name) for phase in going)
        text = (
            f"Load {template.name!r} ({len(template.phases)} phases).\n\n"
            f"Append: the template follows all phases.\n"
            f"Replace: {names} {'is' if len(going) == 1 else 'are'} removed and the "
            "template follows the last phase that has started.\n\n"
            "Phases that are running or completed stay in either case."
        )
        if moving is not None:
            text += (
                f"\n\nNote: {moving.name!r} is running and ends when the next phase may "
                "start. Replacing changes that next phase, and with it when "
                f"{moving.name!r} ends."
            )
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Load process template")
        box.setText(text)
        append = box.addButton("Append", QMessageBox.ButtonRole.AcceptRole)
        replace = box.addButton("Replace", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(append)
        box.exec()
        if box.clickedButton() is append:
            return APPEND
        if box.clickedButton() is replace:
            return REPLACE
        return None

    def _confirm_replace(self, going) -> bool:
        """The second question before phases are removed: they are gone after."""
        names = "\n".join(f"• {phase.name}" for phase in going)
        answer = QMessageBox.warning(
            self,
            "Load process template",
            f"These phases will be removed:\n\n{names}\n\nThis cannot be undone.",
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        return answer == QMessageBox.StandardButton.Yes

    def start_new_project(self) -> None:
        """Back to the launcher, which is the only place that creates one."""
        self.requested_new_project.emit()

    def open_project(self) -> None:
        self.requested_open_project.emit()

    def save_and_exit(self) -> None:
        self.save(announce=False)
        self._leave_confirmed = True
        self.close()

    def confirm_leave(self) -> bool:
        """Ask what is to become of the project. False means: stay.

        Every way out of a project goes through here — the window's close box,
        Exit, and the two menu entries that open another one. Only one project
        is open at a time, so leaving one is always a decision about it and
        never just a navigation step.
        """
        from ..dialogs.closing import Choice, ClosingDialog
        from ..dialogs.deleting import delete_with_progress

        if self._leave_confirmed:
            return True

        was_running = self.runner.running
        self.runner.pause()
        dialog = ClosingDialog(
            self.setup.info,
            running=was_running,
            storage_interval=self.settings.storage_interval,
            ask_storage=self.settings.ask_storage_on_save,
            dt_seconds=float(self.runner.state.p.get("deltatsec", 0) or 0),
            parent=self,
        )
        dialog.export_requested.connect(lambda: self.export_project(parent=dialog))
        dialog.exec()

        if dialog.choice is Choice.SAVE:
            self.save(
                announce=False,
                info=dialog.info_fields(),
                storage_interval=dialog.storage_interval(),
            )
        elif dialog.choice is Choice.DELETE:
            if not self._confirm_delete():
                if was_running:
                    self.runner.start()
                return False
            if (
                delete_with_progress(
                    self, self.db_path, self.setup.info.projectID, self.setup.info.name
                )
                is None
            ):
                # Cancelled means nothing was deleted. The window then stays
                # where it is rather than closing a project that still exists.
                if was_running:
                    self.runner.start()
                return False
        elif dialog.choice is Choice.CANCEL:
            if was_running:
                self.runner.start()
            return False

        self._leave_confirmed = True
        return True

    def _confirm_delete(self) -> bool:
        """A second question, because the first one cannot be taken back."""
        answer = QMessageBox.warning(
            self,
            "Delete Project",
            f"Delete {self.setup.info.name!r} and everything measured in it?\n\n"
            "This cannot be undone. A backup of the database is written first.",
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        return answer == QMessageBox.StandardButton.Yes

    def show_information(self) -> None:
        self.tabs.reveal(self.information_tab)

    def edit_panel_layout(self) -> None:
        """Open the layout file, creating it from the bundled one if need be.

        The arrangement of Control Options is taste, not logic. This is the
        way to change it without a Python file and without a rebuild — the
        same deal the stylesheet has.
        """
        from ..panel_layout import write_user_layout

        self._open_layout_file("Panel layout", write_user_layout())

    def edit_pcs_layout(self) -> None:
        """Open the arrangement of the PCS tab — same deal as the panels."""
        from ..pcs_layout import write_user_pcs_layout

        self._open_layout_file("PCS layout", write_user_pcs_layout())

    def _open_layout_file(self, title: str, path) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        QMessageBox.information(
            self,
            title,
            f"The arrangement of this tab is a file:\n\n{path}\n\n"
            "It opens now in your editor. Save it and reopen the project to "
            "see the new arrangement.",
        )
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def reset_controller_gains(self) -> None:
        """Put every controller gain back to the model default."""
        from ...db import load_model_defaults

        defaults = load_model_defaults(self.db_path, self.setup.info.organismID)
        gains = {
            meta["parametername"]
            for meta in self.setup.p_meta
            if meta.get("categoryname") == "Controller gain"
        }
        changes = {
            name: value
            for name, value in defaults.items()
            if name in gains and abs(value - self.runner.state.p.get(name, value)) > 1e-15
        }
        self._apply_changes(changes, "Controller gains reset")

    def save(
        self,
        announce: bool = True,
        info: dict[str, str] | None = None,
        storage_interval: int | None = None,
    ) -> None:
        """The one write at session end, with the backup of plan 1.3.

        announce = False for the automatic save on exit, which must not stop
        to be acknowledged. `info` carries the three fields of the closing
        dialog; without it only recent_use is stamped.

        `storage_interval` writes every n-th computed step instead of all of
        them. The closing dialog asks for it; every other way of saving takes
        the setting this window was opened with.
        """
        every = self.settings.storage_interval if storage_interval is None else storage_interval
        every = max(1, int(every))
        was_running = self.runner.running
        self.runner.pause()
        state = self.runner.state
        from ...db.models import VariableSeries

        trimmed = state.trimmed()
        series = VariableSeries(t=trimmed.get("t"), v=trimmed, real_t=[""] * (state.idx + 1))
        rows = self.log_view.rows()
        result, backup = save_project_with_backup(
            self.db_path,
            self.setup.info.projectID,
            p=dict(state.p),
            series=series,
            phases=self.setup.phases,
            log=rows,
            info=info,
            storage_interval=every,
            run_state=snapshot(state),
        )
        # The ids the write handed out; without them the next save would
        # store the same entries again.
        self.log_view.adopt_ids(rows)
        if info:
            self.setup.info.name = info.get("name") or self.setup.info.name
            self.setup.info.author = info.get("author", self.setup.info.author)
            self.setup.info.description = info.get("description", self.setup.info.description)
        # A thinned save must say so. Rows that are missing on purpose look
        # exactly like rows that went missing.
        thinned = f" (one step in {every})" if every > 1 else ""
        message = (
            f"Saved {result['times']} time points{thinned} and "
            f"{result['parameters']} parameters — backup {backup.name}"
        )
        self.note(message, "Project")
        self.statusBar().showMessage(message, 10_000)
        if announce:
            # A box, because the status line and the button flash were missed.
            # It is modal, so a save cannot be confused with one that failed.
            self._flash_saved()
            QMessageBox.information(
                self,
                "Project saved",
                f"{self.setup.info.name} saved.\n\n"
                f"{result['times']} time points{thinned}, {result['parameters']} parameters, "
                f"{result['phases']} phases, {result['log']} new log entries.\n"
                f"Backup: {backup.name}",
            )
        if was_running:
            self.runner.start()
        return result

    def _flash_saved(self) -> None:
        """The Save button confirms, then goes back to being a Save button."""
        self.save_button.setText("Saved ✓")
        self.save_button.setEnabled(False)
        QTimer.singleShot(1500, self._reset_save_button)

    def _reset_save_button(self) -> None:
        self.save_button.setText("Save")
        self.save_button.setEnabled(True)

    # ------------------------------------------------------------- log --

    def open_plot(self, template_id: int = 1) -> None:
        """A Figure App on the same runner. As many as wanted (point 13).

        MATLAB keeps its figure windows in a cell array and refreshes all of
        them each tick; the same here, except that each window listens to the
        runner itself instead of being polled.
        """
        from .figure_app import open_figure

        window = open_figure(self.db_path, self.runner, template_id, control=self)
        window.closed.connect(lambda w=window: self._figure_closed(w))
        self.figure_windows.append(window)
        window.show()
        window.raise_()
        self.note(f"Plot opened ({window.template.name})", OPERATION_EVENT)
        return window

    def _figure_closed(self, window) -> None:
        if window in self.figure_windows:
            self.figure_windows.remove(window)

    def open_data_table(self) -> None:
        """The Data Table window of point 18."""
        from .data_table import DataTableWindow

        window = DataTableWindow(self.setup, self.runner, parent=self)
        window.closed.connect(lambda w=window: self._table_closed(w))
        self.data_tables.append(window)
        window.show()
        window.raise_()
        self.note("Data table opened", OPERATION_EVENT)
        return window

    def open_tuning(self, loop: str | None = None):
        """The controller tuning tool, on this runner. One window, brought forward.

        It computes on copies and never writes into the process; a setting is
        taken over as an ordinary parameter change.
        """
        from .tuning import TuningWindow

        if not self.settings.controller_tuning:
            return None
        if self.tuning_window is None:
            self.tuning_window = TuningWindow(
                self.runner, self.runner.organism.metadata.n_reservoirs, loop
            )
            self.tuning_window.setWindowTitle(f"Tune controllers — {self.setup.info.name}")
            self.tuning_window.closed.connect(self._tuning_closed)
            self.tuning_window.apply_requested.connect(self.apply_tuning)
            self.tuning_window.store_requested.connect(self.store_tuning_as_default)
            self.note("Controller tuning opened", OPERATION_EVENT)
        elif loop is not None:
            self.tuning_window.set_loop(loop)
        self.tuning_window.show()
        self.tuning_window.raise_()
        return self.tuning_window

    def _tuning_closed(self) -> None:
        self.tuning_window = None

    def apply_tuning(self, loop: str, values: dict) -> list[str]:
        """Take the tool's setting over: an ordinary parameter change each.

        Through `_set_parameter`, so under the runner's guard and in the log
        as a parameter change, exactly as if the gains had been typed into the
        controller dialog. Only what differs is written. Returns the names.
        """
        state = self.runner.state
        changed = [name for name, value in values.items() if state.p.get(name) != value]
        for name in changed:
            self._set_parameter(name, float(values[name]))
        if changed:
            self.note(f"Controller tuning applied to {loop}", OPERATION_EVENT)
            self.load_panels()
        if self.tuning_window is not None:
            self.tuning_window.reset()
        return changed

    def store_tuning_as_default(self, loop: str, values: dict) -> bool:
        """Write the setting into the model, for projects created from now on.

        Asked first: it changes what every new project of this model starts
        with, and no project that exists — this one included — sees it.
        """
        from ...db import save_model_parameters

        if not values or not self._ask_store_model_default(loop, values):
            return False
        report = save_model_parameters(self.db_path, self.setup.info.modelID, values)
        listed = ", ".join(f"{name} = {self._named(name, value)}" for name, value in values.items())
        self.note(
            f"Model default changed for {loop}: {listed} — new projects only",
            OPERATION_EVENT,
        )
        if report.get("unknown"):
            self.note(f"Not in the model, not stored: {', '.join(report['unknown'])}", "Error")
        return True

    def _ask_store_model_default(self, loop: str, values: dict) -> bool:
        """The question before writing a model default. Replaced in tests."""
        listed = "<br>".join(f"{name} = {value:.4g}" for name, value in values.items())
        answer = QMessageBox.question(
            self,
            "Save as model default",
            f"<p>Store these values for <b>{loop}</b> in the model "
            f"<b>{self.setup.info.model_name or self.setup.info.modelID}</b>?</p>"
            f"<p>{listed}</p>"
            "<p>Projects created from this model from now on start with them. No "
            "existing project changes — this one neither; use Apply for that.</p>",
        )
        return answer == QMessageBox.StandardButton.Yes

    def _table_closed(self, window) -> None:
        if window in self.data_tables:
            self.data_tables.remove(window)

    def export_project(self, parent=None) -> None:
        """Variables, parameters, phases and log to a folder (point 18).

        `parent` is the closing dialog when the export is started from there —
        a modal dialog only takes input from a window above it.
        """
        from ..dialogs.export import ExportDialog

        dialog = ExportDialog(self.setup, self.runner.state, self.log_lines, parent=parent or self)
        with self.runner.editing():
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
        if accepted and dialog.written:
            self.note(f"Exported {len(dialog.written)} file(s) to {dialog.target}", "Project")

    def note(self, message: str, event_type: str = "Process") -> None:
        """One log entry: wall-clock time, process time, event title, message."""
        state = self.runner.state
        self.log_view.append(message, event_type, float(state.v.t[state.idx]))

    @property
    def log_lines(self) -> list[str]:
        """The log as plain text, for the export and for logTab."""
        return [entry.as_line() for entry in self.log_view.entries]

    def _on_stopped(self, reason: str) -> None:
        self.note(f"Process stopped: {reason}", "Process")
        self.refresh()

    def _on_failed(self, message: str) -> None:
        self.note(f"Simulation failed: {message}", "Error")
        self.refresh()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        if not self.confirm_leave():
            event.ignore()
            return
        for window in list(self.figure_windows) + list(self.data_tables):
            window.close()
        if self.tuning_window is not None:
            self.tuning_window.close()
        # Back first, then close: a detached page belongs to this window.
        self.tabs.attach_all()
        self.runner.pause()
        self.closed.emit()
        super().closeEvent(event)

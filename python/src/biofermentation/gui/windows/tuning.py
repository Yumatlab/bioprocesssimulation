"""The controller tuning tool (plan `Projektplan_Regleroptimierung.md`, phase 4).

One loop at a time. Its gains sit on log sliders; on release, a copy of the
running process is computed ahead twice — with the gains it has and with the
ones on the sliders — and both curves lie on top of each other, with their
numbers side by side. "Suggest" runs a step test on a copy and fills the
sliders with SIMC's proposal, or says why there is none.

The window never writes into the process. Everything it computes runs on
copies made at the moment of the request. "Apply" and "Save as model
default…" only say what was asked for (`apply_requested`,
`store_requested`); the control window writes, through the same path as
every other parameter change (phase 5).

The computing happens off the GUI thread. A forecast takes about a second at
Δt = 2 s; while one runs, a newer request replaces the one waiting, and only
the newest result is shown — sliders moved three times in a second should
not queue three seconds of work.
"""

import contextlib
import copy
import math
import threading
from collections.abc import Callable

import pyqtgraph as pg
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QDoubleValidator, QStandardItemModel
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ...control.identification import Refusal, suggest
from ...control.tuning import Gain, LogScale, TunableLoop, loops_for, slider_for
from ...core.forecast import Forecast, Scenario, forecast

HORIZONS = (("15 min", 0.25), ("30 min", 0.5), ("1 h", 1.0), ("2 h", 2.0))
DEFAULT_HORIZON = 1  # 30 min, plan D2

OLD_PEN = pg.mkPen("#9a9a9a", width=2)
NEW_PEN = pg.mkPen("#1f5fbf", width=2)
SETPOINT_PEN = pg.mkPen("#c0392b", width=1, style=Qt.PenStyle.DashLine)
STOP_PEN = pg.mkPen("#7a7a7a", width=1, style=Qt.PenStyle.DotLine)


# -------------------------------------------------------------- scheduler --


class Scheduler(QObject):
    """Runs one job at a time; a newer request replaces the one waiting.

    `done` carries the result of the newest request only. A job that was
    overtaken while it ran is computed to its end — a thread cannot be
    stopped halfway — and its result dropped.
    """

    done = Signal(int, object)  # request id, result (or the exception raised)
    _finished = Signal(int, object)

    def __init__(self, threaded: bool = True, parent: QObject | None = None):
        super().__init__(parent)
        self.threaded = threaded
        self._latest = 0
        self._running: int | None = None
        self._pending: tuple[int, Callable[[], object]] | None = None
        self.started: list[int] = []  # ids in the order they ran, for the tests
        self._finished.connect(self._on_finished)

    @property
    def busy(self) -> bool:
        return self._running is not None

    def submit(self, job: Callable[[], object]) -> int:
        self._latest += 1
        if self.busy:
            self._pending = (self._latest, job)
        else:
            self._start(self._latest, job)
        return self._latest

    def _start(self, request: int, job: Callable[[], object]) -> None:
        self._running = request
        self.started.append(request)

        def work():
            try:
                result = job()
            except Exception as error:  # reported, not swallowed
                result = error
            # The window may have been closed while this ran; nobody is waiting.
            with contextlib.suppress(RuntimeError):
                self._finished.emit(request, result)

        if self.threaded:
            threading.Thread(target=work, daemon=True).start()
        else:
            work()

    def _on_finished(self, request: int, result: object) -> None:
        self._running = None
        if self._pending is not None:
            pending, self._pending = self._pending, None
            self._start(*pending)
        if request == self._latest:
            self.done.emit(request, result)


# ------------------------------------------------------------- one gain --


class GainRow(QObject):
    """A gain: fixed sign, log slider over its magnitude, number, "off".

    `changed` fires once per decision — when the slider is let go, when a
    number is entered, when "off" is ticked — not while the slider moves.
    """

    changed = Signal()

    def __init__(self, gain: Gain, value: float):
        super().__init__()
        self.gain = gain
        self.name_label = QLabel(gain.name)
        self.sign_label = QLabel("\N{MINUS SIGN}" if gain.sign < 0 else "+")
        self.sign_label.setToolTip(
            "The sign is fixed: negative on purpose for this loop"
            if gain.sign < 0
            else "The sign is fixed"
        )
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setMinimumWidth(220)
        self.number = QLineEdit()
        self.number.setValidator(QDoubleValidator(0.0, 1e12, 12))
        self.number.setMaximumWidth(110)
        self.off = QCheckBox("off")

        self.slider.valueChanged.connect(self._slid)
        self.slider.sliderReleased.connect(self.changed.emit)
        self.number.editingFinished.connect(self._typed)
        self.off.toggled.connect(self._switched)
        self.set_value(value)

    def widgets(self) -> list[QWidget]:
        return [self.name_label, self.sign_label, self.slider, self.number, self.off]

    # ------------------------------------------------------------ value --

    def value(self) -> float:
        if self.off.isChecked():
            return 0.0
        return self.gain.sign * self._magnitude

    def set_value(self, value: float) -> None:
        """Build the slider around this value (or the typical one at zero)."""
        self.scale: LogScale = slider_for(value, self.gain)
        self._magnitude = abs(value) if value else self.scale.centre
        for widget in (self.slider, self.number, self.off):
            widget.blockSignals(True)
        self.slider.setRange(0, self.scale.positions)
        self.slider.setValue(self.scale.position(self._magnitude))
        self.number.setText(short(self._magnitude))
        self.off.setChecked(value == 0)
        for widget in (self.slider, self.number, self.off):
            widget.blockSignals(False)
        self._enable()

    def _enable(self) -> None:
        on = not self.off.isChecked()
        self.slider.setEnabled(on)
        self.number.setEnabled(on)

    # ---------------------------------------------------------- signals --

    def _slid(self, position: int) -> None:
        self._magnitude = self.scale.magnitude(position)
        self.number.setText(short(self._magnitude))
        # A keyboard step or a click on the groove is a decision; a drag is
        # not, until the slider is let go.
        if not self.slider.isSliderDown():
            self.changed.emit()

    def _typed(self) -> None:
        try:
            magnitude = abs(float(self.number.text()))
        except ValueError:
            return
        if magnitude == 0:
            self.off.setChecked(True)
            return
        if short(magnitude) == short(self._magnitude):
            return  # the field shows the slider's value, rounded
        self._magnitude = magnitude
        # A number beyond the slider's ends re-centres it there.
        if not self.scale.magnitude(0) <= magnitude <= self.scale.magnitude(self.scale.positions):
            self.scale = LogScale(magnitude)
            self.slider.blockSignals(True)
            self.slider.setRange(0, self.scale.positions)
            self.slider.blockSignals(False)
        self.slider.blockSignals(True)
        self.slider.setValue(self.scale.position(magnitude))
        self.slider.blockSignals(False)
        self.changed.emit()

    def _switched(self, _checked: bool) -> None:
        self._enable()
        self.changed.emit()


# ----------------------------------------------------------------- window --


class TuningWindow(QWidget):
    """The tool. `runner` is the SimulationRunner of the control window."""

    closed = Signal()
    apply_requested = Signal(str, dict)  # loop name, parameter values
    store_requested = Signal(str, dict)

    #: Compute off the GUI thread. The tests turn it off and get every
    #: result before the call returns.
    THREADED = True

    def __init__(
        self,
        runner,
        reservoirs: int = 1,
        loop: str | None = None,
        *,
        threaded: bool | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent, Qt.WindowType.Window)
        self.setWindowTitle("Tune controllers")
        self.runner = runner
        self.loops: list[TunableLoop] = loops_for(reservoirs)
        self.loop: TunableLoop | None = None
        self.rows: list[GainRow] = []
        self.last_forecasts: tuple[Forecast, Forecast] | None = None
        self.last_suggestion = None

        threaded = self.THREADED if threaded is None else threaded
        self.forecasts = Scheduler(threaded, self)
        self.forecasts.done.connect(self._show_forecasts)
        self.suggestions = Scheduler(threaded, self)
        self.suggestions.done.connect(self._show_suggestion)

        self._build()
        names = [entry.name for entry in self.loops]
        self.set_loop(loop if loop in names else self._first_acting())
        self.resize(1000, 720)

    # --------------------------------------------------------------- UI --

    def _build(self) -> None:
        outer = QHBoxLayout(self)

        left = QVBoxLayout()
        outer.addLayout(left, 0)

        self.loop_box = QComboBox()
        for entry in self.loops:
            self.loop_box.addItem(entry.name, entry.name)
        self.loop_box.currentIndexChanged.connect(
            lambda _index: self.set_loop(self.loop_box.currentData())
        )
        left.addWidget(self.loop_box)

        self.state_label = QLabel()
        self.state_label.setWordWrap(True)
        left.addWidget(self.state_label)

        self.gain_box = QGroupBox("Gains")
        self.gain_grid = QGridLayout(self.gain_box)
        left.addWidget(self.gain_box)

        self.anti_windup = QCheckBox("Anti-windup")
        self.anti_windup.toggled.connect(lambda _checked: self.recompute())
        left.addWidget(self.anti_windup)

        scenario = QGroupBox("Forecast")
        form = QFormLayout(scenario)
        self.scenario_box = QComboBox()
        self.scenario_box.addItem("Carry on", "carry on")
        self.scenario_box.addItem("Setpoint step", "setpoint step")
        self.scenario_box.currentIndexChanged.connect(self._scenario_changed)
        form.addRow("Scenario", self.scenario_box)
        self.step_box = QDoubleSpinBox()
        self.step_box.setRange(-1e6, 1e6)
        self.step_box.setDecimals(3)
        self.step_box.editingFinished.connect(self.recompute)
        form.addRow("Step", self.step_box)
        self.horizon_box = QComboBox()
        for text, hours in HORIZONS:
            self.horizon_box.addItem(text, hours)
        self.horizon_box.setCurrentIndex(DEFAULT_HORIZON)
        self.horizon_box.currentIndexChanged.connect(lambda _index: self.recompute())
        form.addRow("Horizon", self.horizon_box)
        left.addWidget(scenario)

        proposal = QGroupBox("Proposal (step test and SIMC)")
        box = QVBoxLayout(proposal)
        row = QHBoxLayout()
        self.tau_box = QDoubleSpinBox()
        self.tau_box.setRange(0.0, 36000.0)
        self.tau_box.setDecimals(1)
        self.tau_box.setSuffix(" s")
        self.tau_box.setSpecialValueText("τc = θ (tight)")
        self.tau_box.setToolTip(
            "How fast the closed loop is to answer. Larger is gentler: smaller gains, "
            "less travel, more deviation."
        )
        row.addWidget(QLabel("τc"))
        row.addWidget(self.tau_box, 1)
        self.suggest_button = QPushButton("Suggest")
        self.suggest_button.clicked.connect(lambda: self.request_suggestion())
        row.addWidget(self.suggest_button)
        box.addLayout(row)
        self.plant_label = QLabel("—")
        self.plant_label.setWordWrap(True)
        box.addWidget(self.plant_label)
        left.addWidget(proposal)

        buttons = QHBoxLayout()
        self.reset_button = QPushButton("Reset")
        self.reset_button.setToolTip("Back to the gains the process runs with")
        self.reset_button.clicked.connect(self.reset)
        buttons.addWidget(self.reset_button)
        buttons.addStretch()
        self.store_button = QPushButton("Save as model default…")
        self.store_button.setToolTip(
            "Store the sliders in the model: projects created from now on start with "
            "them. No existing project changes."
        )
        self.store_button.clicked.connect(
            lambda: self.store_requested.emit(self.loop.name, self.candidate())
        )
        buttons.addWidget(self.store_button)
        self.apply_button = QPushButton("Apply")
        self.apply_button.setToolTip(
            "Write the sliders into the running process, as a parameter change in the log"
        )
        self.apply_button.clicked.connect(
            lambda: self.apply_requested.emit(self.loop.name, self.candidate())
        )
        buttons.addWidget(self.apply_button)
        left.addLayout(buttons)
        left.addStretch()

        right = QVBoxLayout()
        outer.addLayout(right, 1)
        self.busy_label = QLabel("")
        right.addWidget(self.busy_label)
        self.measurement_plot = pg.PlotWidget()
        self.measurement_plot.addLegend(offset=(-10, -10))
        self.measurement_plot.setLabel("bottom", "time from now [min]")
        self.output_plot = pg.PlotWidget()
        self.output_plot.setLabel("left", "controller output")
        self.output_plot.setLabel("bottom", "time from now [min]")
        self.output_plot.setXLink(self.measurement_plot)
        right.addWidget(self.measurement_plot, 3)
        right.addWidget(self.output_plot, 2)

        numbers = QGroupBox("Current gains against the sliders")
        grid = QGridLayout(numbers)
        grid.addWidget(QLabel("<b>current</b>"), 0, 1)
        grid.addWidget(QLabel("<b>sliders</b>"), 0, 2)
        self.metric_labels: dict[str, tuple[QLabel, QLabel]] = {}
        for row_index, (key, caption) in enumerate(METRIC_CAPTIONS, start=1):
            grid.addWidget(QLabel(caption), row_index, 0)
            pair = (QLabel("—"), QLabel("—"))
            grid.addWidget(pair[0], row_index, 1)
            grid.addWidget(pair[1], row_index, 2)
            self.metric_labels[key] = pair
        right.addWidget(numbers)
        self.hint_label = QLabel("")
        self.hint_label.setWordWrap(True)
        self.hint_label.setStyleSheet("color: #a04000;")
        right.addWidget(self.hint_label)

    # ------------------------------------------------------------ loops --

    def _first_acting(self) -> str:
        state = self.runner.state
        for entry in self.loops:
            if entry.acting(state.p, state.a)[0] and entry.proposal:
                return entry.name
        return self.loops[0].name

    def acting(self, entry: TunableLoop) -> tuple[bool, str]:
        state = self.runner.state
        return entry.acting(state.p, state.a)

    def _grey_inactive_entries(self) -> None:
        model = self.loop_box.model()
        if not isinstance(model, QStandardItemModel):
            return
        for index, entry in enumerate(self.loops):
            item = model.item(index)
            acting, why = self.acting(entry)
            item.setForeground(self.palette().text() if acting else QBrush(QColor("#9a9a9a")))
            item.setToolTip("" if acting else why)

    def set_loop(self, name: str) -> None:
        entry = next(e for e in self.loops if e.name == name)
        self.loop = entry
        index = self.loop_box.findData(name)
        if self.loop_box.currentIndex() != index:
            self.loop_box.blockSignals(True)
            self.loop_box.setCurrentIndex(index)
            self.loop_box.blockSignals(False)
        self._grey_inactive_entries()

        # gain rows from the process's values
        while self.gain_grid.count():
            item = self.gain_grid.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self.rows = []
        p = self.runner.state.p
        for row_index, gain in enumerate(entry.gains + entry.extra_gains):
            row = GainRow(gain, float(p.get(gain.name, 0.0) or 0.0))
            row.changed.connect(self.recompute)
            for column, widget in enumerate(row.widgets()):
                self.gain_grid.addWidget(widget, row_index, column)
            self.rows.append(row)

        self.anti_windup.blockSignals(True)
        self.anti_windup.setVisible(bool(entry.anti_windup))
        if entry.anti_windup:
            self.anti_windup.setChecked(float(p.get(entry.anti_windup, 0) or 0) == 1)
        self.anti_windup.blockSignals(False)

        self.measurement_plot.setLabel(
            "left", f"{entry.measurement} [{entry.unit}]" if entry.unit else entry.measurement
        )
        self.plant_label.setText(entry.note or "—")
        self.last_forecasts = None
        self.last_suggestion = None
        self._clear()

        acting, why = self.acting(entry)
        self.state_label.setText(
            f"Acting — {entry.note}" if acting and entry.note else ("Acting" if acting else "")
        )
        if not acting:
            self.state_label.setText(
                f"<span style='color:#7a7a7a'>Not acting now: {why}. Its gains would "
                "change nothing in the run.</span>"
            )
        self.state_label.setProperty("acting", acting)
        for widget in (
            self.gain_box,
            self.anti_windup,
            self.suggest_button,
            self.tau_box,
            self.apply_button,
            self.store_button,
        ):
            widget.setEnabled(acting)
        self.suggest_button.setEnabled(acting and entry.proposal)
        self._scenario_changed()

    def _scenario_changed(self, *_args) -> None:
        step = self.scenario_box.currentData() == "setpoint step"
        self.step_box.setEnabled(step)
        if step and self.step_box.value() == 0 and self.loop is not None:
            self.step_box.setValue(default_step(self.loop, self.runner.state.p))
        self.recompute()

    # ---------------------------------------------------------- compute --

    def candidate(self) -> dict[str, float]:
        """The parameters the sliders stand for."""
        gains = {row.gain.name: row.value() for row in self.rows}
        if self.loop is not None and self.loop.anti_windup:
            gains[self.loop.anti_windup] = 1.0 if self.anti_windup.isChecked() else 0.0
        return gains

    def scenario(self) -> Scenario:
        if self.scenario_box.currentData() == "setpoint step":
            return Scenario("setpoint step", self.step_box.value())
        return Scenario()

    def recompute(self) -> int | None:
        """Copy the process now and compute it ahead, current against sliders."""
        if self.loop is None or not self.acting(self.loop)[0]:
            return None
        twin, automaton = copy.deepcopy((self.runner.state, self.runner.phases))
        model = self.runner.organism
        watch = self.loop.watch(dict(twin.p))
        hours = self.horizon_box.currentData()
        gains = self.candidate()
        scenario = self.scenario()
        speedfactor = self.runner.speedfactor

        def job():
            common = {"scenario": scenario, "speedfactor": speedfactor}
            old = forecast(twin, model, automaton, hours, watch, **common)
            new = forecast(twin, model, automaton, hours, watch, gains=gains, **common)
            return old, new

        self.busy_label.setText("Computing …")
        return self.forecasts.submit(job)

    def request_suggestion(self) -> int | None:
        if self.loop is None:
            return None
        twin = copy.deepcopy(self.runner.state)
        model, entry, loops = self.runner.organism, self.loop, self.loops
        tau = self.tau_box.value() / 3600 or None
        self.plant_label.setText("Step test running …")
        return self.suggestions.submit(lambda: suggest(twin, model, entry, loops=loops, tau_c=tau))

    # ------------------------------------------------------------ results --

    def _clear(self) -> None:
        self.measurement_plot.clear()
        self.output_plot.clear()
        for old, new in self.metric_labels.values():
            old.setText("—")
            new.setText("—")
        self.hint_label.setText("")

    def _show_forecasts(self, _request: int, result) -> None:
        self.busy_label.setText("")
        if isinstance(result, Exception):
            self.busy_label.setText(f"The forecast failed: {type(result).__name__}: {result}")
            return
        old, new = result
        self.last_forecasts = (old, new)
        self._clear()
        plot = self.measurement_plot
        minutes = old.t * 60
        plot.plot(minutes, old.setpoint, pen=SETPOINT_PEN, name="setpoint")
        plot.plot(minutes, old.measurement, pen=OLD_PEN, name="current gains")
        plot.plot(new.t * 60, new.measurement, pen=NEW_PEN, name="sliders")
        self.output_plot.plot(minutes, old.output, pen=OLD_PEN)
        self.output_plot.plot(new.t * 60, new.output, pen=NEW_PEN)
        watch = self.loop.watch(dict(self.runner.state.p)) if self.loop else None
        if watch is not None:
            for stop in (watch.low, watch.high):
                if math.isfinite(stop):
                    self.output_plot.addLine(y=stop, pen=STOP_PEN)

        stepped = self.scenario().kind == "setpoint step"
        for key, _caption in METRIC_CAPTIONS:
            for label, which in zip(self.metric_labels[key], (old, new), strict=True):
                if key in STEP_ONLY and not stepped:
                    label.setText("—")  # a property of a step response
                else:
                    label.setText(metric_text(key, getattr(which.metrics, key)))

        hints = at_stop_hints(old.metrics, new.metrics)
        if new.stopped:
            hints.append("A stop phase ended the forecast early.")
        self.hint_label.setText(" ".join(hints))

    def _show_suggestion(self, _request: int, result) -> None:
        self.last_suggestion = result
        if isinstance(result, Exception):
            self.plant_label.setText(f"The step test failed: {type(result).__name__}: {result}")
            return
        if isinstance(result, Refusal):
            text = f"No proposal. {result.reason}"
            if result.plant is not None:
                text += "<br>" + plant_text(result.plant)
            self.plant_label.setText(text)
            return
        self.plant_label.setText(
            plant_text(result.plant)
            + f"<br>θ = {result.theta * 3600:.1f} s, τc = {result.tau_c * 3600:.1f} s"
            + f"<br>Proposal: KP {short(result.KP)}, KI {short(result.KI)} 1/h, D off"
        )
        parts = {"P": result.KP, "I": result.KI, "D": result.KD}
        for row in self.rows[: len(self.loop.gains)]:
            row.blockSignals(True)
            row.set_value(parts[row.gain.part])
            row.blockSignals(False)
        self.recompute()

    def reset(self) -> None:
        """Sliders back to what the process runs with."""
        if self.loop is not None:
            self.set_loop(self.loop.name)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        self.closed.emit()
        super().closeEvent(event)


# ------------------------------------------------------------------ text --

METRIC_CAPTIONS = (
    ("iae", "Integrated |error|"),
    ("max_error", "Largest |error|"),
    ("overshoot", "Overshoot"),
    ("settling_time", "Settling time"),
    ("travel", "Output travel"),
    ("at_stop", "At a stop"),
)


#: Meaningful after a setpoint step only.
STEP_ONLY = ("overshoot", "settling_time")


def metric_text(key: str, value) -> str:
    if value is None:
        return "not within the horizon"
    if key == "settling_time":
        return f"{value * 60:.1f} min"
    if key == "at_stop":
        return f"{value:.0f} %"
    return short(value)


def plant_text(plant) -> str:
    unit = " 1/h" if plant.form == "integrating" else ""
    return (
        f"Process: {plant.form}, K = {short(plant.gain)}{unit}, "
        f"T = {plant.T * 3600:.1f} s, L = {plant.L * 3600:.1f} s, fit R² = {plant.r2:.3f}"
    )


def at_stop_hints(old, new) -> list[str]:
    """What sitting at a stop means, which depends on who sits there.

    Both settings at a stop: the setpoint is out of reach, gains change
    nothing (plan, K3). Only the sliders: they are too strong — measured on
    Pichia's methanol feed, where τc = θ drives the pump from stop to stop
    while the current gains never touch one.
    """
    if new.at_a_stop and old.at_a_stop:
        return [
            f"At a stop {new.at_stop:.0f} % of the time with either setting: the loop "
            "cannot reach its setpoint, and no gains change that. Change the setpoint "
            "or what feeds the process."
        ]
    if new.at_a_stop:
        return [
            f"With the sliders the output sits at a stop {new.at_stop:.0f} % of the time "
            f"(current gains: {old.at_stop:.0f} %): they are too strong for this loop. "
            "A larger τc gives a gentler proposal."
        ]
    return []


def short(value: float) -> str:
    """Four significant digits: a gain is a setting, not a measurement."""
    return f"{value:.4g}"


def default_step(loop: TunableLoop, p) -> float:
    """A setpoint step that shows something: 10 % of the setpoint, at least 1."""
    setpoint = float(p.get(loop.setpoint, 0.0) or 0.0)
    return round(max(abs(setpoint) * 0.1, 1.0 if abs(setpoint) >= 10 else 0.1), 3)

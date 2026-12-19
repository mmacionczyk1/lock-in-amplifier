import csv
import json
import math
import sys
import threading
import time
from datetime import datetime

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets as W

from calib import Calibration
from lockin_api import (AMP_MAX_V, FREQ_GEN_MAX_HZ, FREQ_MIN_HZ, FREQ_MIXER_MAX_HZ,
                        P1_GAIN_CODES, P2_GAIN_CODES, Coupling, Excitation, InputSource, list_ports)
from lockin_common import (Bench, CalTestConfig, Cancelled, SweepConfig, calibration_selftest,
                           do_calibration, ideal_h, mag_db, phase_deg, run_drift, run_sweep,
                           save_sweep_csv, sweep_line, to_complex, verdict)
from through import load_through, read_sweep_csv

SIM = "SIMULATOR"
BLUE, ORANGE, GREEN, GRAY = "#1f6feb", "#d9730d", "#1a7f37", "#8a8a8a"


# ------------------------------- helpers -------------------------------

def dspin(lo, hi, val, dec=1, step=1.0, suffix=""):
    s = W.QDoubleSpinBox()
    s.setDecimals(dec)
    s.setRange(lo, hi)
    s.setValue(val)
    s.setSingleStep(step)
    s.setSuffix(suffix)
    s.setKeyboardTracking(False)
    return s


def ispin(lo, hi, val):
    s = W.QSpinBox()
    s.setRange(lo, hi)
    s.setValue(val)
    return s


def combo(items, current=0):
    c = W.QComboBox()
    for text, data in items:
        c.addItem(text, data)
    c.setCurrentIndex(current)
    return c


def button(text, slot):
    b = W.QPushButton(text)
    b.clicked.connect(lambda _=False: slot())
    return b


def row(*widgets, stretch=True):
    h = W.QHBoxLayout()
    for w in widgets:
        h.addWidget(W.QLabel(w) if isinstance(w, str) else w)
    if stretch:
        h.addStretch(1)
    return h


def form(title, pairs):
    box = W.QGroupBox(title)
    f = W.QFormLayout(box)
    for label, w in pairs:
        if label is None:
            f.addRow(w)
        else:
            f.addRow(label, w)
    return box


class FreqAxis(pg.AxisItem):
    def logTickStrings(self, values, scale, spacing):
        out = []
        for v in values:
            f = 10 ** v
            mant = f / 10 ** math.floor(math.log10(f) + 1e-9)
            label = f"{f / 1000:g}k" if f >= 1000 else f"{f:g}"
            out.append(label if min(abs(mant - m) for m in (1, 2, 5)) < 1e-6 else "")
        return out


def plot(title, ylabel, xlabel=None, logx=False):
    p = pg.PlotWidget(title=title, axisItems={"bottom": FreqAxis("bottom")} if logx else None)
    p.setLabel("left", ylabel)
    if xlabel:
        p.setLabel("bottom", xlabel)
    p.showGrid(x=True, y=True, alpha=0.25)
    p.setLogMode(x=logx, y=False)
    for ax in ("left", "bottom"):
        p.getAxis(ax).enableAutoSIPrefix(False)
    return p


def stamp(name, ext="csv"):
    return f"{name}_{datetime.now():%Y%m%d_%H%M%S}.{ext}"


class Signals(QtCore.QObject):
    log = QtCore.Signal(str)
    progress = QtCore.Signal(object)
    done = QtCore.Signal(object, object)


# =================================== window =====================================

class Main(W.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Lock-in")
        self.resize(1400, 900)
        self.bench = None
        self.worker = None
        self.on_progress = self.on_done = None
        self.sig = Signals()
        self.sig.log.connect(self.log)
        self.sig.progress.connect(lambda x: self.on_progress and self.on_progress(x))
        self.sig.done.connect(self._task_done)
        self.swcal, self.swcal_meta = None, {}
        self.sweep_rows, self.drift_rows = [], []
        self.through = None
        self.tare = 0j
        self.rec_file = self.rec_writer = None
        self.rec_count = 0
        self.seen = 0
        self.start_buttons = []

        split = W.QSplitter()
        split.addWidget(self._build_side())
        self.tabs = W.QTabWidget()
        for name, builder in (("Live", self._tab_live), ("Sweep / Bode", self._tab_sweep),
                              ("Calibration", self._tab_cal), ("Drift", self._tab_drift),
                              ("Log", self._tab_log)):
            self.tabs.addTab(builder(), name)
        split.addWidget(self.tabs)
        split.setStretchFactor(1, 1)
        split.setSizes([340, 1060])
        self.setCentralWidget(split)

        self.cancel_btn = button("Cancel task", self.cancel_task)
        self.cancel_btn.setEnabled(False)
        self.task_label = W.QLabel("")
        self.statusBar().addPermanentWidget(self.task_label)
        self.statusBar().addPermanentWidget(self.cancel_btn)
        self.timer = QtCore.QTimer(self, interval=100, timeout=self.refresh)
        self.timer.start()
        self._set_connected(False)

    # ------------------------------ side panel ------------------------------

    def _build_side(self):
        inner = W.QWidget()
        v = W.QVBoxLayout(inner)

        self.port = W.QComboBox()
        self.port.setEditable(True)
        self.refresh_ports()
        self.connect_btn = button("Connect", self.toggle_connection)
        conn = W.QGroupBox("Connection")
        cv = W.QVBoxLayout(conn)
        cv.addLayout(row(self.port, button("Refresh", self.refresh_ports), stretch=False))
        cv.addWidget(self.connect_btn)
        v.addWidget(conn)

        self.settings = W.QWidget()
        sv = W.QVBoxLayout(self.settings)
        sv.setContentsMargins(0, 0, 0, 0)

        self.exc = combo([("Sine", Excitation.SINE), ("PWM", Excitation.PWM),
                          ("None", Excitation.NO_EXCITATION)])
        self.amp = dspin(0, AMP_MAX_V, 1.0, 3, 0.1, " V")
        self.freq = dspin(FREQ_MIN_HZ, FREQ_GEN_MAX_HZ, 1000, 3, 100, " Hz")
        self.fmix = dspin(FREQ_MIN_HZ, FREQ_MIXER_MAX_HZ, 1000, 3, 100, " Hz")
        self.coupled = W.QCheckBox("mixer = generator (SYNC)")
        self.coupled.setChecked(True)
        self.fmix.setEnabled(False)
        self.ext = W.QCheckBox("external reference (EXT_SYNC)")
        stop = button("Stop generator", self.stop_gen)
        sv.addWidget(form("Generator and reference", [
            ("Excitation", self.exc), ("Amplitude", self.amp), ("Generator f", self.freq),
            (None, self.coupled), ("Mixer f", self.fmix), (None, self.ext), (None, stop)]))

        self.src = combo([("VIN (input)", InputSource.VIN), ("VGEN (loop)", InputSource.VGEN),
                          ("GND (zero)", InputSource.GND)])
        self.att = W.QCheckBox("attenuator ON")
        self.coup = combo([("AC", Coupling.AC), ("DC", Coupling.DC)])
        self.p1 = combo([(f"{g}×", g) for g in P1_GAIN_CODES])
        self.p2 = combo([(f"{g}×", g) for g in P2_GAIN_CODES])
        self.gain_label = W.QLabel("total 1×")
        sv.addWidget(form("Input path (AFE)", [
            ("Input", self.src), (None, self.att), ("Coupling", self.coup),
            ("PGA1", self.p1), ("PGA2", self.p2), (None, self.gain_label)]))

        sv.addWidget(button("Send all settings", self.send_all))
        v.addWidget(self.settings)
        v.addStretch(1)

        self.exc.activated.connect(lambda _: self.send(lambda li: li.set_excitation(self.exc.currentData())))
        self.amp.valueChanged.connect(lambda x: self.send(lambda li: li.set_amplitude(x)))
        self.freq.valueChanged.connect(self._freq_changed)
        self.fmix.valueChanged.connect(lambda x: self.coupled.isChecked()
                                       or self.send(lambda li: li.set_mixer_frequency(x)))
        self.coupled.clicked.connect(self._coupled_changed)
        self.ext.clicked.connect(lambda on: self.send(lambda li: li.set_ext_sync(on)))
        self.src.activated.connect(lambda _: self._send_input())
        self.att.clicked.connect(lambda _: self._send_input())
        self.coup.activated.connect(lambda _: self.send(lambda li: li.set_coupling(self.coup.currentData())))
        for c in (self.p1, self.p2):
            c.activated.connect(lambda _: self._send_gain())

        area = W.QScrollArea()
        area.setWidget(inner)
        area.setWidgetResizable(True)
        area.setMinimumWidth(330)
        return area

    def refresh_ports(self):
        current = self.port.currentText()
        self.port.clear()
        try:
            self.port.addItems(list_ports())
        except ImportError:
            pass
        self.port.addItem(SIM)
        if current:
            self.port.setCurrentText(current)

    def _send_input(self):
        self.send(lambda li: li.set_input(self.src.currentData(), self.att.isChecked()))

    def _send_gain(self):
        p1, p2 = self.p1.currentData(), self.p2.currentData()
        self.gain_label.setText(f"total {p1 * p2}×")
        self.send(lambda li: li.set_gain(p1, p2))

    def _freq_changed(self, f):
        if self.coupled.isChecked():
            self.fmix.blockSignals(True)
            self.fmix.setValue(f)
            self.fmix.blockSignals(False)
            self.send(lambda li: li.set_frequency(f))
        else:
            self.send(lambda li: li.set_gen_frequency(f))

    def _coupled_changed(self, on):
        self.fmix.setEnabled(not on)
        if on:
            self.fmix.blockSignals(True)
            self.fmix.setValue(self.freq.value())
            self.fmix.blockSignals(False)
        st = self.state()
        self.send(lambda li: self.apply_frequency(li, st))

    def stop_gen(self):
        self.exc.setCurrentIndex(self.exc.findData(Excitation.NO_EXCITATION))
        self.send(lambda li: li.stop_generator())

    def state(self) -> dict:
        """Migawka panelu (czytana w watku GUI, uzywana takze przez zadania w tle)."""
        return {"exc": self.exc.currentData(), "amp": self.amp.value(), "f": self.freq.value(),
                "fmix": self.fmix.value(), "coupled": self.coupled.isChecked(),
                "ext": self.ext.isChecked(), "src": self.src.currentData(), "att": self.att.isChecked(),
                "coup": self.coup.currentData(), "p1": self.p1.currentData(), "p2": self.p2.currentData()}

    @staticmethod
    def apply_frequency(li, s):
        li.set_gen_mixer_sync(s["coupled"])
        if s["coupled"]:
            li.set_frequency(s["f"])
        else:
            li.set_gen_frequency(s["f"])
            li.set_mixer_frequency(s["fmix"])

    def apply_state(self, li, s):
        li.set_excitation(s["exc"])
        li.set_amplitude(s["amp"])
        li.set_ext_sync(s["ext"])
        self.apply_frequency(li, s)
        li.set_coupling(s["coup"])
        li.set_gain(s["p1"], s["p2"])
        li.set_input(s["src"], s["att"])

    def send(self, fn):
        if not self.bench or self.worker:
            return
        try:
            fn(self.bench.li)
        except Exception as e:
            self.log(f"ERROR: {e}")
            self.statusBar().showMessage(str(e), 8000)

    def send_all(self):
        st = self.state()
        self.send(lambda li: self.apply_state(li, st))

    # ------------------------------- connection -------------------------------

    def toggle_connection(self):
        if self.bench:
            self.disconnect_bench()
            return
        port = self.port.currentText().strip()
        try:
            self.bench = Bench.open_sim() if port == SIM else Bench.open(port)
        except Exception as e:
            W.QMessageBox.critical(self, "Cannot connect", str(e))
            return
        self.bench.li.on_tx = lambda cmd, fr: self.sig.log.emit(f"TX {cmd.name:<20} {fr.hex(' ')}")
        self.seen = self.rec_count = 0
        self._set_connected(True)
        self.send_all()
        self.log(f"connected: {port}")

    def disconnect_bench(self):
        self.cancel_task()
        if self.worker:
            self.worker.join(3)
            self.worker = None
        self.stop_recording()
        if self.bench:
            self.bench.close()
            self.bench = None
        self._set_connected(False)
        self.log("disconnected")

    def _set_connected(self, on):
        self.connect_btn.setText("Disconnect" if on else "Connect")
        self.port.setEnabled(not on)
        busy = self.worker is not None
        self.settings.setEnabled(on and not busy)
        for b in self.start_buttons:
            b.setEnabled(on and not busy)

    # ------------------------------ background tasks -----------------------------

    def start_task(self, name, fn, done=None, progress=None):
        if not self.bench or self.worker:
            return
        bench, state = self.bench, self.state()
        bench.cancel.clear()
        self.on_done, self.on_progress = done, progress

        def run():
            result = error = None
            try:
                result = fn(bench)
            except Exception as e:
                error = e
            if not bench.cancel.is_set() or isinstance(error, Cancelled):
                try:
                    self.apply_state(bench.li, state)
                except Exception as e:
                    error = error or e
            self.sig.done.emit(result, error)

        self.worker = threading.Thread(target=run, daemon=True)
        self.task_label.setText(f"running: {name}…")
        self.cancel_btn.setEnabled(True)
        self._set_connected(True)
        self.log(f"== start: {name}")
        self.worker.start()

    def _task_done(self, result, error):
        if not self.worker:
            return
        self.worker = None
        self.task_label.setText("")
        self.cancel_btn.setEnabled(False)
        if self.bench:
            self.bench.cancel.clear()
        self._set_connected(self.bench is not None)
        if isinstance(error, Cancelled):
            self.log("== cancelled (a CALIBRATE running in firmware will finish on its own)")
        elif error:
            self.log(f"== ERROR: {error}")
            W.QMessageBox.warning(self, "Error", str(error))
        else:
            self.log("== done")
            if self.on_done:
                self.on_done(result)

    def cancel_task(self):
        if self.bench and self.worker:
            self.bench.cancel.set()

    def start_button(self, text, slot):
        b = button(text, slot)
        self.start_buttons.append(b)
        return b

    # -------------------------------- live ---------------------------------

    def _tab_live(self):
        page = W.QWidget()
        v = W.QVBoxLayout(page)
        big = W.QHBoxLayout()
        self.readout = {}
        for key, title in (("mag", "|Z|"), ("ph", "phase"), ("x", "X"), ("y", "Y")):
            box = W.QGroupBox(title)
            lv = W.QVBoxLayout(box)
            val, sub = W.QLabel("—"), W.QLabel(" ")
            val.setFont(QtGui.QFont("Consolas", 22))
            sub.setStyleSheet("color: gray")
            lv.addWidget(val)
            lv.addWidget(sub)
            big.addWidget(box)
            self.readout[key] = (val, sub)
        v.addLayout(big)

        self.window_s = dspin(1, 600, 30, 0, 5, " s")
        self.avg_s = dspin(0.1, 60, 1, 1, 0.5, " s")
        self.pause = W.QCheckBox("pause")
        self.use_swcal = W.QCheckBox("software correction")
        self.use_swcal.setEnabled(False)
        self.rate_label = W.QLabel("")
        v.addLayout(row("window", self.window_s, "averaging", self.avg_s, self.pause, self.use_swcal,
                        button("Zero (tare)", self.set_tare),
                        button("Clear tare", lambda: setattr(self, "tare", 0j)),
                        button("Clear", self.clear_buffer), self.rate_label))
        self.rec_btn = button("● Record to CSV", self.toggle_recording)
        self.rec_label = W.QLabel("")
        v.addLayout(row(self.rec_btn, button("Save visible window…", self.save_window), self.rec_label))

        grid = W.QGridLayout()
        self.pl_mag = plot("Amplitude", "|Z| [V]")
        self.pl_ph = plot("Phase", "[deg]", "time [s]")
        self.pl_xy = plot("X (blue), Y (orange)", "[V]", "time [s]")
        self.pl_vec = plot("Phasor", "Y [V]", "X [V]")
        self.pl_vec.setAspectLocked(True)
        self.c_mag = self.pl_mag.plot(pen=pg.mkPen(BLUE, width=2))
        self.c_ph = self.pl_ph.plot(pen=pg.mkPen(GREEN, width=2))
        self.c_x = self.pl_xy.plot(pen=pg.mkPen(BLUE, width=2))
        self.c_y = self.pl_xy.plot(pen=pg.mkPen(ORANGE, width=2))
        self.c_trail = self.pl_vec.plot(pen=None, symbol="o", symbolSize=4, symbolPen=None,
                                        symbolBrush=GRAY)
        self.c_vec = self.pl_vec.plot(pen=pg.mkPen(BLUE, width=3))
        grid.addWidget(self.pl_mag, 0, 0)
        grid.addWidget(self.pl_vec, 0, 1)
        grid.addWidget(self.pl_ph, 1, 0)
        grid.addWidget(self.pl_xy, 1, 1)
        v.addLayout(grid, 1)
        return page

    def correct(self, z):
        note = ""
        if self.use_swcal.isChecked() and self.swcal is not None:
            f = self.freq.value()
            if self.coupled.isChecked() and self.swcal.freqs[0] <= f <= self.swcal.freqs[-1]:
                z = self.swcal.apply(np.full(len(z), f), z)
                note = "corrected"
            else:
                note = "correction INACTIVE (f outside the grid or SYNC off)"
        if self.use_through.isChecked() and self.src.currentData() == InputSource.VIN:
            z = self.through.apply(self.freq.value(), z)
            note = (note + " through").strip()
        return z - self.tare, note

    def set_tare(self):
        arr = self.bench.buf.since(time.monotonic() - self.avg_s.value()) if self.bench else []
        if len(arr):
            self.tare = 0j
            self.tare = complex(self.correct(to_complex(arr))[0].mean())

    def clear_buffer(self):
        if self.bench:
            self.bench.buf.clear()

    def refresh(self):
        if not self.bench:
            return
        if self.bench.reader and self.bench.reader.error:
            err = self.bench.reader.error
            self.disconnect_bench()
            W.QMessageBox.warning(self, "Connection lost", err)
            return
        self._record_new()
        if self.pause.isChecked():
            return
        now = time.monotonic()
        arr = self.bench.buf.since(now - self.window_s.value())
        if not len(arr):
            self.rate_label.setText("no stream data")
            for val, sub in self.readout.values():
                val.setText("—")
                sub.setText(" ")
            return
        z, note = self.correct(to_complex(arr))
        t = arr[:, 0] - now
        self.c_mag.setData(t, np.abs(z))
        self.c_ph.setData(t, np.degrees(np.angle(z)))
        self.c_x.setData(t, z.real)
        self.c_y.setData(t, z.imag)
        self.c_trail.setData(z.real[-200:], z.imag[-200:])
        m = z[t >= -self.avg_s.value()]
        if not len(m):
            self.rate_label.setText("stream stalled")
            return
        mean = complex(m.mean())
        self.c_vec.setData([0, mean.real], [0, mean.imag])
        for key, value, sigma, unit in (("mag", abs(mean), np.abs(m).std(), "V"),
                                        ("x", mean.real, m.real.std(), "V"),
                                        ("y", mean.imag, m.imag.std(), "V")):
            self.readout[key][0].setText(f"{value:+.5f} {unit}" if key != "mag" else f"{value:.5f} {unit}")
            self.readout[key][1].setText(f"σ = {sigma * 1000:.2f} mV")
        dph = np.degrees(np.angle(m * np.conj(mean)))
        self.readout["ph"][0].setText(f"{math.degrees(np.angle(mean)):+.2f}°")
        self.readout["ph"][1].setText(f"σ = {dph.std():.2f}°")
        recent = int((t >= -2).sum())
        self.rate_label.setText(f"{recent / 2:.0f} lines/s  {note}")

    # --- stream CSV recording ---

    STREAM_HEADER = ["t_s", "amp_uV", "phase_cdeg", "x_v", "y_v", "f_gen_hz", "f_mix_hz",
                     "input", "att", "coupling", "p1", "p2"]

    def stream_rows(self, arr, t0):
        s = self.state()
        tail = [f"{s['f']:.3f}", f"{s['fmix']:.3f}", s["src"].name, int(s["att"]), s["coup"].name,
                s["p1"], s["p2"]]
        for (t, a, p), z in zip(arr, to_complex(arr)):
            yield [f"{t - t0:.3f}", int(a), int(p), f"{z.real:.6f}", f"{z.imag:.6f}"] + tail

    def toggle_recording(self):
        if self.rec_file:
            self.stop_recording()
            return
        if not self.bench:
            return
        path, _ = W.QFileDialog.getSaveFileName(self, "Recording", stamp("stream"), "CSV (*.csv)")
        if path:
            self.start_recording(path)

    def start_recording(self, path):
        try:
            self.rec_file = open(path, "w", newline="", encoding="utf-8")
        except OSError as e:
            W.QMessageBox.warning(self, "Error", str(e))
            return
        self.rec_writer = csv.writer(self.rec_file)
        self.rec_writer.writerow(self.STREAM_HEADER)
        self.rec_count, self.rec_t0, self.rec_n = self.bench.buf.count, time.monotonic(), 0
        self.rec_btn.setText("■ Stop recording")

    def _record_new(self):
        if not self.rec_file:
            return
        arr, self.rec_count = self.bench.buf.newer(self.rec_count)
        if len(arr):
            self.rec_writer.writerows(self.stream_rows(arr, self.rec_t0))
            self.rec_file.flush()
            self.rec_n += len(arr)
        self.rec_label.setText(f"recorded {self.rec_n} lines -> {self.rec_file.name}")

    def stop_recording(self):
        if self.rec_file:
            self.rec_file.close()
            self.rec_file = self.rec_writer = None
            self.rec_btn.setText("● Record to CSV")

    def save_window(self):
        if not self.bench:
            return
        arr = self.bench.buf.since(time.monotonic() - self.window_s.value())
        path, _ = W.QFileDialog.getSaveFileName(self, "Save window", stamp("window"), "CSV (*.csv)")
        if path and len(arr):
            with open(path, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(self.STREAM_HEADER)
                w.writerows(self.stream_rows(arr, arr[0, 0]))

    # ----------------------------------- sweep --------------------------------

    def _tab_sweep(self):
        page = W.QWidget()
        h = W.QHBoxLayout(page)
        side = W.QVBoxLayout()
        self.sw_fmin = dspin(FREQ_MIN_HZ, FREQ_GEN_MAX_HZ, 700, 1, 100, " Hz")
        self.sw_fmax = dspin(FREQ_MIN_HZ, FREQ_GEN_MAX_HZ, 20000, 1, 100, " Hz")
        self.sw_points = ispin(2, 500, 25)
        self.sw_method = combo([("ratiometric (GND, VGEN, VIN)", "ratio"),
                                ("no GND (VGEN, VIN)", "nognd"),
                                ("software correction (VIN only)", "swcal")])
        self.sw_cal = W.QCheckBox("CALIBRATE before sweep")
        side.addWidget(form("Range", [("f min", self.sw_fmin), ("f max", self.sw_fmax),
                                      ("points (log)", self.sw_points), ("method", self.sw_method),
                                      (None, self.sw_cal)]))
        self.sw_win = dspin(0.2, 30, 1.0, 1, 0.5, " s")
        self.sw_min = dspin(0, 60, 1.0, 1, 0.5, " s")
        self.sw_max = dspin(1, 300, 15, 0, 5, " s")
        self.sw_tol = dspin(0.0001, 1, 0.003, 4, 0.001, " V")
        self.sw_confirm = ispin(1, 10, 2)
        side.addWidget(form("Settling (also used by software calibration)", [
            ("window", self.sw_win), ("min. wait", self.sw_min), ("max. wait", self.sw_max),
            ("drift threshold", self.sw_tol), ("confirmations", self.sw_confirm)]))
        self.th_dut = combo([("none", None), ("RC low-pass", "rc"), ("Wien", "wien")])
        self.th_r = dspin(1, 1e8, 200, 1, 100, " Ω")
        self.th_c = dspin(0.001, 1e6, 100, 3, 10, " nF")
        side.addWidget(form("Theoretical curve", [("model", self.th_dut), ("R", self.th_r),
                                                  ("C", self.th_c)]))
        for w in (self.th_r, self.th_c):
            w.valueChanged.connect(lambda _: self.draw_bode())
        self.th_dut.activated.connect(lambda _: self.draw_bode())
        self.use_through = W.QCheckBox("correct data")
        self.use_through.setEnabled(False)
        self.use_through.toggled.connect(lambda _: self.draw_bode())
        self.through_info = W.QLabel("none")
        side.addWidget(form("Path correction (through sweep)", [
            (None, button("Load through CSV…", self.load_through_csv)),
            (None, self.use_through), (None, self.through_info)]))
        side.addWidget(self.start_button("Start sweep", self.run_sweep))
        side.addWidget(button("Load sweep CSV…", self.load_sweep_csv))
        side.addWidget(button("Save CSV…", self.save_sweep))
        side.addWidget(button("Save plot PNG…", self.save_bode_png))
        side.addWidget(button("Keep as reference", self.keep_reference))
        side.addStretch(1)
        h.addLayout(side)

        right = W.QWidget()
        rv = W.QVBoxLayout(right)
        self.bode_box = right
        self.pl_bm = plot("Bode: magnitude", "|H| [dB]", logx=True)
        self.pl_bp = plot("Bode: phase", "phase [deg]", "frequency [Hz]", logx=True)
        self.pl_bp.setXLink(self.pl_bm)
        self.bode = {}
        for key, p in (("m", self.pl_bm), ("p", self.pl_bp)):
            self.bode[key] = (
                p.plot(pen=pg.mkPen(BLUE, width=2), symbol="o", symbolSize=7, symbolBrush=BLUE),
                p.plot(pen=pg.mkPen(ORANGE, width=2, style=QtCore.Qt.DashLine)),
                p.plot(pen=pg.mkPen(GRAY, width=2)),
                p.plot(pen=None, symbol="x", symbolSize=13, symbolBrush="#cf222e"))
        self.sw_info = W.QLabel("blue: measurement, orange: theory, gray: reference, "
                                "red ×: unsettled")
        rv.addWidget(self.pl_bm)
        rv.addWidget(self.pl_bp)
        rv.addWidget(self.sw_info)
        h.addWidget(right, 1)
        return page

    def sweep_config(self, method):
        s = self.state()
        cfg = SweepConfig(fmin=self.sw_fmin.value(), fmax=self.sw_fmax.value(),
                          points=self.sw_points.value(), att=s["att"], no_gnd=method == "nognd",
                          win=self.sw_win.value(), min_wait=self.sw_min.value(),
                          max_wait=self.sw_max.value(), tol=self.sw_tol.value(),
                          confirm=self.sw_confirm.value())
        if method == "swcal":
            if self.swcal is None:
                raise ValueError("no software calibration (Calibration tab)")
            cfg.swcal, cfg.ref = self.swcal, self.swcal_meta.get("amp", 1.0)
        cfg.validate()
        return cfg

    def run_sweep(self):
        method = self.sw_method.currentData()
        try:
            cfg = self.sweep_config(method)
        except ValueError as e:
            W.QMessageBox.warning(self, "Sweep", str(e))
            return
        if method == "swcal" and not self.swcal_matches():
            return
        fw_cal = self.sw_cal.isChecked() and method != "swcal"
        if self.sw_cal.isChecked() and not fw_cal:
            self.log("skipping CALIBRATE: it would invalidate the software calibration")
        state = self.state()
        self.sweep_rows = []
        self.draw_bode()

        def task(bench):
            bench.li.on_tx, keep = None, bench.li.on_tx        # bez zalewania logu
            try:
                self.apply_state(bench.li, {**state, "coupled": True, "ext": False,
                                            "f": cfg.cal_f})
                if cfg.swcal is not None:
                    bench.li.set_amplitude(cfg.ref)
                bench.sleep(0.5)
                if fw_cal:
                    do_calibration(bench, cfg, log=self.sig.log.emit)

                def progress(i, n, r):
                    self.sig.progress.emit((i, n, r))

                return run_sweep(bench, cfg, progress=progress)
            finally:
                bench.li.on_tx = keep

        def progress(item):
            i, n, r = item
            self.sweep_rows.append(r)
            self.log(sweep_line(i, n, r))
            self.task_label.setText(f"sweep {i}/{n}")
            self.draw_bode()

        self.start_task("sweep", task, progress=progress)

    def draw_bode(self, reference=None):
        if self.use_through.isChecked() and self.sweep_rows:
            top = max(r["f"] for r in self.sweep_rows)
            self.through_info.setText(self.through.describe() + (
                "\nWARNING: data extends beyond this range" if top > self.through.fmax * 1.01 else ""))
        if reference is not None:
            self.reference = reference
        ref = getattr(self, "reference", [])
        for data, idx in ((self.shown_rows(), 0), (ref, 2)):
            data = [r for r in data if np.isfinite(r["h"])]
            f = np.array([r["f"] for r in data])
            h = np.array([r["h"] for r in data], complex)
            mag = np.array([mag_db(x) for x in h])
            ph = np.degrees(np.unwrap(np.angle(h))) if len(h) else np.array([])
            self.bode["m"][idx].setData(f, mag)
            self.bode["p"][idx].setData(f, ph)
            if idx == 0:
                bad = np.array([not r["ok"] for r in data], bool)
                self.bode["m"][3].setData(f[bad], mag[bad])
                self.bode["p"][3].setData(f[bad], ph[bad])
        dut = self.th_dut.currentData()
        if dut:
            ff = np.geomspace(self.sw_fmin.value(), self.sw_fmax.value(), 300)
            hi = ideal_h(dut, ff, self.th_r.value(), self.th_c.value() * 1e-9)
            self.bode["m"][1].setData(ff, 20 * np.log10(np.abs(hi)))
            self.bode["p"][1].setData(ff, np.degrees(np.angle(hi)))
        else:
            self.bode["m"][1].setData([], [])
            self.bode["p"][1].setData([], [])

    def shown_rows(self):
        if not self.use_through.isChecked():
            return list(self.sweep_rows)
        return [{**r, "h": complex(self.through.apply(r["f"], r["h"])), "h_raw": r["h"]}
                for r in self.sweep_rows]

    def load_through_csv(self, path=None):
        if not path:
            path, _ = W.QFileDialog.getOpenFileName(self, "Through sweep", "", "CSV (*.csv)")
        if not path:
            return
        try:
            self.through = load_through(path)
        except (OSError, ValueError, KeyError, TypeError) as e:
            W.QMessageBox.warning(self, "Through", f"Cannot load: {e}")
            return
        t = self.through
        self.through_info.setText(t.describe())
        self.log("through: " + t.describe().replace("\n", ", "))
        self.use_through.setEnabled(True)
        self.use_through.setChecked(True)
        self.draw_bode()
        if t.err_db > 0.5 or t.err_deg > 3:
            W.QMessageBox.warning(self, "Through", "A single pole fits this file poorly.\n"
                                  "Are you sure this is a through sweep?\n\n" + t.describe())

    def load_sweep_csv(self, path=None):
        if self.worker:
            return
        if not path:
            path, _ = W.QFileDialog.getOpenFileName(self, "Load sweep", "", "CSV (*.csv)")
        if not path:
            return
        try:
            self.sweep_rows = read_sweep_csv(path)
        except (OSError, ValueError, KeyError, TypeError) as e:
            W.QMessageBox.warning(self, "Sweep", f"Cannot load: {e}")
            return
        f = [r["f"] for r in self.sweep_rows]
        self.sw_fmin.setValue(min(f))
        self.sw_fmax.setValue(max(f))
        self.draw_bode()

    def keep_reference(self):
        self.draw_bode(reference=self.shown_rows())

    def save_sweep(self):
        if not self.sweep_rows:
            self.statusBar().showMessage("no sweep data", 4000)
            return
        path, _ = W.QFileDialog.getSaveFileName(self, "Save sweep", stamp("bode"), "CSV (*.csv)")
        if path:
            save_sweep_csv(self.shown_rows(), path)

    def save_bode_png(self):
        path, _ = W.QFileDialog.getSaveFileName(self, "Save plot", stamp("bode", "png"), "PNG (*.png)")
        if path:
            self.bode_box.grab().save(path)

    # -------------------------------- calibration ------------------------------

    def _tab_cal(self):
        page = W.QWidget()
        h = W.QHBoxLayout(page)
        left = W.QVBoxLayout()

        self.cx = dspin(-100, 100, 1.0, 3, 0.1, " V")
        self.cy = dspin(-100, 100, 0.0, 3, 0.1, " V")
        self.cn = ispin(1, 64, 16)
        self.cs = ispin(1, 255, 150)
        left.addWidget(form("Firmware calibration (CALIBRATE), current frequency", [
            ("X ref", self.cx), ("Y ref", self.cy), ("measurement blocks", self.cn),
            ("settling blocks", self.cs), (None, self.start_button("Calibrate", self.run_fw_cal)),
            (None, self.start_button("Calibration test (4 checks)", self.run_cal_test))]))

        self.kf_min = dspin(FREQ_MIN_HZ, FREQ_GEN_MAX_HZ, 500, 1, 100, " Hz")
        self.kf_max = dspin(FREQ_MIN_HZ, FREQ_GEN_MAX_HZ, 100000, 1, 1000, " Hz")
        self.kf_n = ispin(2, 200, 25)
        self.cal_info = W.QLabel("none")
        self.cal_info.setWordWrap(True)
        left.addWidget(form("Software calibration (frequency grid)", [
            ("f min", self.kf_min), ("f max", self.kf_max), ("points", self.kf_n),
            (None, self.start_button("Measure (GND + VGEN)", self.run_sw_cal)),
            (None, button("Save JSON…", self.save_swcal)),
            (None, button("Load JSON…", self.load_swcal)),
            ("active", self.cal_info)]))
        left.addStretch(1)
        h.addLayout(left)

        right = W.QVBoxLayout()
        self.pl_cg = plot("Software calibration: |G|", "|G|", logx=True)
        self.pl_cp = plot("G phase", "[deg]", logx=True)
        self.pl_co = plot("|offset|", "[mV]", "frequency [Hz]", logx=True)
        self.c_cal = [p.plot(pen=pg.mkPen(BLUE, width=2), symbol="o", symbolSize=6, symbolBrush=BLUE)
                      for p in (self.pl_cg, self.pl_cp, self.pl_co)]
        for p in (self.pl_cg, self.pl_cp, self.pl_co):
            right.addWidget(p)
        h.addLayout(right, 1)
        return page

    def run_fw_cal(self):
        x, y, n, settle = self.cx.value(), self.cy.value(), self.cn.value(), self.cs.value()
        state = self.state()
        if not state["coupled"] or state["exc"] == Excitation.NO_EXCITATION:
            W.QMessageBox.warning(self, "Calibration", "Enable excitation and SYNC (mixer = generator).")
            return

        def task(bench):
            self.sig.log.emit("CALIBRATE: the stream will go silent during calibration")
            elapsed = bench.calibrate(x, y, n, settle)
            if elapsed is None:
                raise RuntimeError("stream did not resume after calibration (timeout)")
            self.sig.log.emit(f"calibration took {elapsed:.1f} s")

        self.start_task("CALIBRATE", task)

    def run_cal_test(self):
        s = self.state()
        cfg = CalTestConfig(freq=s["f"], amp=s["amp"], xref=self.cx.value(), yref=self.cy.value(),
                            n=self.cn.value(), settle=self.cs.value(), att=s["att"],
                            coupling=s["coup"].name.lower())

        def task(bench):
            bench.li.set_gen_mixer_sync(True)
            return calibration_selftest(bench, cfg, log=self.sig.log.emit)

        def done(checks):
            text = "\n".join(f"{'OK  ' if ok else 'FAIL'}  {name} {d}" for name, ok, d in checks)
            W.QMessageBox.information(self, "Calibration test",
                                      f"{sum(c[1] for c in checks)}/{len(checks)} OK\n\n{text}")

        self.tabs.setCurrentIndex(4)
        self.start_task("calibration test", task, done=done)

    def run_sw_cal(self):
        s = self.state()
        if s["amp"] <= 0 or s["exc"] == Excitation.NO_EXCITATION:
            W.QMessageBox.warning(self, "Calibration", "Enable excitation (amplitude > 0).")
            return
        fmin, fmax, n = self.kf_min.value(), self.kf_max.value(), self.kf_n.value()
        if fmin >= fmax:
            W.QMessageBox.warning(self, "Calibration", "f min must be below f max.")
            return
        freqs = np.geomspace(fmin, fmax, n)
        freqs[0], freqs[-1] = fmin, fmax
        settle = (self.sw_win.value(), self.sw_min.value(), self.sw_max.value(),
                  self.sw_tol.value(), self.sw_confirm.value())

        def task(bench):
            li = bench.li
            li.on_tx, keep = None, li.on_tx
            try:
                self.apply_state(li, {**s, "coupled": True, "ext": False, "f": fmin})
                off, gain, unsettled = [], [], 0
                for i, f in enumerate(freqs, 1):
                    li.set_frequency(float(f))
                    z = {}
                    for src in (InputSource.GND, InputSource.VGEN):
                        li.set_input(src, s["att"])
                        z[src], ok = bench.settled_mean(*settle)
                        unsettled += not ok
                    off.append(z[InputSource.GND])
                    g = (z[InputSource.VGEN] - z[InputSource.GND]) / s["amp"]
                    if abs(g) < 1e-6:
                        raise RuntimeError(f"no signal in the VGEN loop at {f:.0f} Hz")
                    gain.append(g)
                    self.sig.progress.emit((i, len(freqs), f))
                return Calibration(freqs, off, gain), unsettled
            finally:
                li.on_tx = keep

        def progress(item):
            i, total, f = item
            self.task_label.setText(f"calibration {i}/{total} ({f:.0f} Hz)")

        def done(result):
            cal, unsettled = result
            if unsettled:
                self.log(f"WARNING: {unsettled} measurements did not settle")
            meta = {"amp": s["amp"], "att": s["att"], "coupling": s["coup"].name,
                    "p1": s["p1"], "p2": s["p2"], "excitation": s["exc"].name}
            self.set_swcal(cal, meta)

        self.start_task("software calibration", task, done=done, progress=progress)

    def set_swcal(self, cal, meta):
        self.swcal, self.swcal_meta = cal, meta
        self.use_swcal.setEnabled(True)
        self.cal_info.setText(f"{cal.freqs[0]:g}–{cal.freqs[-1]:g} Hz, {len(cal.freqs)} pts; "
                              + ", ".join(f"{k}={v}" for k, v in meta.items()))
        for curve, y in zip(self.c_cal, (np.abs(cal.gain), np.degrees(np.unwrap(np.angle(cal.gain))),
                                         np.abs(cal.offset) * 1000)):
            curve.setData(cal.freqs, y)

    def swcal_matches(self) -> bool:
        s, m = self.state(), self.swcal_meta
        now = {"att": s["att"], "coupling": s["coup"].name, "p1": s["p1"], "p2": s["p2"],
               "excitation": s["exc"].name}
        diff = [f"{k}: calibration {m[k]}, panel {v}" for k, v in now.items() if k in m and m[k] != v]
        if not diff:
            return True
        return W.QMessageBox.question(self, "Different path settings", "\n".join(diff)
                                      + "\n\nUse anyway?") == W.QMessageBox.Yes

    def save_swcal(self):
        if self.swcal is None:
            return
        path, _ = W.QFileDialog.getSaveFileName(self, "Save calibration", stamp("cal", "json"),
                                                "JSON (*.json)")
        if path:
            self.write_swcal(path)

    def write_swcal(self, path):
        self.swcal.save(path)
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        d["meta"] = self.swcal_meta
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(d, fh)

    def load_swcal(self, path=None):
        if not path:
            path, _ = W.QFileDialog.getOpenFileName(self, "Load calibration", "", "JSON (*.json)")
        if not path:
            return
        try:
            cal = Calibration.load(path)
            with open(path, encoding="utf-8") as fh:
                meta = json.load(fh).get("meta", {})
        except (OSError, ValueError, KeyError, TypeError) as e:
            W.QMessageBox.warning(self, "Error", f"Cannot load: {e}")
            return
        self.set_swcal(cal, meta)

    # ----------------------------------- drift ---------------------------------

    def _tab_drift(self):
        page = W.QWidget()
        v = W.QVBoxLayout(page)
        self.dr_freqs = W.QLineEdit("1000 1209.1 2924 7071 10000 17100 41352 100000")
        self.dr_dur = dspin(2, 600, 15, 0, 5, " s")
        self.dr_wait = dspin(0, 120, 6, 0, 1, " s")
        self.dr_sync = W.QCheckBox("SYNC enabled")
        self.dr_sync.setChecked(True)
        v.addLayout(row("frequencies [Hz]", self.dr_freqs, stretch=False))
        v.addLayout(row("recording", self.dr_dur, "settling", self.dr_wait, self.dr_sync,
                        self.start_button("Start test (mux = VGEN)", self.run_drift),
                        button("Save CSV…", self.save_drift)))
        self.dr_table = W.QTableWidget(0, 5)
        self.dr_table.setHorizontalHeaderLabels(["f [Hz]", "|Z| [V]", "df [mHz]", "phase rms [deg]", "result"])
        self.dr_table.horizontalHeader().setStretchLastSection(True)
        self.dr_table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.pl_dr = plot("Phase over time (select a row)", "phase [deg]", "time [s]")
        self.c_dr = self.pl_dr.plot(pen=pg.mkPen(GREEN, width=2))
        self.dr_table.itemSelectionChanged.connect(self.show_drift)
        v.addWidget(self.dr_table, 1)
        v.addWidget(self.pl_dr, 1)
        return page

    def run_drift(self):
        try:
            freqs = [float(x) for x in self.dr_freqs.text().replace(";", " ").split()]
            if not freqs or not all(FREQ_MIN_HZ <= f <= FREQ_GEN_MAX_HZ for f in freqs):
                raise ValueError(f"frequencies must be within {FREQ_MIN_HZ:g}..{FREQ_GEN_MAX_HZ:g} Hz")
        except ValueError as e:
            W.QMessageBox.warning(self, "Drift", str(e))
            return
        s = self.state()
        sync, dur, wait = self.dr_sync.isChecked(), self.dr_dur.value(), self.dr_wait.value()
        self.drift_rows = []
        self.dr_table.setRowCount(0)

        def task(bench):
            self.apply_state(bench.li, {**s, "coupled": True, "ext": False, "f": freqs[0],
                                        "src": InputSource.VGEN})
            bench.li.set_gen_mixer_sync(sync)
            run_drift(bench, freqs, dur, wait, progress=lambda f, r: self.sig.progress.emit(r))

        def progress(r):
            self.drift_rows.append(r)
            i = self.dr_table.rowCount()
            self.dr_table.insertRow(i)
            for j, text in enumerate((f"{r['f']:.1f}", f"{r['amp']:.3f}", f"{r['df_mhz']:+.2f}",
                                      f"{r['phase_rms_deg']:.1f}", verdict(r))):
                self.dr_table.setItem(i, j, W.QTableWidgetItem(text))
            self.dr_table.selectRow(i)

        self.start_task("drift test", task, progress=progress)

    def show_drift(self):
        i = self.dr_table.currentRow()
        if 0 <= i < len(self.drift_rows):
            r = self.drift_rows[i]
            self.c_dr.setData(r["t"], r["phase_deg"])

    def save_drift(self):
        if not self.drift_rows:
            return
        path, _ = W.QFileDialog.getSaveFileName(self, "Save drift", stamp("drift"), "CSV (*.csv)")
        if path:
            with open(path, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["f_hz", "amp_v", "df_mhz", "deg_per_s", "phase_rms_deg", "amp_rel_std",
                            "n", "verdict"])
                for r in self.drift_rows:
                    w.writerow([r["f"], f"{r['amp']:.6f}", f"{r['df_mhz']:.3f}", f"{r['deg_per_s']:.4f}",
                                f"{r['phase_rms_deg']:.3f}", f"{r['amp_rel_std']:.5f}", r["n"],
                                verdict(r)])

    # ----------------------------------- log ----------------------------------

    def _tab_log(self):
        self.logbox = W.QPlainTextEdit()
        self.logbox.setReadOnly(True)
        self.logbox.setMaximumBlockCount(5000)
        self.logbox.setFont(QtGui.QFont("Consolas", 10))
        return self.logbox

    def log(self, text):
        self.logbox.appendPlainText(f"{datetime.now():%H:%M:%S}  {text}")

    def closeEvent(self, ev):
        if self.bench:
            self.disconnect_bench()
        ev.accept()


def make_app():
    app = W.QApplication.instance() or W.QApplication(sys.argv)
    app.setStyle("Fusion")
    pal = app.style().standardPalette()
    app.setPalette(pal)
    pg.setConfigOptions(antialias=True, background="w", foreground="#333")
    return app


def main() -> int:
    app = make_app()
    win = Main()
    win.show()
    if "--sim" in sys.argv:
        win.port.setCurrentText(SIM)
        win.toggle_connection()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

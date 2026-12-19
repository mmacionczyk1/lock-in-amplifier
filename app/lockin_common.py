from __future__ import annotations

import csv
import math
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable, Optional

import numpy as np

from lockin_api import Coupling, Excitation, InputSource, LockIn, default_port


class Cancelled(Exception):
    pass

class NoData(RuntimeError):
    pass


# =============================== strumien ===================================

def parse_line(line: bytes):
    parts = line.split()
    if len(parts) != 2:
        return None
    try:
        amp, ph = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    if amp < 0 or not 0 <= ph <= 36000:
        return None
    return amp, ph


def to_xy(amp_uv: int, ph_cdeg: int):
    th = math.radians(ph_cdeg / 100.0 - 180.0)
    a = amp_uv / 1_000_000.0
    return a * math.cos(th), a * math.sin(th)


def to_complex(arr: np.ndarray) -> np.ndarray:
    return (arr[:, 1] / 1_000_000.0) * np.exp(1j * np.radians(arr[:, 2] / 100.0 - 180.0))


class StreamBuffer:
    def __init__(self, maxlen: int = 200_000):
        self._d: deque = deque(maxlen=maxlen)
        self._lock = threading.Lock()
        self.count = 0

    def push(self, amp_uv: int, ph_cdeg: int, t: Optional[float] = None) -> None:
        with self._lock:
            self._d.append((time.monotonic() if t is None else t, amp_uv, ph_cdeg))
            self.count += 1

    def since(self, t0: float) -> np.ndarray:
        out = []
        with self._lock:
            for item in reversed(self._d):
                if item[0] < t0:
                    break
                out.append(item)
        out.reverse()
        return np.array(out, dtype=float).reshape(-1, 3)

    def newer(self, last_count: int):
        with self._lock:
            k = min(self.count - last_count, len(self._d))
            out = [self._d[i] for i in range(len(self._d) - k, len(self._d))]
            count = self.count
        return np.array(out, dtype=float).reshape(-1, 3), count

    def clear(self) -> None:
        with self._lock:
            self._d.clear()


class StreamReader(threading.Thread):
    def __init__(self, ser, buf: StreamBuffer):
        super().__init__(daemon=True, name="StreamReader")
        self.ser, self.buf = ser, buf
        self._halt = threading.Event()
        self.error: Optional[str] = None
        self.bad_lines = 0

    def halt(self) -> None:
        self._halt.set()

    def run(self) -> None:
        pending, skip_first = b"", True
        while not self._halt.is_set():
            try:
                data = self.ser.read(self.ser.in_waiting or 1)
            except Exception as e:
                if not self._halt.is_set():
                    self.error = f"{type(e).__name__}: {e}"
                return
            if not data:
                continue
            pending += data
            if len(pending) > 4096 and b"\n" not in pending:
                pending = b""
            *lines, pending = pending.split(b"\n")
            t = time.monotonic()
            for line in lines:
                if skip_first:
                    skip_first = False
                    continue
                p = parse_line(line)
                if p:
                    self.buf.push(p[0], p[1], t)
                else:
                    self.bad_lines += 1


def summarize(arr: np.ndarray, duration: float) -> dict:
    if len(arr) < 5:
        raise NoData(f"too little data ({len(arr)} lines in {duration:.1f} s): "
                     "no stream from the board or a different line format")
    z = to_complex(arr)
    return {"n": len(z), "rate": len(z) / duration, "z": complex(z.mean()),
            "x": float(z.real.mean()), "y": float(z.imag.mean()),
            "sx": float(z.real.std()), "sy": float(z.imag.std())}


def fmt(s: dict) -> str:
    return (f"x={s['x']:+.3f} V  y={s['y']:+.3f} V  "
            f"(sigma {s['sx'] * 1000:.1f}/{s['sy'] * 1000:.1f} mV, {s['rate']:.0f} lines/s)")


# ================================= Bench ====================================

class Bench:
    def __init__(self, li, buf: StreamBuffer, reader: Optional[StreamReader] = None):
        self.li, self.buf, self.reader = li, buf, reader
        self.cancel = threading.Event()

    @classmethod
    def open(cls, port: str) -> "Bench":
        li = LockIn(port, flush_input=False)
        buf = StreamBuffer()
        reader = StreamReader(li.ser, buf)
        reader.start()
        return cls(li, buf, reader)

    @classmethod
    def open_sim(cls, **kw) -> "Bench":
        from lockin_sim import SimLockIn
        buf = StreamBuffer()
        li = SimLockIn(buf, **kw)
        li.start()
        return cls(li, buf, None)

    def close(self) -> None:
        self.cancel.set()
        if self.reader:
            self.reader.halt()
            self.reader.join(1.5)
        self.li.close()

    def sleep(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while True:
            if self.cancel.is_set():
                raise Cancelled()
            if self.reader is not None and self.reader.error:
                raise ConnectionError(self.reader.error)
            left = end - time.monotonic()
            if left <= 0:
                return
            time.sleep(min(left, 0.05))

    def record(self, seconds: float) -> np.ndarray:
        t0 = time.monotonic()
        self.sleep(seconds)
        return self.buf.since(t0)

    def measure(self, seconds: float) -> dict:
        return summarize(self.record(seconds), seconds)

    def settled_mean(self, win: float, min_wait: float, max_wait: float,
                     tol: float, confirm: int = 2):
        t0 = time.monotonic()
        self.sleep(min_wait)
        prev, cur, streak = None, None, 0
        while True:
            try:
                cur = self.measure(win)
            except NoData:
                cur = None
            if cur is not None and prev is not None:
                close = abs(cur["x"] - prev["x"]) < tol and abs(cur["y"] - prev["y"]) < tol
                streak = streak + 1 if close else 0
            if streak >= confirm:
                return cur["z"], True
            if time.monotonic() - t0 > max_wait:
                if cur is None:
                    raise NoData("no stream while waiting for the signal to settle")
                return cur["z"], False
            if cur is not None:
                prev = cur

    def calibrate(self, x_ref: float, y_ref: float, n: int = 16, settle: int = 150,
                  timeout: float = 300.0) -> Optional[float]:
        t0 = time.monotonic()
        self.li.calibrate(x_ref, y_ref, n, settle)
        self.sleep(0.15)
        while time.monotonic() - t0 < timeout:
            arr = self.buf.since(t0 + 0.15)
            if len(arr) >= 2:
                return float(arr[1, 0] - t0)
            self.sleep(0.05)
        return None


def add_connection_args(ap) -> None:
    ap.add_argument("port", nargs="?", default=default_port())
    ap.add_argument("--sim", action="store_true", help="use the simulator instead of the board")
    ap.add_argument("--sim-tau", type=float, default=0.8, help="simulator path settling time constant [s]")


def open_bench(args) -> Bench:
    return Bench.open_sim(tau=args.sim_tau) if args.sim else Bench.open(args.port)


# =============================== sweep ======================================

def ideal_h(dut: str, f, r: float, c: float):
    w = 2 * np.pi * np.asarray(f, dtype=float)
    if dut == "rc":
        return 1 / (1 + 1j * w * r * c)
    x = w * r * c
    return 1 / (3 + 1j * (x - 1 / x))


def mag_db(h: complex) -> float:
    a = abs(h)
    return 20 * math.log10(a) if math.isfinite(a) and a > 0 else float("nan")


def phase_deg(h: complex) -> float:
    return math.degrees(np.angle(h)) if np.isfinite(h) else float("nan")


@dataclass
class SweepConfig:
    fmin: float = 700.0
    fmax: float = 20000.0
    points: int = 25
    att: bool = False
    no_gnd: bool = False
    win: float = 1.0
    min_wait: float = 1.0
    max_wait: float = 15.0
    tol: float = 0.003
    confirm: int = 2
    calibrate: bool = True
    cal_freq: float = 0.0
    ref: float = 1.0
    cal_n: int = 16
    cal_settle: int = 150
    mux_wait: float = 5.0
    swcal: object = None

    def validate(self) -> None:
        from lockin_api import FREQ_GEN_MAX_HZ, FREQ_MIN_HZ
        if not FREQ_MIN_HZ <= self.fmin < self.fmax <= FREQ_GEN_MAX_HZ:
            raise ValueError(f"required: {FREQ_MIN_HZ:g} <= fmin < fmax <= {FREQ_GEN_MAX_HZ:g} Hz")
        if self.points < 2:
            raise ValueError("points >= 2")
        if self.cal_freq and not self.fmin <= self.cal_freq <= self.fmax:
            raise ValueError("cal_freq outside the sweep range")

    @property
    def cal_f(self) -> float:
        return self.cal_freq if self.cal_freq > 0 else math.sqrt(self.fmin * self.fmax)


def do_calibration(bench: Bench, cfg: SweepConfig, log: Callable[[str], None] = print) -> float:
    f = cfg.cal_f
    log(f"== calibration at {f:.0f} Hz (VGEN amplitude -> {cfg.ref:g} V) ==")
    bench.li.set_gen_mixer_sync(True)
    bench.li.set_frequency(f)
    bench.li.set_input(InputSource.VIN, attenuator=cfg.att)   # tu mux ma wrocic po kalibracji
    bench.sleep(cfg.mux_wait)
    elapsed = bench.calibrate(cfg.ref, 0.0, cfg.cal_n, cfg.cal_settle, timeout=300)
    if elapsed is None:
        raise RuntimeError("stream did not resume after calibration (timeout)")
    log(f"  done in {elapsed:.1f} s")
    return elapsed


def run_sweep(bench: Bench, cfg: SweepConfig,
              progress: Optional[Callable[[int, int, dict], None]] = None) -> list:
    """H(f) = (Z_vin - Z_gnd) / (Z_vgen - Z_gnd)"""
    cfg.validate()
    bench.li.set_gen_mixer_sync(True)
    srcs = [("gnd", InputSource.GND), ("vgen", InputSource.VGEN), ("vin", InputSource.VIN)]
    if cfg.no_gnd:
        srcs = srcs[1:]
    freqs = np.geomspace(cfg.fmin, cfg.fmax, cfg.points)
    freqs[0], freqs[-1] = cfg.fmin, cfg.fmax
    if cfg.swcal is not None:
        srcs = [("vin", InputSource.VIN)]
        if cfg.fmin < cfg.swcal.freqs[0] or cfg.fmax > cfg.swcal.freqs[-1]:
            raise ValueError(f"sweep extends beyond the calibration grid "
                             f"{cfg.swcal.freqs[0]:g}..{cfg.swcal.freqs[-1]:g} Hz")
    rows = []
    for i, f in enumerate(freqs, 1):
        bench.li.set_frequency(float(f))
        bench.sleep(0.2)
        z, ok = {}, True
        for name, src in srcs:
            bench.li.set_input(src, attenuator=cfg.att)
            z[name], s_ok = bench.settled_mean(cfg.win, cfg.min_wait, cfg.max_wait, cfg.tol, cfg.confirm)
            ok &= s_ok
        if cfg.swcal is not None:
            h = cfg.swcal.apply(float(f), z["vin"]) / cfg.ref
        else:
            z_gnd = z.get("gnd", 0j)
            ref = z["vgen"] - z_gnd
            h = (z["vin"] - z_gnd) / ref if abs(ref) > 1e-6 else complex(math.nan, math.nan)
        row = {"f": float(f), "h": h, "ok": bool(ok), "z": z}
        rows.append(row)
        if progress:
            progress(i, len(freqs), row)
    return rows


def sweep_line(i: int, n: int, row: dict) -> str:
    return (f"[{i:2d}/{n}] {row['f']:9.1f} Hz  |H| = {mag_db(row['h']):+7.2f} dB  "
            f"phase = {phase_deg(row['h']):+7.1f} deg{'' if row['ok'] else '  (UNSETTLED)'}")


def save_sweep_csv(rows: list, path: str) -> None:
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        names = ("gnd", "vgen", "vin")
        w.writerow(["f_hz", "mag_db", "phase_deg", "h_re", "h_im", "settled"]
                   + [f"{n}_{c}_v" for n in names for c in ("x", "y")] + ["h_raw_re", "h_raw_im"])
        for r in rows:
            h = r["h"]
            w.writerow([f"{r['f']:.3f}", f"{mag_db(h):.4f}", f"{phase_deg(h):.3f}",
                        f"{h.real:.6f}", f"{h.imag:.6f}", int(r["ok"])]
                       + [v for n in names for v in
                          ((f"{r['z'][n].real:.6f}", f"{r['z'][n].imag:.6f}") if n in r["z"] else ("", ""))]
                       + ([f"{r['h_raw'].real:.6f}", f"{r['h_raw'].imag:.6f}"] if "h_raw" in r else ["", ""]))


# ================================ dryf ======================================

def analyze_drift(arr: np.ndarray) -> dict:
    if len(arr) < 20:
        raise NoData(f"too little data ({len(arr)} lines)")
    z = to_complex(arr)
    T = float(arr[-1, 0] - arr[0, 0])
    if T <= 0:
        raise NoData("zero recording time")
    t = np.linspace(0.0, T, len(z))
    amp = np.abs(z)
    ph = np.unwrap(np.angle(z))
    slope, icpt = np.polyfit(t, ph, 1)
    resid = ph - (slope * t + icpt)
    m = float(amp.mean())
    return {"df_mhz": slope / (2 * np.pi) * 1000.0, "deg_per_s": math.degrees(slope),
            "amp": m, "amp_rel_std": float(amp.std() / m) if m > 0 else float("inf"),
            "phase_rms_deg": math.degrees(float(resid.std())), "n": len(z),
            "t": t, "phase_deg": np.degrees(ph)}


def verdict(r: dict) -> str:
    if r["phase_rms_deg"] > 20 or r["amp_rel_std"] > 0.2:
        return "OUT OF SYNC (erratic phase/amplitude)"
    if abs(r["df_mhz"]) < 1.0 and r["phase_rms_deg"] < 2.0:
        return "SYNCHRONIZED"
    return f"DRIFT {r['df_mhz']:+.1f} mHz = {r['deg_per_s']:+.1f} deg/s"


def run_drift(bench: Bench, freqs, dur: float = 15.0, wait: float = 6.0, mixer: bool = True,
              progress: Optional[Callable[[float, dict], None]] = None) -> list:
    out = []
    for f in freqs:
        bench.li.set_frequency(float(f), mixer=mixer)
        bench.sleep(wait)
        r = analyze_drift(bench.record(dur))
        r["f"] = float(f)
        out.append(r)
        if progress:
            progress(float(f), r)
    return out


# ========================= test calib ===================

@dataclass
class CalTestConfig:
    freq: float = 1000.0
    amp: float = 1.0
    xref: float = 1.0
    yref: float = 1.0
    n: int = 16
    settle: int = 250
    mux_wait: float = 5.0
    meas: float = 3.0
    tol: float = 0.03
    att: bool = False
    coupling: str = "ac"


def calibration_selftest(bench: Bench, cfg: CalTestConfig,
                         log: Callable[[str], None] = print) -> list:
    li, checks = bench.li, []

    def check(name: str, ok: bool, detail: str = ""):
        checks.append((name, bool(ok), detail))
        log(f"  [{'OK' if ok else 'FAIL'}] {name} {detail}")

    li.set_excitation(Excitation.SINE)
    li.set_frequency(cfg.freq)
    li.set_amplitude(cfg.amp)
    li.set_coupling(Coupling[cfg.coupling.upper()])
    bench.sleep(0.5)

    def at(src: InputSource) -> dict:
        li.set_input(src, attenuator=cfg.att)
        bench.sleep(cfg.mux_wait)
        return bench.measure(cfg.meas)

    log("== before calibration ==")
    gnd0, vgen0 = at(InputSource.GND), at(InputSource.VGEN)
    log(f"  GND : {fmt(gnd0)}\n  VGEN: {fmt(vgen0)}")
    dx, dy = vgen0["x"] - gnd0["x"], vgen0["y"] - gnd0["y"]
    log(f"  VGEN-GND difference: dx={dx:+.3f} V  dy={dy:+.3f} V")
    if abs(dx) < 0.05 or abs(dy) < 0.05:
        log("  WARNING: one channel barely sees the VGEN signal. The per-channel gain divides\n"
            "          by this difference, so calibration may fail or give a huge gain.")

    li.set_input(InputSource.GND, attenuator=cfg.att)      # znane zrodlo, do ktorego mux ma wrocic
    bench.sleep(cfg.mux_wait)
    dt = 1.0 / bench.measure(1.0)["rate"]

    log("== calibration ==")
    expected = (2 * (cfg.settle + cfg.n) + 1) * dt
    elapsed = bench.calibrate(cfg.xref, cfg.yref, cfg.n, cfg.settle, timeout=max(60.0, 3 * expected))
    if elapsed is None:
        check("stream resumed after calibration", False, "(timeout - calibration hung?)")
        return checks
    check("stream goes silent during calibration", elapsed > 0.5 * expected,
          f"(silence {elapsed:.2f} s, expected about {expected:.2f} s)")

    log("== after calibration ==")
    bench.sleep(cfg.mux_wait)
    post = bench.measure(cfg.meas)
    check("mux restored (GND)", math.hypot(post["x"], post["y"]) < cfg.tol, f"({fmt(post)})")
    gnd1 = at(InputSource.GND)
    check("GND ~ (0, 0)", math.hypot(gnd1["x"], gnd1["y"]) < cfg.tol, f"({fmt(gnd1)})")
    vgen1 = at(InputSource.VGEN)
    ref_mag, mag = math.hypot(cfg.xref, cfg.yref), math.hypot(vgen1["x"], vgen1["y"])
    check("|VGEN| ~ |(xref, yref)|", abs(mag - ref_mag) < max(cfg.tol, 0.03 * ref_mag),
          f"(got {mag:.3f} V at {vgen1['x']:+.3f}/{vgen1['y']:+.3f}, expected {ref_mag:.3f} V)")
    li.set_input(InputSource.VIN, attenuator=cfg.att)
    return checks

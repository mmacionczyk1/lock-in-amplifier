import csv
import math
from dataclasses import dataclass

import numpy as np


def read_sweep_csv(path: str) -> list:
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        for d in csv.DictReader(fh):
            re, im = ("h_raw_re", "h_raw_im") if d.get("h_raw_re") else ("h_re", "h_im")
            z = {n: complex(float(d[f"{n}_x_v"]), float(d[f"{n}_y_v"]))
                 for n in ("gnd", "vgen", "vin") if d.get(f"{n}_x_v")}
            rows.append({"f": float(d["f_hz"]), "h": complex(float(d[re]), float(d[im])),
                         "ok": bool(int(d.get("settled") or 1)), "z": z})
    if not rows:
        raise ValueError("empty file")
    return rows


@dataclass
class Through:
    k: float
    fp: float            # Hz
    vgen_pole: bool      # True: T = k(1+jf/fp), False: T = k/(1+jf/fp)
    fmin: float
    fmax: float
    err_db: float
    err_deg: float

    def response(self, f):
        p = 1 + 1j * np.asarray(f, dtype=float) / self.fp
        return self.k * p if self.vgen_pole else self.k / p

    def apply(self, f, h):
        return h / self.response(f)

    def describe(self) -> str:
        pole = "no pole" if math.isinf(self.fp) else \
            f"pole at {self.fp / 1000:.1f} kHz in the {'VGEN' if self.vgen_pole else 'VIN'} path"
        return (f"k = {self.k:.4f}, {pole}\nmax error {self.err_db:.3f} dB / {self.err_deg:.2f}°\n"
                f"range {self.fmin:g}–{self.fmax:g} Hz")


def fit_through(f, h) -> Through:
    f, h = np.asarray(f, float), np.asarray(h, complex)
    good = np.isfinite(h) & (np.abs(h) > 0)
    f, h = f[good], h[good]
    if len(f) < 3:
        raise ValueError("too few points (min. 3)")
    best = None
    for vgen_pole in (True, False):
        y = h if vgen_pole else 1 / h                  # y = a + j b f
        a = float(y.real.mean())
        b = float(np.dot(f, y.imag) / np.dot(f, f))
        if a <= 0 or b < 0:
            a, b = float(y.real.mean()), 0.0
        if a <= 0:
            continue
        t = Through(k=a if vgen_pole else 1 / a, fp=a / b if b > 0 else math.inf, vgen_pole=vgen_pole,
                    fmin=float(f.min()), fmax=float(f.max()), err_db=0.0, err_deg=0.0)
        e = h / t.response(f)
        t.err_db = float(np.abs(20 * np.log10(np.abs(e))).max())
        t.err_deg = float(np.abs(np.degrees(np.angle(e))).max())
        cost = float(np.sum(np.abs(e - 1) ** 2))
        if best is None or cost < best[0]:
            best = (cost, t)
    if best is None:
        raise ValueError("this does not look like a through sweep")
    return best[1]


def load_through(path: str) -> Through:
    rows = [r for r in read_sweep_csv(path) if r["ok"]]
    return fit_through([r["f"] for r in rows], [r["h"] for r in rows])

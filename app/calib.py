import json
import os
import tempfile

import numpy as np

try:
    from scipy.interpolate import PchipInterpolator
except ImportError:
    PchipInterpolator = None


def logspace_freqs(f_start: float, f_stop: float, n: int) -> np.ndarray:
    return np.geomspace(f_start, f_stop, n)


def _avg(measure, f: float, n: int) -> complex:
    return complex(np.mean([measure(f) for _ in range(n)]))


def _interp1(x, y, xq, method):
    if method == "pchip" and PchipInterpolator is not None and len(x) >= 3:
        return PchipInterpolator(x, y)(xq)
    return np.interp(xq, x, y)


class Calibration:
    def __init__(self, freqs, offset=None, gain=None, method: str = "pchip"):
        self.freqs = np.asarray(freqs, dtype=float)
        if self.freqs.ndim != 1 or len(self.freqs) < 2 or np.any(np.diff(self.freqs) <= 0):
            raise ValueError("freqs must be increasing (at least 2 points)")
        if np.any(self.freqs <= 0):
            raise ValueError("freqs must be > 0 (log-scale interpolation)")
        n = len(self.freqs)
        self.offset = np.zeros(n, complex) if offset is None else np.asarray(offset, complex)
        self.gain = np.ones(n, complex) if gain is None else np.asarray(gain, complex)
        if self.offset.shape != (n,) or self.gain.shape != (n,):
            raise ValueError("offset and gain must have the same number of elements as freqs")
        self.method = method

    def update_offset(self, measure_gnd, n_avg: int = 8) -> None:
        self.offset = np.array([_avg(measure_gnd, f, n_avg) for f in self.freqs])

    def update_gain(self, measure_loop, z_ideal, n_avg: int = 8) -> None:
        g = []
        for f, off in zip(self.freqs, self.offset):
            ideal = z_ideal(f) if callable(z_ideal) else z_ideal
            if abs(ideal) == 0:
                raise ValueError(f"z_ideal({f}) = 0: cannot compute the gain")
            g.append((_avg(measure_loop, f, n_avg) - off) / ideal)
        g = np.array(g)
        if np.any(np.abs(g) == 0):
            raise ValueError("zero gain in the loop - no signal? (log |G| does not exist)")
        self.gain = g

    def _interp(self, f):
        f = np.asarray(f, dtype=float)
        if np.any(f < self.freqs[0]) or np.any(f > self.freqs[-1]):
            raise ValueError(f"f outside the calibration grid {self.freqs[0]}..{self.freqs[-1]}")
        x, xf, m = np.log(self.freqs), np.log(f), self.method
        off = _interp1(x, self.offset.real, xf, m) + 1j * _interp1(x, self.offset.imag, xf, m)
        mag = np.exp(_interp1(x, np.log(np.abs(self.gain)), xf, m))   # amplituda interpolowana w log
        ph = _interp1(x, np.unwrap(np.angle(self.gain)), xf, m)       # faza po rozwinieciu
        return off, mag * np.exp(1j * ph)

    def apply(self, f, z_raw):
        """Skalar albo tablice (f, z_raw) -> z_prawdziwe."""
        off, g = self._interp(f)
        z = (np.asarray(z_raw, complex) - off) / g
        return complex(z) if z.ndim == 0 else z

    def save(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({
                "freqs": self.freqs.tolist(),
                "offset": [[z.real, z.imag] for z in self.offset],
                "gain": [[z.real, z.imag] for z in self.gain],
                "method": self.method,
            }, fh)

    @classmethod
    def load(cls, path: str) -> "Calibration":
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        c = lambda pairs: [complex(a, b) for a, b in pairs]
        return cls(d["freqs"], c(d["offset"]), c(d["gain"]), d.get("method", "pchip"))


class SimulatedAfe:
    def __init__(self, seed=0):
        self.rng = np.random.default_rng(seed)
        self.g0, self.tau, self.f_lp, self.fc_hp = 2.0, 1.3e-6, 1e6, 20.0
        self.off0 = 0.05 + 0.02j
        self.sigma = 1e-4

    def chain(self, f):
        hp = (1j * f / self.fc_hp) / (1 + 1j * f / self.fc_hp)
        return self.g0 * hp / (1 + 1j * f / self.f_lp) * np.exp(-2j * np.pi * f * self.tau)

    def offset(self, f):
        return self.off0 * (1 + f / 1e5)

    def _noise(self):
        return self.sigma * (self.rng.normal() + 1j * self.rng.normal())

    def measure(self, f, path, amp=1.0, h_dut=None):
        if path == "gnd":
            z = 0
        elif path == "loop":
            z = amp
        else:
            z = amp * h_dut(f)
        return self.chain(f) * z + self.offset(f) + self._noise()


def selftest(method="pchip"):
    sim = SimulatedAfe()
    h_dut = lambda f: 1 / (1 + 1j * f / 1e4)
    freqs = logspace_freqs(500, 100e3, 25)

    cal = Calibration(freqs, method=method)
    cal.update_offset(lambda f: sim.measure(f, "gnd"))
    cal.update_gain(lambda f: sim.measure(f, "loop"), z_ideal=1.0)

    def report(title):
        print(title)
        worst_a = worst_p = 0.0
        for f in [700, 1.5e3, 4.2e3, 9.9e3, 23e3, 61e3, 95e3]:
            z = cal.apply(f, sim.measure(f, "dut", h_dut=h_dut))
            true = h_dut(f)
            ea = abs(z) / abs(true) - 1
            ep = np.degrees(np.angle(z / true))
            worst_a, worst_p = max(worst_a, abs(ea)), max(worst_p, abs(ep))
            print(f"  {f:8.0f} Hz  amplitude error {ea*100:+6.3f}%   phase error {ep:+6.3f} deg")
        print(f"  worst case: {worst_a*100:.3f}% / {worst_p:.3f} deg\n")

    report(f"After calibration (interpolation: {cal.method}):")

    print("Raw (uncorrected) at 9.9 kHz:", end=" ")
    z = sim.measure(9.9e3, "dut", h_dut=h_dut)
    print(f"{abs(z)/abs(h_dut(9.9e3)) - 1:+.1%} amplitude\n")

    sim.off0 += 0.03 - 0.01j                                              # dryf zera
    report("After offset drift (not recalibrated):")
    cal.update_offset(lambda f: sim.measure(f, "gnd"))
    report("After update_offset (gain unchanged):")

    path = os.path.join(tempfile.gettempdir(), "cal_test.json")
    cal.save(path)
    c2 = Calibration.load(path)
    assert np.allclose(c2.gain, cal.gain) and np.allclose(c2.offset, cal.offset)
    fs = np.array([1e3, 5e3, 5e4])
    zs = np.array([sim.measure(f, "dut", h_dut=h_dut) for f in fs])
    assert np.allclose(cal.apply(fs, zs), [cal.apply(f, z) for f, z in zip(fs, zs)])
    print("save/load + vectorized apply OK")


if __name__ == "__main__":
    selftest("linear")
    if PchipInterpolator is not None:
        print("\n" + "=" * 60 + "\n")
        selftest("pchip")

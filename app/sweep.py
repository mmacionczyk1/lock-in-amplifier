import argparse
import sys

import numpy as np

from lockin_api import Coupling, Excitation, InputSource
from lockin_common import (SweepConfig, add_connection_args, do_calibration, ideal_h, mag_db,
                           open_bench, run_sweep, save_sweep_csv, sweep_line)


def plot_bode(rows, args, cfg, path: str):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    f = np.array([r["f"] for r in rows])
    h = np.array([r["h"] for r in rows])
    ok = np.array([r["ok"] for r in rows])
    good = np.isfinite(h)                                   # NaN psuje unwrap
    mag = np.array([mag_db(x) for x in h])
    ph = np.full(len(h), np.nan)
    ph[good] = np.degrees(np.unwrap(np.angle(h[good])))

    fig, (a1, a2) = plt.subplots(2, 1, sharex=True, figsize=(8, 6.5))
    a1.semilogx(f, mag, "o-", ms=4, label="measured")
    a2.semilogx(f, ph, "o-", ms=4)
    if not ok.all():
        a1.semilogx(f[~ok], mag[~ok], "rx", ms=9, label="unsettled")
        a2.semilogx(f[~ok], ph[~ok], "rx", ms=9)
    if not args.no_theory:
        ff = np.geomspace(f[0], f[-1], 400)
        hi = ideal_h(args.dut, ff, args.r, args.c)
        a1.semilogx(ff, 20 * np.log10(np.abs(hi)), "--", label=f"theory (R={args.r:g}, C={args.c:g})")
        a2.semilogx(ff, np.degrees(np.angle(hi)), "--")
        f0 = 1 / (2 * np.pi * args.r * args.c)
        for a in (a1, a2):
            a.axvline(f0, color="gray", ls=":", lw=0.8)
    a1.set_ylabel("|H| [dB]")
    a2.set_ylabel("phase [deg]")
    a2.set_xlabel("frequency [Hz]")
    for a in (a1, a2):
        a.grid(True, which="both", alpha=0.3)
    a1.legend()
    a1.set_title(f"Bode: {args.amp:g} V sine, {cfg.fmin:g} to {cfg.fmax:g} Hz")
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def main() -> int:
    ap = argparse.ArgumentParser(description="Frequency sweep and Bode plot.")
    add_connection_args(ap)
    ap.add_argument("--fmin", type=float, default=700.0)
    ap.add_argument("--fmax", type=float, default=20000.0)
    ap.add_argument("--points", type=int, default=25)
    ap.add_argument("--amp", type=float, default=1.0, help="sine amplitude [V]")
    ap.add_argument("--dut", choices=["rc", "wien"], default="rc", help="model to overlay on the plot")
    ap.add_argument("--r", type=float, default=200.0, help="DUT R [ohm]")
    ap.add_argument("--c", type=float, default=100.0e-9, help="DUT C [F]")
    ap.add_argument("--no-theory", action="store_true", help="do not draw the theoretical curve")
    ap.add_argument("--att", action="store_true", help="attenuator ON")
    ap.add_argument("--coupling", choices=["ac", "dc"], default="ac")
    ap.add_argument("--p1", type=int, default=None, help="PGA1 gain (1,2,5,13)")
    ap.add_argument("--p2", type=int, default=None, help="PGA2 gain (1,5,10)")
    ap.add_argument("--no-cal", action="store_true", help="skip the calibration at start")
    ap.add_argument("--no-gnd", action="store_true", help="skip the zero measurement at each frequency")
    ap.add_argument("--cal-freq", type=float, default=0.0, help="Hz (default: geometric mean)")
    ap.add_argument("--ref", type=float, default=1.0, help="VGEN amplitude after calibration [V]")
    ap.add_argument("-n", type=int, default=16, help="blocks per calibration phase")
    ap.add_argument("--cal-settle", type=int, default=150, help="settling blocks in calibration")
    ap.add_argument("--mux-wait", type=float, default=5.0)
    ap.add_argument("--win", type=float, default=1.0, help="measurement window [s]")
    ap.add_argument("--min-wait", type=float, default=1.0, help="minimum settling time [s]")
    ap.add_argument("--max-wait", type=float, default=15.0, help="maximum settling time [s]")
    ap.add_argument("--tol", type=float, default=0.003, help="drift threshold between windows [V]")
    ap.add_argument("--confirm", type=int, default=2, help="consecutive settled windows required")
    ap.add_argument("--out", default="bode", help="output file prefix")
    a = ap.parse_args()
    if (a.p1 is None) != (a.p2 is None):
        ap.error("give --p1 and --p2 together")
    cfg = SweepConfig(fmin=a.fmin, fmax=a.fmax, points=a.points, att=a.att, no_gnd=a.no_gnd,
                      win=a.win, min_wait=a.min_wait, max_wait=a.max_wait, tol=a.tol,
                      confirm=a.confirm, calibrate=not a.no_cal, cal_freq=a.cal_freq, ref=a.ref,
                      cal_n=a.n, cal_settle=a.cal_settle, mux_wait=a.mux_wait)
    try:
        cfg.validate()
    except ValueError as e:
        ap.error(str(e))

    bench = open_bench(a)
    try:
        li = bench.li
        li.set_excitation(Excitation.SINE)
        li.set_gen_amp(a.amp)
        li.set_afe_coupling(Coupling[a.coupling.upper()])
        if a.p1 is not None:
            li.set_afe_gain(a.p1, a.p2)
        bench.sleep(0.5)
        if cfg.calibrate:
            do_calibration(bench, cfg)
        print("== sweep ==")
        rows = run_sweep(bench, cfg, progress=lambda i, n, r: print("  " + sweep_line(i, n, r)))
        li.set_afe_input_mux(InputSource.VIN, attenuator=cfg.att)
    except KeyboardInterrupt:
        print("interrupted")
        return 130
    finally:
        bench.close()

    save_sweep_csv(rows, f"{a.out}.csv")
    plot_bode(rows, a, cfg, f"{a.out}.png")
    print(f"saved {a.out}.csv and {a.out}.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())

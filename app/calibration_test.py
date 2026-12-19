import argparse
import sys

from lockin_common import CalTestConfig, add_connection_args, calibration_selftest, open_bench


def main() -> int:
    ap = argparse.ArgumentParser(description="Calibration (CALIBRATE command) test on the board.")
    add_connection_args(ap)
    ap.add_argument("--freq", type=float, default=1000.0, help="Hz")
    ap.add_argument("--amp", type=float, default=1.0, help="generator amplitude [V]")
    ap.add_argument("--xref", type=float, default=1.0, help="target X for VGEN [V]")
    ap.add_argument("--yref", type=float, default=1.0, help="target Y for VGEN [V]")
    ap.add_argument("-n", type=int, default=16, help="blocks per phase")
    ap.add_argument("--settle", type=int, default=250,
                    help="blocks discarded after a mux change (block ~ 50 ms; the path settles over seconds)")
    ap.add_argument("--mux-wait", type=float, default=5.0, help="settling time after a mux change [s]")
    ap.add_argument("--meas", type=float, default=3.0, help="measurement time per step [s]")
    ap.add_argument("--tol", type=float, default=0.03, help="tolerance [V]")
    ap.add_argument("--att", action="store_true", help="attenuator ON")
    ap.add_argument("--coupling", choices=["ac", "dc"], default="ac")
    a = ap.parse_args()
    cfg = CalTestConfig(freq=a.freq, amp=a.amp, xref=a.xref, yref=a.yref, n=a.n, settle=a.settle,
                        mux_wait=a.mux_wait, meas=a.meas, tol=a.tol, att=a.att, coupling=a.coupling)

    bench = open_bench(a)
    try:
        checks = calibration_selftest(bench, cfg)
    except KeyboardInterrupt:
        print("interrupted")
        return 130
    finally:
        bench.close()
    ok = sum(c[1] for c in checks)
    print(f"\n{ok}/{len(checks)} tests OK")
    return 0 if checks and all(c[1] for c in checks) else 1


if __name__ == "__main__":
    sys.exit(main())

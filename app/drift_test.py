import argparse
import sys

from lockin_api import Excitation, InputSource
from lockin_common import add_connection_args, open_bench, run_drift, verdict


def main() -> int:
    ap = argparse.ArgumentParser(description="Are the generator and mixer synchronized?")
    add_connection_args(ap)
    ap.add_argument("--freqs", type=float, nargs="+",
                    default=[1000, 1209.1, 2924, 7071, 10000, 17100, 41352, 100000])
    ap.add_argument("--dur", type=float, default=15.0, help="recording time per frequency [s]")
    ap.add_argument("--wait", type=float, default=6.0, help="settling time after a change [s]")
    ap.add_argument("--amp", type=float, default=1.0)
    ap.add_argument("--att", action="store_true")
    ap.add_argument("--no-mixer", action="store_true", help="do not send SET_FREQ_MIXER")
    a = ap.parse_args()

    bench = open_bench(a)
    try:
        li = bench.li
        li.set_excitation(Excitation.SINE)
        li.set_gen_amp(a.amp)
        li.set_afe_gain(1, 1)
        li.set_afe_input_mux(InputSource.VGEN, attenuator=a.att)
        print(f"{'f [Hz]':>10}  {'|Z| [V]':>8}  {'df [mHz]':>9}  {'phase rms':>9}  result")

        def show(f, r):
            print(f"{f:10.1f}  {r['amp']:8.3f}  {r['df_mhz']:+9.2f}  {r['phase_rms_deg']:8.1f}   {verdict(r)}")

        run_drift(bench, a.freqs, a.dur, a.wait, mixer=not a.no_mixer, progress=show)
    except KeyboardInterrupt:
        print("interrupted")
    finally:
        bench.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

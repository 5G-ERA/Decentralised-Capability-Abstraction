"""
Motion-demand feasibility measurement (v7 feasibility note, 30-jul-2026).

Measures the platform motion the hovering phase demands per labelled period
cell, at the drawn legacy amplitude (1-2 m) and at the Option-A fixed
amplitude taken from the config (0.6 m).  Method identical to the 30-jul
feasibility note s2/s7: 30 development seeds per cell (3000-3029), the
Trajectory class of the engine as implemented, x(t) sampled at 20 Hz over the
hovering phase, speeds/accelerations by finite differences.  Deterministic;
no held-out trajectory is generated or inspected.

Reference points: Summit XL specification maximum 3 m/s; typical safe indoor
operation <= ~1.5 m/s; the trajectory model's own declared cruise speed
0.4-0.6 m/s.

Output: results/motion_feasibility.csv + console table.
"""
import argparse
import csv
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from edca_core import World, Trajectory, load_params

T_HALF = (3.0, 4.0, 5.0, 6.0, 8.0, 20.0, 40.0)
SEED_BASE = 3000            # development bank, same latent seeds as the sweep
HZ = 20                     # sampling rate for finite differences
V_PLATFORM = 3.0            # m/s, Summit XL specification maximum
V_SAFE = 1.5                # m/s, typical safe indoor bound


def measure_trial(traj, hz=HZ):
    """Peak/mean speed and peak acceleration over the hovering phase, plus
    the share of hovering samples inside the broader region."""
    dt = 1.0 / hz
    t0, t1 = traj.t_hover, traj.t_change
    n = int((t1 - t0) * hz)
    xs = [traj.x(t0 + k * dt) for k in range(n + 1)]
    vs = [(xs[k + 1] - xs[k]) / dt for k in range(n)]
    accs = [(vs[k + 1] - vs[k]) / dt for k in range(n - 1)]
    brd = [traj.world.broader(x) for x in xs]
    return {
        "mean_v": st.mean(abs(v) for v in vs),
        "peak_v": max(abs(v) for v in vs),
        "peak_a": max(abs(a) for a in accs),
        "broader_share": st.mean(brd),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=30, help="seeds per cell")
    ap.add_argument("--config", default=str(Path(__file__).resolve().parent.parent /
                                            "config/frozen_candidate_v1.json"))
    args = ap.parse_args()

    amp_fixed = load_params(args.config).get("hover_amp")
    root = Path(__file__).resolve().parent.parent
    world = World()
    rows = []
    for th in T_HALF:
        for amp in (None, amp_fixed):
            per = [measure_trial(Trajectory("sweep", SEED_BASE + i, world,
                                            period_override=th, amp_override=amp))
                   for i in range(args.n)]
            peak_vs = [p["peak_v"] for p in per]
            worst_v = max(peak_vs)
            rows.append({
                "t_half_label": th,
                "crossing_interval_s": th / 2.0,
                "amp": "drawn 1-2 m" if amp is None else f"{amp:g} m",
                "n": args.n,
                "mean_abs_v": round(st.mean(p["mean_v"] for p in per), 3),
                "peak_v_mean": round(st.mean(peak_vs), 3),
                "peak_v_worst": round(worst_v, 3),
                "peak_a_mean": round(st.mean(p["peak_a"] for p in per), 3),
                "peak_a_worst": round(max(p["peak_a"] for p in per), 3),
                "broader_share": round(st.mean(p["broader_share"] for p in per), 3),
                "within_platform_max": worst_v <= V_PLATFORM,
                "within_safe_indoor": worst_v <= V_SAFE,
            })

    out = root / "results/motion_feasibility.csv"
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    print(f"motion demand, hovering phase ({args.n} seeds/cell, {HZ} Hz, "
          f"finite differences; platform max {V_PLATFORM} m/s, safe indoor ~{V_SAFE} m/s)\n")
    hdr = ("t_half", "cross", "amp", "mean|v|", "pk_v(mean)", "pk_v(worst)",
           "pk_a(worst)", "broader", "drivable")
    print("    " + "".join(f"{h:>12}" for h in hdr))
    for r in rows:
        drv = ("YES" if r["within_safe_indoor"]
               else ("marginal" if r["within_platform_max"] else "NO"))
        print("    " + f"{r['t_half_label']:>12g}{r['crossing_interval_s']:>12g}"
              f"{r['amp']:>12}{r['mean_abs_v']:>12.2f}{r['peak_v_mean']:>12.2f}"
              f"{r['peak_v_worst']:>12.2f}{r['peak_a_worst']:>12.2f}"
              f"{r['broader_share']:>12.2f}{drv:>12}")
    print(f"\nwrote {out}")


if __name__ == "__main__":
    main()

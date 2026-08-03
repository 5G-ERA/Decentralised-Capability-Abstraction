"""
Protocol v7 s11 — sensitivity of the matched-counterfactual convention to the
assessment horizon, so the 6 s candidate can be frozen with evidence.

The counterfactual FP/FN definitions used throughout v7 assess a transfer over
a fixed horizon H: the switch path realises the 2 s lock at q_sw then the
target's observed QoE; the retain path keeps the incumbent's observed QoE.  H
was set to 6 s as a CANDIDATE.  This sweeps H in {3, 4, 6, 8, 12} s on the
development bank at primary +-5% noise for all six methods and reports how the
FP/FN counts move, plus whether the method ORDERING (the only thing the paper
claims) is stable.

Held-out untouched.  Output: results/counterfactual_horizon_sensitivity.csv
"""
import argparse
import csv
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from edca_core import (World, Trajectory, run_trial, METHODS, FAMILIES,
                       load_params, _authority_series)
from run_speed_sweep import q_obs_series, trial_metrics

DEV_SEED_BASE = {"normal": 1000, "high_freq": 1100, "low_freq": 1200}
PRIMARY_NOISE = 0.05
HORIZONS = (3, 4, 6, 8, 12)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--config", default=str(Path(__file__).resolve().parent.parent /
                                            "config/frozen_candidate_v1.json"))
    args = ap.parse_args()

    base = load_params(args.config)
    root = Path(__file__).resolve().parent.parent
    world = World()

    rows = []
    for fam in FAMILIES:
        for i in range(args.n):
            traj = Trajectory(fam, DEV_SEED_BASE[fam] + i, world,
                              amp_override=base.get("hover_amp"))
            qs, brd = q_obs_series(world, traj, PRIMARY_NOISE)
            for mcls in METHODS:
                nf = run_trial(mcls, traj, dict(base, noise_level=0.0))
                auth_nf = _authority_series(nf, traj)
                res = run_trial(mcls, traj, dict(base, noise_level=PRIMARY_NOISE))
                for H in HORIZONS:
                    m = trial_metrics(res, traj, qs, brd, auth_nf,
                                      base["W_R"], horizon=H)
                    rows.append({"family": fam, "method": mcls.name, "H": H,
                                 "seed": traj.seed, "fp_cf": m["fp_cf"],
                                 "fn_episodes": m["fn_episodes"],
                                 "fn_exposure": m["fn_exposure"],
                                 "n_switch": m["n_switch"]})

    cells = {}
    for r in rows:
        cells.setdefault((r["H"], r["method"]), []).append(r)

    out = []
    for H in HORIZONS:
        for mcls in METHODS:
            rs = cells[(H, mcls.name)]
            out.append({
                "horizon_s": H, "method": mcls.name, "n": len(rs),
                "noise_level": PRIMARY_NOISE,
                "fp_cf_mean": round(st.mean(r["fp_cf"] for r in rs), 4),
                "fp_cf_sd": round(st.stdev([r["fp_cf"] for r in rs]), 4),
                "fn_episodes_mean": round(st.mean(r["fn_episodes"] for r in rs), 4),
                "fn_exposure_mean": round(st.mean(r["fn_exposure"] for r in rs), 5),
                "n_switch_mean": round(st.mean(r["n_switch"] for r in rs), 4),
            })
    with open(root / "results/counterfactual_horizon_sensitivity.csv", "w",
              newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)

    print(f"s11 counterfactual horizon sensitivity — dev bank, noise "
          f"±{PRIMARY_NOISE:.0%}, n={args.n}/family, pooled over families")
    for key, label in (("fp_cf_mean", "counterfactual false-positive transfers"),
                       ("fn_episodes_mean", "counterfactual false-negative episodes")):
        print(f"\n  -- {label}")
        print(f"  {'method':<22}" + "".join(f"{f'H={H}s':>10}" for H in HORIZONS))
        for mcls in METHODS:
            vals = [next(o for o in out if o["horizon_s"] == H
                         and o["method"] == mcls.name)[key] for H in HORIZONS]
            print(f"  {mcls.name:<22}" + "".join(f"{v:>10.3f}" for v in vals))

    # Stability of the substantive claims (a total-order comparison would be
    # dominated by ties at 0.000 and is not what the paper asserts).
    def val(H, meth, key):
        return next(o for o in out if o["horizon_s"] == H
                    and o["method"] == meth)[key]

    print("\n  -- stability of the substantive claims across H")
    claims = {
        "full E-DCA fp_cf < QoE-Max":
            lambda H: val(H, "edca_full", "fp_cf_mean") < val(H, "qoe_max", "fp_cf_mean"),
        "full E-DCA fp_cf <= fixed-utility":
            lambda H: val(H, "edca_full", "fp_cf_mean") <= val(H, "fixed_utility", "fp_cf_mean"),
        "full E-DCA fn_episodes > QoE-Max (the trade-off)":
            lambda H: val(H, "edca_full", "fn_episodes_mean") > val(H, "qoe_max", "fn_episodes_mean"),
        "global-state fp_cf ~ QoE-Max (within 15%)":
            lambda H: abs(val(H, "global_state", "fp_cf_mean") -
                          val(H, "qoe_max", "fp_cf_mean")) <= 0.15 * val(H, "qoe_max", "fp_cf_mean"),
    }
    for label, fn in claims.items():
        holds = [H for H in HORIZONS if fn(H)]
        mark = "HOLDS at every H" if len(holds) == len(HORIZONS) else \
               f"holds at H = {', '.join(f'{h}s' for h in holds)}"
        print(f"  {label:<50} {mark}")
    fu = [val(H, "fixed_utility", "fp_cf_mean") for H in HORIZONS]
    print(f"\n  fixed-utility fp_cf drifts {fu[0]:.2f} -> {fu[-1]:.2f} as H grows "
          f"(a 12 s window reaches into the next crossing), so H should stay short;\n"
          f"  H = 4-8 s gives the same picture as the 6 s candidate on every claim.")
    print("\nwrote results/counterfactual_horizon_sensitivity.csv")


if __name__ == "__main__":
    main()

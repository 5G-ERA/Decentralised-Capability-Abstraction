"""
Protocol v7 s7.5 — transfer-margin boundary check.

eps_sw = 0.10 was selected at the EDGE of the calibration grid, so the two
larger values {0.12, 0.15} are tested on the development bank before freezing.
Freeze 0.10 only if larger margins (a) violate the declared bounds
(mean response delay <= 10 s, mean map-preference FP <= 0.2 — the frozen
candidate's selection rule), (b) reduce QoE unacceptably, or (c) give no
material stability gain (switches / reversals / D_auth).

Design: margin applies only to the E-DCA variants (s5), so the sweep runs
no-persistence / no-context / full E-DCA at eps in {0.10, 0.12, 0.15} plus a
QoE-Max reference, over the three principal families AND the candidate
high-frequency half-periods {4, 6} s (s7.4), at primary 5% noise, on matched
development trajectories (seeds 4000+i, disjoint from calibration 1000-1229,
sweep 3000+, held-out 9000-9299).  D_auth uses the method's own noise-free
execution at the SAME eps (s16).

Outputs (s27): results/margin_boundary.csv, results/seed_manifest_margin.csv.
"""
import argparse
import csv
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from edca_core import (World, Trajectory, run_trial, outcomes, load_params,
                       derive_seed, _authority_series, QoEMax, NoPersistence,
                       NoContext, FullEDCA, DT_LOCK)

EPS = (0.05, 0.10, 0.12, 0.15)   # 0.05 added 30-jul: ties with 0.10 on the 0.6 m re-grid
FAMILIES = (("low_freq", 40.0), ("normal", 20.0), ("high_freq8", 8.0),
            ("high_freq6", 6.0), ("high_freq4", 4.0))
MARGIN_METHODS = (NoPersistence, NoContext, FullEDCA)
SEED_BASE = 4000
PRIMARY_NOISE = 0.05
DELAY_BOUND = 10.0        # frozen-candidate selection-rule bounds
FP_BOUND = 0.2

KEYS = ("n_switch", "reversals", "migrations", "lock_occupancy",
        "response_delay", "inferior_exposure", "mean_qoe", "p5_qoe",
        "fp_rate", "d_auth")


def run_cell(mcls, traj, params):
    res_nf = run_trial(mcls, traj, dict(params, noise_level=0.0))
    auth_nf = _authority_series(res_nf, traj)
    res = run_trial(mcls, traj, dict(params, noise_level=PRIMARY_NOISE))
    out = outcomes(res, traj)
    auth = _authority_series(res, traj)
    out["d_auth"] = sum(1 for t in range(traj.horizon)
                        if auth[t] != auth_nf[t]) / traj.horizon
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=30, help="trials per family")
    ap.add_argument("--config", default=str(Path(__file__).parent.parent /
                                            "config/frozen_candidate_v1.json"))
    args = ap.parse_args()

    base = load_params(args.config)
    root = Path(__file__).parent.parent
    world = World()
    cells = {}
    manifest = []

    for fam, th in FAMILIES:
        for i in range(args.n):
            seed = SEED_BASE + i
            traj = Trajectory(fam.rstrip("468"), seed, world, period_override=th,
                              amp_override=base.get("hover_amp"))
            manifest.append({
                "seed": seed, "bank": "development", "family": fam,
                "latent_trajectory_id": f"mb-{i:03d}",
                "noise_replicate_id": f"r{derive_seed(seed, 'noise'):x}"[:12],
                "noise_level": PRIMARY_NOISE,
                "parameter_grid_id": "eps_sw-boundary-{0.10,0.12,0.15}",
                "purpose": "margin check",
            })
            # QoE-Max reference: margin-independent, run once per trajectory
            out = run_cell(QoEMax, traj, base)
            cells.setdefault((fam, "qoe_max", None), []).append(out)
            for eps in EPS:
                p = dict(base, eps_sw=eps)
                for mcls in MARGIN_METHODS:
                    out = run_cell(mcls, traj, p)
                    cells.setdefault((fam, mcls.name, eps), []).append(out)

    with open(root / "results/margin_boundary.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["family", "t_half", "method", "eps_sw", "n"] +
                   [f"{k}_{s}" for k in KEYS for s in ("mean", "sd")] +
                   ["delay_bound_ok", "fp_bound_ok"])
        for (fam, th) in FAMILIES:
            for key in sorted(cells, key=lambda c: (c[1], c[2] or 0)):
                if key[0] != fam:
                    continue
                rs = cells[key]
                means = {k: st.mean(r[k] for r in rs) for k in KEYS}
                row = [fam, th, key[1], key[2] if key[2] is not None else "", len(rs)]
                for k in KEYS:
                    vals = [r[k] for r in rs]
                    row += [round(means[k], 5),
                            round(st.stdev(vals) if len(vals) > 1 else 0.0, 5)]
                row += [means["response_delay"] <= DELAY_BOUND,
                        means["fp_rate"] <= FP_BOUND]
                w.writerow(row)

    with open(root / "results/seed_manifest_margin.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(manifest[0]))
        w.writeheader()
        w.writerows(manifest)

    # console: decision view per eps, aggregated over families, full E-DCA
    print(f"margin boundary check: eps_sw in {EPS}, {args.n} trials/family, "
          f"noise {PRIMARY_NOISE:.0%}\n")
    show = ("n_switch", "reversals", "response_delay", "inferior_exposure",
            "mean_qoe", "fp_rate", "d_auth")
    for mcls in MARGIN_METHODS:
        print(f"--- {mcls.name}")
        print(f"    {'family':<12}{'eps':>6}" + "".join(f"{k[:9]:>10}" for k in show)
              + f"{'bounds':>8}")
        for fam, th in FAMILIES:
            for eps in EPS:
                rs = cells[(fam, mcls.name, eps)]
                means = {k: st.mean(r[k] for r in rs) for k in show}
                ok = ("OK" if means["response_delay"] <= DELAY_BOUND
                      and st.mean(r["fp_rate"] for r in rs) <= FP_BOUND else "VIOL")
                print(f"    {fam:<12}{eps:>6.2f}" +
                      "".join(f"{means[k]:>10.3f}" for k in show) + f"{ok:>8}")
        print()
    print("wrote results/margin_boundary.csv, results/seed_manifest_margin.csv")


if __name__ == "__main__":
    main()

"""
Protocol v7 s8 EXTENSION — noise-robustness sweep at +-10% and +-20%.

Supervisor request (Renxi, 3-aug-2026): "we can also set the noise level to
+-10% and +-20% to see how does it performs".  The v7 grid stopped at +-10%
(5 levels {0, 2.5, 5, 7.5, 10}%, 5% primary), so +-10% is a re-run of an
existing cell and +-15/20% are new territory.

Design (matched, development bank only — held-out 9000-9299 untouched):
  families      the three frozen Option-A families T_half in {40, 20, 4} s
  noise levels  {0, 5, 10, 15, 20}%   (0 and 5% kept as references)
  methods       all six of Table III
  trials        n per cell, seeds SEED_BASE+i, REUSED from the speed sweep so
                every noise level and every family sees the SAME latent
                trajectory and the SAME uniform draws, merely rescaled
                (make_snapshot consumes the rng identically at every level).

Metrics are exactly the s7.1 outputs of run_speed_sweep (imported, not
re-implemented), so the {0, 5, 10}% cells reproduce results/speed_sweep.csv
bit-for-bit; --check verifies that against the existing file.

Primary reading: D_auth (Table IV primary endpoint) is measured against each
method's OWN noise-free execution on the same latent trajectory, so it is a
direct measure of how much observation noise perturbs the authority sequence
a method produces.  The question the supervisor is asking is whether the
E-DCA ordering survives, and how each method degrades, as noise grows.

Outputs:
  results/noise_robustness.csv          per-cell method means and SDs
  results/noise_robustness_trials.json  raw per-trial rows
  results/noise_robustness_pooled.csv   pooled {40,20,4} per method x noise
  results/seed_manifest_noise.csv       s6 manifest
  figures/noise_robustness_v7.png       D_auth / switches / QoE vs noise
"""
import argparse
import csv
import json
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from edca_core import (World, Trajectory, run_trial, METHODS,
                       load_params, derive_seed, _authority_series, DT_LOCK)
from run_speed_sweep import q_obs_series, trial_metrics, METRICS

T_HALF = (40.0, 20.0, 4.0)              # frozen Option-A families (low/normal/high)
NOISE = (0.0, 0.05, 0.10, 0.15, 0.20)   # s8 extension: 15% and 20% are new
SEED_BASE = 3000                        # same latent bank as the speed sweep (s6)
FAMILY_OF = {40.0: "low_freq", 20.0: "normal", 4.0: "high_freq"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=30, help="trials per cell")
    ap.add_argument("--config", default=str(Path(__file__).resolve().parent.parent /
                                            "config/frozen_candidate_v1.json"))
    ap.add_argument("--check", action="store_true",
                    help="verify overlapping cells against results/speed_sweep.csv")
    args = ap.parse_args()

    base = load_params(args.config)
    root = Path(__file__).resolve().parent.parent
    world = World()
    rows, manifest = [], []

    # noise-free reference executions (D_auth reference per T_half, trial, method)
    auth_ref = {}
    for th in T_HALF:
        for i in range(args.n):
            seed = SEED_BASE + i
            traj = Trajectory(FAMILY_OF[th], seed, world, period_override=th,
                              amp_override=base.get("hover_amp"))
            for lam in NOISE:
                manifest.append({
                    "seed": seed, "bank": "development",
                    "family": FAMILY_OF[th], "t_half": th,
                    "latent_trajectory_id": f"sw-{i:03d}",
                    "noise_replicate_id": f"r{derive_seed(seed, 'noise'):x}"[:12],
                    "noise_level": lam,
                    "parameter_grid_id": "frozen_candidate_v1",
                    "purpose": "noise robustness (v7 s8 extension, 10/20%)",
                })
            qs0, brd = q_obs_series(world, traj, 0.0)
            for mcls in METHODS:
                res = run_trial(mcls, traj, dict(base, noise_level=0.0))
                auth_ref[(th, i, mcls.name)] = _authority_series(res, traj)
                m = trial_metrics(res, traj, qs0, brd, None, base["W_R"])
                m.update(t_half=th, noise=0.0, method=mcls.name, seed=seed,
                         family=FAMILY_OF[th])
                rows.append(m)

    for th in T_HALF:
        for lam in NOISE:
            if lam == 0.0:
                continue
            for i in range(args.n):
                seed = SEED_BASE + i
                traj = Trajectory(FAMILY_OF[th], seed, world, period_override=th,
                                  amp_override=base.get("hover_amp"))
                qs, brd = q_obs_series(world, traj, lam)
                for mcls in METHODS:
                    res = run_trial(mcls, traj, dict(base, noise_level=lam))
                    m = trial_metrics(res, traj, qs, brd,
                                      auth_ref[(th, i, mcls.name)], base["W_R"])
                    m.update(t_half=th, noise=lam, method=mcls.name, seed=seed,
                             family=FAMILY_OF[th])
                    rows.append(m)

    # ---- per-cell summary -------------------------------------------------
    cells = {}
    for r in rows:
        cells.setdefault((r["t_half"], r["noise"], r["method"]), []).append(r)

    with open(root / "results/noise_robustness.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["family", "t_half", "rho_lock", "noise_level", "method", "n"] +
                   [f"{k}_{s}" for k in METRICS for s in ("mean", "sd")])
        for (th, lam, meth) in sorted(cells, key=lambda c: (-c[0], c[1], c[2])):
            rs = cells[(th, lam, meth)]
            row = [FAMILY_OF[th], th, round(DT_LOCK / th, 4), lam, meth, len(rs)]
            for k in METRICS:
                vals = [r[k] for r in rs]
                row += [round(st.mean(vals), 5),
                        round(st.stdev(vals) if len(vals) > 1 else 0.0, 5)]
            w.writerow(row)

    with open(root / "results/noise_robustness_trials.json", "w") as f:
        json.dump(rows, f, indent=0)

    with open(root / "results/seed_manifest_noise.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(manifest[0]))
        w.writeheader()
        w.writerows(manifest)

    # ---- pooled over the three families (Table IV population) -------------
    pooled = {}
    for r in rows:
        pooled.setdefault((r["noise"], r["method"]), []).append(r)
    prows = []
    for lam in NOISE:
        ref = pooled[(lam, "qoe_max")]
        for mcls in METHODS:
            rs = pooled[(lam, mcls.name)]
            dq = [a["mean_qoe"] - b["mean_qoe"] for a, b in zip(rs, ref)]
            prows.append({
                "noise_level": lam, "method": mcls.name, "n": len(rs),
                "d_auth_mean": round(st.mean(r["d_auth"] for r in rs), 5),
                "d_auth_sd": round(st.stdev([r["d_auth"] for r in rs]), 5),
                "n_switch_mean": round(st.mean(r["n_switch"] for r in rs), 4),
                "reversals_mean": round(st.mean(r["reversals"] for r in rs), 4),
                "lock_occupancy_mean": round(st.mean(r["lock_occupancy"] for r in rs), 5),
                "response_delay_mean": round(st.mean(r["response_delay"] for r in rs), 4),
                "inferior_exposure_mean": round(st.mean(r["inferior_exposure"] for r in rs), 5),
                "mean_qoe_mean": round(st.mean(r["mean_qoe"] for r in rs), 5),
                "p5_qoe_mean": round(st.mean(r["p5_qoe"] for r in rs), 5),
                "fp_cf_mean": round(st.mean(r["fp_cf"] for r in rs), 4),
                "fn_episodes_mean": round(st.mean(r["fn_episodes"] for r in rs), 4),
                "d_qoe_vs_qoe_max": round(st.mean(dq), 5),
                "d_qoe_sd": round(st.stdev(dq) if len(dq) > 1 else 0.0, 5),
            })
    with open(root / "results/noise_robustness_pooled.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(prows[0]))
        w.writeheader()
        w.writerows(prows)

    # ---- optional consistency check vs the existing speed sweep ----------
    if args.check:
        sw = {}
        with open(root / "results/speed_sweep.csv") as f:
            for r in csv.DictReader(f):
                sw[(float(r["t_half"]), float(r["noise_level"]), r["method"])] = r
        bad = 0
        for (th, lam, meth), rs in cells.items():
            key = (th, lam, meth)
            if key not in sw:
                continue
            for k in METRICS:
                a = round(st.mean(r[k] for r in rs), 5)
                b = float(sw[key][f"{k}_mean"])
                if abs(a - b) > 1e-9:
                    bad += 1
                    print(f"  MISMATCH {key} {k}: {a} vs {b}")
        print(f"consistency check vs speed_sweep.csv: "
              f"{'OK — overlapping cells reproduce exactly' if not bad else f'{bad} MISMATCHES'}")

    # ---- console summary --------------------------------------------------
    print(f"\nnoise robustness: {len(rows)} runs "
          f"({len(T_HALF)} families x {len(NOISE)} noise x {args.n} trials x "
          f"{len(METHODS)} methods)")
    show = ("d_auth", "n_switch", "reversals", "lock_occupancy", "response_delay",
            "inferior_exposure", "mean_qoe", "p5_qoe", "fp_cf", "fn_episodes")
    for th in T_HALF:
        print(f"\n=== {FAMILY_OF[th]}  T_half {th:g} s  (rho_L={DT_LOCK/th:.3f})")
        for lam in NOISE:
            print(f"  noise ±{lam:.0%}")
            print(f"    {'method':<22}" + "".join(f"{k[:9]:>10}" for k in show))
            for mcls in METHODS:
                rs = cells[(th, lam, mcls.name)]
                print(f"    {mcls.name:<22}" +
                      "".join(f"{st.mean(r[k] for r in rs):>10.3f}" for k in show))

    print("\n=== pooled over {40, 20, 4} s  (Table IV population)")
    print(f"  {'method':<22}" + "".join(f"{f'{l:.0%}':>12}" for l in NOISE))
    for label, key in (("D_auth", "d_auth_mean"), ("switches", "n_switch_mean"),
                       ("mean QoE", "mean_qoe_mean"), ("dQoE vs QoE-Max", "d_qoe_vs_qoe_max"),
                       ("delay (s)", "response_delay_mean"),
                       ("inferior exp.", "inferior_exposure_mean"),
                       ("fp_cf", "fp_cf_mean")):
        print(f"  -- {label}")
        for mcls in METHODS:
            vals = [next(p for p in prows if p["noise_level"] == l
                         and p["method"] == mcls.name)[key] for l in NOISE]
            print(f"  {mcls.name:<22}" + "".join(f"{v:>12.4f}" for v in vals))

    # ---- figure ------------------------------------------------------------
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, axes = plt.subplots(1, 3, figsize=(14, 4.2))
        for mcls in METHODS:
            ps = [next(p for p in prows if p["noise_level"] == l
                       and p["method"] == mcls.name) for l in NOISE]
            xs = [l * 100 for l in NOISE]
            axes[0].plot(xs, [p["d_auth_mean"] for p in ps], marker="o", label=mcls.name)
            axes[1].plot(xs, [p["n_switch_mean"] for p in ps], marker="o", label=mcls.name)
            axes[2].plot(xs, [p["mean_qoe_mean"] for p in ps], marker="o", label=mcls.name)
        for ax, ttl, yl in zip(axes,
                               ("Authority disagreement D_auth",
                                "Switches per 200-s trial",
                                "Mean delivered QoE"),
                               ("D_auth (fraction of boundaries)", "switches", "QoE")):
            ax.set_xlabel("observation noise  ±% of mapped bandwidth")
            ax.set_title(f"{ttl}\npooled {{40,20,4}} s, dev bank")
            ax.set_ylabel(yl)
            ax.grid(alpha=0.3)
        axes[0].legend(fontsize=8)
        fig.tight_layout()
        fig.savefig(root / "figures/noise_robustness_v7.png", dpi=150)
        print("\nfigure -> figures/noise_robustness_v7.png")
    except Exception as e:                                    # pragma: no cover
        print(f"\n(no figure: {e})")

    print("wrote results/noise_robustness.csv, noise_robustness_pooled.csv, "
          "noise_robustness_trials.json, seed_manifest_noise.csv")


if __name__ == "__main__":
    main()

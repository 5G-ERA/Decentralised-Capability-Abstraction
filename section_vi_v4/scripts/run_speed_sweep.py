"""
Protocol v7 s7.1-s7.2 — development-only noise-by-speed sweep + crossover analysis.

Sweeps hovering half-period T_half in {3, 4, 6, 8, 20, 40} s and edge noise in
{0, 2.5, 5, 7.5, 10}% on DEVELOPMENT seeds (3000+i; held-out 9000-9299 untouched).
Matched design (s6): the same trial seed is reused across every (T_half, noise)
cell, so latent trajectories differ only in oscillation frequency and noise
replicates are identical draws scaled to the level.

Per (T_half, noise, method) the sweep reports every s7.1 output:
  switches; reversals; third-capability migrations; lock occupancy; mean /
  lower-tail (p5, p10) QoE; sub-soft exposure; inferior-placement exposure;
  sustained-change response delay; false-positive transfers (map-preference AND
  matched-counterfactual, s10/s11); false-negative transfers (counterfactual,
  candidate definition); broader-region share; authority disagreement D_auth
  vs the method-specific noise-free execution (s16).

Counterfactual convention (CANDIDATE, to freeze per s11): 6-s assessment
horizon; switch path realises the 2-s lock at q_sw then the target's observed
QoE; retain path keeps the incumbent's observed QoE; no future information.
FN boundary = an unlocked, warm, no-transfer boundary where the best supported
alternative has positive counterfactual net benefit and no transfer to any
capability occurs within the horizon; FN episodes count onsets only.

Outputs (protocol s27 required files):
  results/speed_sweep.csv        per-cell method means and SDs
  results/speed_sweep_trials.json  raw per-trial rows for later mixed-effects
  results/crossover.csv          s7.2 crossover at primary 5% noise
  results/seed_manifest_speed_sweep.csv   s6 manifest
  figures/crossover_v7.png       dQoE and dLock vs T_half (if matplotlib)
"""
import argparse
import csv
import json
import random
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from edca_core import (World, Trajectory, run_trial, outcomes, METHODS, CAPS,
                       load_params, derive_seed, make_snapshot,
                       _authority_series, Q_SW, Q_HARD, DT_LOCK)

T_HALF = (3.0, 4.0, 6.0, 8.0, 20.0, 40.0)
NOISE = (0.0, 0.025, 0.05, 0.075, 0.10)
PRIMARY_NOISE = 0.05
SEED_BASE = 3000            # development bank, purpose = speed sweep (s6)
CF_HORIZON = 6              # candidate matched-counterfactual horizon, s (s11)

METRICS = ("n_switch", "reversals", "migrations", "lock_occupancy",
           "response_delay", "inferior_exposure", "mean_qoe", "p10_qoe",
           "p5_qoe", "sub_soft", "fp_map", "fp_cf", "fn_episodes",
           "fn_exposure", "d_auth", "broader_share")


def q_obs_series(world, traj, noise_level):
    """Regenerate the exact observed-QoE stream a run at this noise level saw
    (same noise sub-stream as run_trial) plus the broader-region flags."""
    rng = random.Random(derive_seed(traj.seed, "noise"))
    qs, brd = [], []
    for t in range(traj.horizon):
        snap = make_snapshot(world, traj, t, rng, noise_level)
        qs.append({c: snap["caps"][c]["q_obs"] for c in CAPS})
        brd.append(snap["B"])
    return qs, brd


def cf_benefit(qs, t, a, o, horizon=CF_HORIZON):
    """Matched counterfactual net benefit of transferring a->o at boundary t
    (s11): switch path realises the lock (boundaries t, t+1 at q_sw) then o's
    observed QoE; retain path keeps a's observed QoE.  No future information
    is given to any method — this is evaluator-only."""
    T = len(qs)
    b = 0.0
    for u in range(t, min(t + horizon, T)):
        sw = Q_SW if u < t + DT_LOCK else qs[u][o]
        b += sw - qs[u][a]
    return b


def trial_metrics(result, traj, qs, brd, auth_nf, warm_len, horizon=CF_HORIZON):
    """s7.1 outputs for one run.  auth_nf = authority series of the SAME
    method on the SAME latent trajectory at zero noise (None for the zero-noise
    run itself).  horizon = matched-counterfactual assessment horizon (s11
    candidate, 6 s; run_cf_horizon.py sweeps it for the freeze decision)."""
    out = outcomes(result, traj)
    T = traj.horizon
    auth = _authority_series(result, traj)

    # authority disagreement vs method-specific noise-free execution (s16)
    out["d_auth"] = (0.0 if auth_nf is None else
                     sum(1 for t in range(T) if auth[t] != auth_nf[t]) / T)
    out["broader_share"] = sum(brd) / T
    out["fp_map"] = out.pop("fp_rate")

    transfers = result["transfers"]
    tr_times = [tr[0] for tr in transfers]
    locked = set()
    for t0 in tr_times:
        locked.update((t0, t0 + 1))

    # counterfactual false positives among realised transfers
    out["fp_cf"] = sum(1 for (t, a, o, *_) in transfers
                       if cf_benefit(qs, t, a, o, horizon) <= 0.0)

    # counterfactual false negatives among retained boundaries
    incumbent = traj.preferred(0)
    inc_at = []
    ti = 0
    for t in range(T):
        inc_at.append(incumbent)
        while ti < len(transfers) and transfers[ti][0] == t:
            incumbent = transfers[ti][2]
            ti += 1
    fn_b = eligible = episodes = 0
    prev_fn = False
    tr_set = set(tr_times)
    for t in range(warm_len, T - horizon):
        if t in locked or t in tr_set:
            prev_fn = False
            continue
        eligible += 1
        a = inc_at[t]
        alts = [o for o in CAPS if o != a and qs[t][o] >= Q_HARD]
        best = max((cf_benefit(qs, t, a, o, horizon) for o in alts), default=0.0)
        timely = any(t <= u < t + horizon for u in tr_times)
        is_fn = best > 0.0 and not timely
        fn_b += is_fn
        episodes += is_fn and not prev_fn
        prev_fn = is_fn
    out["fn_episodes"] = episodes
    out["fn_exposure"] = fn_b / max(eligible, 1)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=30, help="trials per cell")
    ap.add_argument("--config", default=str(Path(__file__).parent.parent /
                                            "config/frozen_candidate_v1.json"))
    args = ap.parse_args()

    base = load_params(args.config)
    root = Path(__file__).parent.parent
    world = World()
    rows = []
    manifest = []

    # noise-free executions first: D_auth reference per (T_half, trial, method)
    auth_ref = {}
    for th in T_HALF:
        for i in range(args.n):
            seed = SEED_BASE + i
            traj = Trajectory("sweep", seed, world, period_override=th,
                              amp_override=base.get("hover_amp"))
            for lam in NOISE:
                manifest.append({
                    "seed": seed, "bank": "development", "family": f"T{th:g}",
                    "latent_trajectory_id": f"sw-{i:03d}",
                    "noise_replicate_id": f"r{derive_seed(seed, 'noise'):x}"[:12],
                    "noise_level": lam, "parameter_grid_id": "frozen_candidate_v1",
                    "purpose": "speed sweep",
                })
            qs0, brd = q_obs_series(world, traj, 0.0)
            for mcls in METHODS:
                p = dict(base, noise_level=0.0)
                res = run_trial(mcls, traj, p)
                auth_ref[(th, i, mcls.name)] = _authority_series(res, traj)
                m = trial_metrics(res, traj, qs0, brd, None, base["W_R"])
                m.update(t_half=th, noise=0.0, method=mcls.name, seed=seed)
                rows.append(m)

    for th in T_HALF:
        for lam in NOISE:
            if lam == 0.0:
                continue
            for i in range(args.n):
                seed = SEED_BASE + i
                traj = Trajectory("sweep", seed, world, period_override=th,
                                  amp_override=base.get("hover_amp"))
                qs, brd = q_obs_series(world, traj, lam)
                for mcls in METHODS:
                    p = dict(base, noise_level=lam)
                    res = run_trial(mcls, traj, p)
                    m = trial_metrics(res, traj, qs, brd,
                                      auth_ref[(th, i, mcls.name)], base["W_R"])
                    m.update(t_half=th, noise=lam, method=mcls.name, seed=seed)
                    rows.append(m)

    # ---- per-cell summary ------------------------------------------------
    cells = {}
    for r in rows:
        cells.setdefault((r["t_half"], r["noise"], r["method"]), []).append(r)

    with open(root / "results/speed_sweep.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t_half", "rho_lock", "noise_level", "method", "n"] +
                   [f"{k}_{s}" for k in METRICS for s in ("mean", "sd")])
        for (th, lam, meth) in sorted(cells, key=lambda c: (c[0], c[1], c[2])):
            rs = cells[(th, lam, meth)]
            row = [th, round(DT_LOCK / th, 4), lam, meth, len(rs)]
            for k in METRICS:
                vals = [r[k] for r in rs]
                row += [round(st.mean(vals), 5),
                        round(st.stdev(vals) if len(vals) > 1 else 0.0, 5)]
            w.writerow(row)

    with open(root / "results/speed_sweep_trials.json", "w") as f:
        json.dump(rows, f, indent=0)

    with open(root / "results/seed_manifest_speed_sweep.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(manifest[0]))
        w.writeheader()
        w.writerows(manifest)

    # ---- s7.2 crossover at primary noise --------------------------------
    xrows = []
    for th in T_HALF:
        ref = cells[(th, PRIMARY_NOISE, "qoe_max")]
        ref_q = st.mean(r["mean_qoe"] for r in ref)
        ref_l = st.mean(r["lock_occupancy"] for r in ref)
        ref_s = st.mean(r["n_switch"] for r in ref)
        for mcls in METHODS:
            rs = cells[(th, PRIMARY_NOISE, mcls.name)]
            # paired per-trial deltas vs QoE-Max on the same latent trajectory
            dq = [a["mean_qoe"] - b["mean_qoe"] for a, b in zip(rs, ref)]
            xrows.append({
                "t_half": th, "rho_lock": round(DT_LOCK / th, 4),
                "method": mcls.name, "noise_level": PRIMARY_NOISE, "n": len(rs),
                "d_qoe_mean": round(st.mean(dq), 5),
                "d_qoe_sd": round(st.stdev(dq), 5),
                "d_lock_occupancy": round(st.mean(r["lock_occupancy"] for r in rs) - ref_l, 5),
                "d_switches": round(st.mean(r["n_switch"] for r in rs) - ref_s, 5),
                "qoe_max_mean_qoe": round(ref_q, 5),
            })
    with open(root / "results/crossover.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(xrows[0]))
        w.writeheader()
        w.writerows(xrows)

    # ---- console summary (primary noise) ---------------------------------
    print(f"speed sweep: {len(rows)} runs "
          f"({len(T_HALF)} T_half x {len(NOISE)} noise x {args.n} trials x {len(METHODS)} methods)")
    show = ("n_switch", "reversals", "lock_occupancy", "response_delay",
            "inferior_exposure", "mean_qoe", "p5_qoe", "fp_cf", "fn_episodes", "d_auth")
    for th in T_HALF:
        print(f"\n--- T_half {th:g} s   (noise {PRIMARY_NOISE:.0%}, rho_L={DT_LOCK/th:.3f}, "
              f"broader {st.mean(r['broader_share'] for r in cells[(th, PRIMARY_NOISE, 'qoe_max')]):.2f})")
        print(f"    {'method':<22}" + "".join(f"{k[:9]:>10}" for k in show))
        for mcls in METHODS:
            rs = cells[(th, PRIMARY_NOISE, mcls.name)]
            print(f"    {mcls.name:<22}" +
                  "".join(f"{st.mean(r[k] for r in rs):>10.3f}" for k in show))

    # ---- figure -----------------------------------------------------------
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
        for mcls in METHODS:
            if mcls.name == "qoe_max":
                continue
            xs = list(T_HALF)
            dq = [next(r for r in xrows if r["t_half"] == th and r["method"] == mcls.name)
                  for th in T_HALF]
            axes[0].plot(xs, [r["d_qoe_mean"] for r in dq], marker="o", label=mcls.name)
            axes[1].plot(xs, [r["d_lock_occupancy"] for r in dq], marker="o", label=mcls.name)
        for ax, ttl in zip(axes, ("dQoE vs QoE-Max", "dLock occupancy vs QoE-Max")):
            ax.axhline(0, color="k", lw=0.8)
            ax.set_xscale("log")
            ax.set_xticks(list(T_HALF))
            ax.set_xticklabels([f"{v:g}" for v in T_HALF])
            ax.set_xlabel("hovering half-period T_half (s)")
            ax.set_title(f"{ttl}  (noise 5%, dev bank)")
            ax.grid(alpha=0.3)
        axes[0].set_ylabel("delta vs QoE-Max")
        axes[0].legend(fontsize=8)
        fig.tight_layout()
        fig.savefig(root / "figures/crossover_v7.png", dpi=150)
        print(f"\nfigure -> figures/crossover_v7.png")
    except Exception as e:                                    # pragma: no cover
        print(f"\n(no figure: {e})")

    print("wrote results/speed_sweep.csv, crossover.csv, "
          "speed_sweep_trials.json, seed_manifest_speed_sweep.csv")


if __name__ == "__main__":
    main()

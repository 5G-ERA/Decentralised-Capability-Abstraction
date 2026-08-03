"""Diagnostic: decompose D_auth into episode count x episode length.

D_auth counts BOUNDARIES at which the authority differs from the method's own
noise-free execution.  Two very different failure modes give the same number:
  - many one-boundary disagreements that immediately self-correct (churn), or
  - few disagreements that persist for a long stretch (a latched divergence).
This prints, per method and noise level, the number of disagreement RUNS
(episodes) and their mean length, pooled over the three frozen families.
"""
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from edca_core import (World, Trajectory, run_trial, METHODS, load_params,
                       _authority_series)

T_HALF = (40.0, 20.0, 4.0)
FAMILY_OF = {40.0: "low_freq", 20.0: "normal", 4.0: "high_freq"}
NOISE = (0.05, 0.10, 0.15, 0.20)
SEED_BASE, N = 3000, 30

base = load_params(Path(__file__).resolve().parent.parent /
                   "config/frozen_candidate_v1.json")
world = World()

acc = {}
for th in T_HALF:
    for i in range(N):
        traj = Trajectory(FAMILY_OF[th], SEED_BASE + i, world,
                          period_override=th, amp_override=base.get("hover_amp"))
        for mcls in METHODS:
            ref = _authority_series(run_trial(mcls, traj, dict(base, noise_level=0.0)),
                                    traj)
            for lam in NOISE:
                auth = _authority_series(
                    run_trial(mcls, traj, dict(base, noise_level=lam)), traj)
                runs, cur = [], 0
                for a, b in zip(auth, ref):
                    if a != b:
                        cur += 1
                    elif cur:
                        runs.append(cur)
                        cur = 0
                if cur:
                    runs.append(cur)
                d = acc.setdefault((lam, mcls.name), {"eps": [], "len": [], "d": []})
                d["eps"].append(len(runs))
                d["len"] += runs
                d["d"].append(sum(runs) / len(auth))

print(f"{'method':<22}{'noise':>7}{'D_auth':>9}{'episodes':>10}"
      f"{'mean len':>10}{'max len':>9}")
out = []
for mcls in METHODS:
    for lam in NOISE:
        d = acc[(lam, mcls.name)]
        row = {
            "method": mcls.name, "noise_level": lam,
            "d_auth_mean": round(st.mean(d["d"]), 5),
            "disagreement_episodes_per_trial": round(st.mean(d["eps"]), 4),
            "mean_episode_len_s": round(st.mean(d["len"]), 3) if d["len"] else 0.0,
            "max_episode_len_s": max(d["len"]) if d["len"] else 0,
            "n_trials": len(d["d"]),
        }
        out.append(row)
        print(f"{row['method']:<22}{lam:>7.0%}{row['d_auth_mean']:>9.4f}"
              f"{row['disagreement_episodes_per_trial']:>10.2f}"
              f"{row['mean_episode_len_s']:>10.2f}{row['max_episode_len_s']:>9d}")

import csv
p = Path(__file__).resolve().parent.parent / "results/d_auth_episode_decomposition.csv"
with open(p, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(out[0]))
    w.writeheader()
    w.writerows(out)
print(f"\nwrote results/{p.name}")

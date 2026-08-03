"""
Development-bank calibration sweep (protocol s13).

Sweeps the candidate sets for alpha_X, eps_sw, T_K on the development bank
only (seeds 1000-12xx) and applies the declared selection rule:

    minimise  mean ordinary switches + lock occupancy (oscillation burden)
    subject to  mean sustained-change response delay <= DELAY_BOUND
    and         mean false-positive transfers <= FP_BOUND

Reports the full grid for Full E-DCA and the induced behaviour of the two
ablations at the selected point (they share the frozen parameters).
"""
import json
import statistics as st

from edca_core import (World, Trajectory, run_trial, outcomes, FAMILIES,
                       DEFAULT_PARAMS, FullEDCA, NoContext, NoPersistence)
from run_dev import DEV_SEED_BASE

ALPHAS = (0.15, 0.3, 0.5)
MARGINS = (0.02, 0.05, 0.10)
HORIZONS = (4.0, 6.0, 12.0)
N_PER_FAMILY = 30
DELAY_BOUND = 10.0     # s, prespecified upper bound (s13)
FP_BOUND = 0.2         # mean noise-induced false transfers per trial


def eval_config(params, mcls=FullEDCA, n=N_PER_FAMILY):
    world = World()
    agg = {"n_switch": [], "fp_rate": [], "reversals": [], "migrations": [],
           "lock_occupancy": [], "response_delay": [], "mean_qoe": []}
    for fam in FAMILIES:
        for i in range(n):
            traj = Trajectory(fam, DEV_SEED_BASE[fam] + i, world,
                              amp_override=params.get("hover_amp"))
            out = outcomes(run_trial(mcls, traj, params), traj)
            for k in agg:
                agg[k].append(out[k])
    return {k: st.mean(v) for k, v in agg.items()}


def main():
    grid = []
    for a in ALPHAS:
        for e in MARGINS:
            for tk in HORIZONS:
                p = dict(DEFAULT_PARAMS, alpha_X=a, eps_sw=e, T_K=tk)
                s = eval_config(p)
                s.update(alpha_X=a, eps_sw=e, T_K=tk)
                grid.append(s)
                print(f"aX={a:<5} eps={e:<5} TK={tk:<5} | sw={s['n_switch']:6.2f} "
                      f"fp={s['fp_rate']:5.2f} rev={s['reversals']:6.2f} "
                      f"mig={s['migrations']:5.2f} lock={s['lock_occupancy']:.3f} "
                      f"delay={s['response_delay']:6.2f} QoE={s['mean_qoe']:.3f}",
                      flush=True)

    feasible = [g for g in grid
                if g["response_delay"] <= DELAY_BOUND and g["fp_rate"] <= FP_BOUND]
    pool = feasible or grid
    best = min(pool, key=lambda g: g["n_switch"] + 10 * g["lock_occupancy"])
    print("\nSELECTED (dev candidates):",
          json.dumps({k: best[k] for k in ("alpha_X", "eps_sw", "T_K")}))
    print(f"  feasible configs: {len(feasible)}/{len(grid)}")

    sel = dict(DEFAULT_PARAMS, alpha_X=best["alpha_X"], eps_sw=best["eps_sw"],
               T_K=best["T_K"])
    for mcls in (FullEDCA, NoContext, NoPersistence):
        s = eval_config(sel, mcls)
        print(f"  {mcls.name:<22} sw={s['n_switch']:6.2f} fp={s['fp_rate']:5.2f} "
              f"rev={s['reversals']:6.2f} mig={s['migrations']:5.2f} "
              f"lock={s['lock_occupancy']:.3f} delay={s['response_delay']:6.2f} "
              f"QoE={s['mean_qoe']:.3f}")

    with open("../results/calibration_grid.json", "w") as f:
        json.dump({"grid": grid, "selected": best,
                   "rule": f"min sw+10*lock s.t. delay<={DELAY_BOUND}, fp<={FP_BOUND}",
                   "dev_seeds": DEV_SEED_BASE, "n_per_family": N_PER_FAMILY}, f, indent=1)
    print("wrote ../results/calibration_grid.json")


if __name__ == "__main__":
    main()

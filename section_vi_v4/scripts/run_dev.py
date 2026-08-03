"""
E-DCA v4 development runner — protocol s13 development bank.

Dev bank seeds: 1000-1xxx (held-out bank will use 9000-9299 and is NEVER
touched here).  Runs the 6-method matrix on matched trials and prints the
primary outcomes per family, plus the Risk diagnostics the development review
must examine (distributions of X_real, K_base, K_ctx; frequency of zero
experience-relative Risk; proportion of candidate transfers changed by Risk).
"""
import argparse
import json
import statistics as st
import sys

from edca_core import (World, Trajectory, run_trial, outcomes, METHODS, CAPS,
                       FAMILIES, DEFAULT_PARAMS, k_base, P_NEXT, clip01)

DEV_SEED_BASE = {"normal": 1000, "high_freq": 1100, "low_freq": 1200}


def run_bank(n_per_family, params, families=FAMILIES):
    world = World()
    rows = []
    for fam in families:
        for i in range(n_per_family):
            traj = Trajectory(fam, DEV_SEED_BASE[fam] + i, world,
                              amp_override=params.get("hover_amp"))
            for mcls in METHODS:
                res = run_trial(mcls, traj, params)
                out = outcomes(res, traj)
                out.update(method=res["method"], family=fam, seed=traj.seed)
                rows.append(out)
    return rows


def summarise(rows):
    keys = ("n_switch", "fp_rate", "reversals", "migrations", "lock_occupancy",
            "response_delay", "inferior_exposure", "mean_qoe", "p10_qoe")
    by = {}
    for r in rows:
        by.setdefault((r["family"], r["method"]), []).append(r)
    fams = sorted({f for f, _ in by})
    for fam in fams:
        print(f"\n--- {fam}  (n={len(by[(fam, next(m for f, m in by if f == fam))])})")
        hdr = f"    {'method':<22}" + "".join(f"{k[:9]:>10}" for k in keys)
        print(hdr)
        for mcls in METHODS:
            m = mcls.name
            rs = by.get((fam, m), [])
            if not rs:
                continue
            vals = [st.mean(r[k] for r in rs) for k in keys]
            print(f"    {m:<22}" + "".join(f"{v:>10.3f}" for v in vals))


def risk_diagnostics(n_per_family, params):
    """Development-review diagnostics (protocol s13): X_real / K distributions,
    zero-Risk frequency, and transfers changed by Risk adjustment for Full E-DCA."""
    from edca_core import FullEDCA
    world = World()
    xs, kbs, kcs = [], [], []
    zero_k = total_k = 0
    changed = cand = 0
    tk = params["T_K"]
    for fam in FAMILIES:
        for i in range(n_per_family):
            traj = Trajectory(fam, DEV_SEED_BASE[fam] + i, world,
                              amp_override=params.get("hover_amp"))
            res = run_trial(FullEDCA, traj, params, trace=True)
            for rec in res["records"]:
                d = rec["decision"]
                if "V" not in d:
                    continue
                a = d["incumbent"]
                for o in CAPS:
                    if o == a:
                        continue
                    x = rec["X_real"][o]
                    kb = k_base(x, tk)
                    kc = P_NEXT * rec["snap"]["B"] * kb
                    xs.append(x); kbs.append(kb); kcs.append(kc)
                    total_k += 1
                    if kb == 0.0:
                        zero_k += 1
                # would the un-adjusted arbiter (X_real alone) transfer?
                sup = d["supported"]
                raw_w = max(sup, key=lambda o: rec["X_real"][o])
                adj_w = d["target"]
                if raw_w != a:
                    cand += 1
                    if adj_w == a:
                        changed += 1
    def q(v, p):
        s = sorted(v); return s[int(p * (len(s) - 1))]
    print("\n--- Risk diagnostics (Full E-DCA, dev bank)")
    print(f"    X_real  (alt candidates): median {q(xs, .5):.3f}  IQR [{q(xs, .25):.3f}, {q(xs, .75):.3f}]")
    print(f"    K_base                  : median {q(kbs, .5):.4f}  IQR [{q(kbs, .25):.4f}, {q(kbs, .75):.4f}]")
    print(f"    K_ctx                   : median {q(kcs, .5):.4f}  IQR [{q(kcs, .25):.4f}, {q(kcs, .75):.4f}]")
    print(f"    zero experience-relative Risk: {zero_k}/{total_k} = {zero_k/max(total_k,1):.3%}")
    print(f"    raw-preference transfers suppressed by Risk+margin: {changed}/{cand} = "
          f"{changed/max(cand,1):.3%}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20, help="trials per family")
    ap.add_argument("--alpha_X", type=float)
    ap.add_argument("--eps_sw", type=float)
    ap.add_argument("--T_K", type=float)
    ap.add_argument("--W_R", type=int)
    ap.add_argument("--X0", type=float)
    ap.add_argument("--diag", action="store_true", help="risk diagnostics")
    ap.add_argument("--json", help="dump summary rows to file")
    args = ap.parse_args()

    params = dict(DEFAULT_PARAMS)
    for k in ("alpha_X", "eps_sw", "T_K", "W_R", "X0"):
        v = getattr(args, k)
        if v is not None:
            params[k] = v

    print(f"params: {json.dumps({k: params[k] for k in ('alpha_X','eps_sw','T_K','W_R','X0')})}")
    rows = run_bank(args.n, params)
    summarise(rows)
    if args.diag:
        risk_diagnostics(args.n, params)
    if args.json:
        with open(args.json, "w") as f:
            json.dump(rows, f, indent=1)
        print(f"\nwrote {args.json}")

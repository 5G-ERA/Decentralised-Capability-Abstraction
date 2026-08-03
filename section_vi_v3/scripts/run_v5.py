"""Sequential Monte Carlo for the V13 / Protocol-v5 Regret-Risk substrate.

  python3 run_v5.py --bank eval          # frozen held-out evaluation
  python3 run_v5.py --bank dev           # development bank

Reports the V13 Sec VI comparator table (Global Utility, QoE Hysteresis, RTA,
SU-A, DCA-S, DCA-C), paired CIs, scenario acceptance, and the V13 hypothesis
checks H2/H3/H4/H6/H7. Frozen development parameters live in
config/frozen_v5.json and require Renxi's independent review (Annex A TBD).
"""
import argparse
import json
import math
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dca_v3 import Params, metrics
import scenarios as S
from dca_v5 import make_policies_v5, run_episode_v5, RegretRiskPolicy

BASELINES = ["Utility", "QoE-Hyst", "RTA", "SU-A"]
PROPOSED = ["DCA-S", "DCA-C"]
ALL = BASELINES + PROPOSED
Z = 1.96


def paired_ci(diffs):
    n = len(diffs)
    if n < 2:
        return 0.0, float("inf")
    m = statistics.mean(diffs)
    sd = statistics.stdev(diffs)
    return m, Z * sd / math.sqrt(n)


def run_bank(seeds, p, scenario):
    fn = {"crossing": S.crossing, "hover": S.hover, "hover_depart": S.hover_depart}[scenario]
    out = []
    for s in seeds:
        pols = make_policies_v5(p)
        r = run_episode_v5(fn(s, p), p, pols)
        row = {"seed": s, "scenario": scenario,
               "context_occupancy": r["context_occupancy"],
               "context_entries": r["context_entries"]}
        for name, tr in r["policies"].items():
            row[name] = metrics(tr, p)
        # identity + rH diagnostics from the DCA policy objects
        ds = next(x for x in pols if x.name == "DCA-S")
        dc = next(x for x in pols if x.name == "DCA-C")
        row["_ident"] = (ds.tr.ordinary_switch_times == dc.tr.ordinary_switch_times and
                         ds.tr.ordinary_switch_targets == dc.tr.ordinary_switch_targets)
        row["_rH_peak"] = _peak_rH(ds, p)
        out.append(row)
    return out


def _peak_rH(ds: RegretRiskPolicy, p):
    peak = 1.0
    for t in sorted({r["t_avail"] for r in ds.records}):
        acc = sum(r["ell"] for r in ds.records if t >= r["t_avail"])
        peak = max(peak, min(1 + p.beta_H * acc, p.rH_cap))
    return peak


def sequential_mc(p, scenario, bank, n0=60, batch=20, nmax=200):
    seeds = list(bank)
    rows, n = [], 0
    prec = {}
    pairs = [("DCA-C", "DCA-S"), ("DCA-S", "QoE-Hyst")]
    while True:
        take = n0 if n == 0 else batch
        chunk = seeds[n:n + take]
        if not chunk:
            break
        rows += run_bank(chunk, p, scenario)
        n += len(chunk)
        ok = True
        for a, b in pairs:
            dq = [r[a]["mean_qoe"] - r[b]["mean_qoe"] for r in rows]
            ds = [r[a]["ordinary_switches"] - r[b]["ordinary_switches"] for r in rows]
            mq, hq = paired_ci(dq)
            ms, hs = paired_ci(ds)
            prec[f"{a}-{b}"] = {"dQoE": mq, "hw_qoe": hq, "dSwitch": ms, "hw_switch": hs}
            if hq >= 0.01 or hs >= 0.25:
                ok = False
        if ok or n >= nmax:
            return rows, n, prec, ok
    return rows, n, prec, False


def agg(rows, key, field):
    v = [r[key][field] for r in rows if r[key][field] is not None]
    return statistics.mean(v) if v else float("nan")


def table(rows):
    t = {}
    for m in ALL:
        t[m] = {
            "mean_qoe": agg(rows, m, "mean_qoe"),
            "p10": agg(rows, m, "p10"),
            "worst_decile": agg(rows, m, "worst_decile_qoe"),
            "cum_regret": agg(rows, m, "cumulative_regret"),
            "ordinary_switches": agg(rows, m, "ordinary_switches"),
            "rapid_reversals": agg(rows, m, "rapid_reversals"),
            "lock_occupancy": agg(rows, m, "lock_occupancy"),
            "context_interventions": agg(rows, m, "context_interventions"),
        }
    return t


def acceptance(rows, scenario):
    c = {}
    if scenario == "crossing":
        c["H2 clean crossing hands over (DCA-S ordinary)"] = (
            sum(1 for r in rows if r["DCA-S"]["first_switch_kind"] == "ordinary") / len(rows),
            lambda v: v >= 0.95)
        c["H4 strict identity DCA-S==DCA-C (clean crossing)"] = (
            sum(1 for r in rows if r["_ident"]) / len(rows), lambda v: v >= 0.99)
    if scenario in ("hover", "hover_depart"):
        c["H3 r^H activates (peak>1.05 majority)"] = (
            sum(1 for r in rows if r["_rH_peak"] > 1.05) / len(rows), lambda v: v >= 0.5)
        c["DCA-S more stable than QoE-Hyst (fewer switches)"] = (
            agg(rows, "QoE-Hyst", "ordinary_switches") - agg(rows, "DCA-S", "ordinary_switches"),
            lambda v: v > 0)
        c["DCA-S more stable than Global Utility"] = (
            agg(rows, "Utility", "ordinary_switches") - agg(rows, "DCA-S", "ordinary_switches"),
            lambda v: v > 0)
    if scenario == "hover_depart":
        c["H6 persistent acquisition (DCA-S acquires departure)"] = (
            sum(1 for r in rows if r["DCA-S"]["acquired"]) / len(rows), lambda v: v >= 0.95)
    c["H7 no safety event in ordinary history (local_while_safe==0)"] = (
        sum(r[m]["local_while_safe"] for r in rows for m in ALL), lambda v: v == 0)
    return {k: {"value": v, "pass": bool(f(v))} for k, (v, f) in c.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bank", default="eval", choices=["dev", "eval"])
    ap.add_argument("--out", default=None)
    ap.add_argument("--c_opp_scale", type=float, default=0.25)
    ap.add_argument("--WQ", type=int, default=4)
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()

    p = Params(c_opp_scale=a.c_opp_scale, WQ=a.WQ, alpha_E=0.50, L_subject="incumbent")
    bank = list(S.BANKS[a.bank])
    res = {"bank": a.bank, "substrate": "V13 Regret-Risk (Protocol v5)",
           "params": p.__dict__.copy(), "scenarios": {}}
    for scen in ("crossing", "hover", "hover_depart"):
        rows, n, prec, stopped = sequential_mc(p, scen, bank)
        res["scenarios"][scen] = {
            "n_trajectories": n, "precision_reached": stopped, "paired": prec,
            "table": table(rows), "acceptance": acceptance(rows, scen),
            "mean_context_occupancy": statistics.mean(r["context_occupancy"] for r in rows),
            "mean_rH_peak_DCA-S": statistics.mean(r["_rH_peak"] for r in rows),
        }
    if a.out:
        os.makedirs(os.path.dirname(a.out), exist_ok=True)
        with open(a.out, "w") as f:
            json.dump(res, f, indent=2, default=str)
    if not a.quiet:
        report(res)
    return res


def report(res):
    print(f"\n{'='*80}\nDCA v5 — {res['substrate']} — bank: {res['bank']}\n{'='*80}")
    for scen, r in res["scenarios"].items():
        print(f"\n--- {scen}  (n={r['n_trajectories']}, precision "
              f"{'REACHED' if r['precision_reached'] else 'NOT reached'}, "
              f"mean rH-peak(DCA-S)={r['mean_rH_peak_DCA-S']:.2f})")
        print(f"    {'method':<11}{'QoE':>7}{'p10':>7}{'worst10':>9}{'regret':>8}"
              f"{'ord.sw':>8}{'rapid':>7}{'lock':>7}{'condIv':>8}")
        for m, v in r["table"].items():
            tag = " *" if m in PROPOSED else "  "
            print(f"  {tag}{m:<11}{v['mean_qoe']:>7.3f}{v['p10']:>7.3f}{v['worst_decile']:>9.3f}"
                  f"{v['cum_regret']:>8.2f}{v['ordinary_switches']:>8.2f}"
                  f"{v['rapid_reversals']:>7.2f}{v['lock_occupancy']:>7.3f}"
                  f"{v['context_interventions']:>8.2f}")
        for k, v in r["paired"].items():
            print(f"    paired {k:<16} dQoE={v['dQoE']:+.4f}(+-{v['hw_qoe']:.4f})  "
                  f"dSwitch={v['dSwitch']:+.3f}(+-{v['hw_switch']:.3f})")
        for k, v in r["acceptance"].items():
            print(f"    [{'PASS' if v['pass'] else 'FAIL'}] {k:<52}= {v['value']}")
    print()


if __name__ == "__main__":
    main()

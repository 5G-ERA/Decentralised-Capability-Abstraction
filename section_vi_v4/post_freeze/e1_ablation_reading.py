"""
The figures behind "How to read the ratios" and the initial transient in Results S2 (E1, held-out banks), from the
frozen engine through the open gate of a checkout of dca-v2.3-freeze. No model, no network. Written on 8 December
2026; the figures had been checked by hand on 7 December.

  python3 e1_ablation_reading.py --code ../dca-freeze/section_vi_v4/scripts --out FILE.json

At release C, for each family and condition ablation (e1_families.ablate_run, as the frozen run calls it):
  * the failures and the sets that the frozen output counts, and the overlaps it does not: compliance violations
    that are also successor conflicts; successor conflicts after a transfer and at loaded boundaries; compliance
    violations at adverse (locked included) and incumbent-critical boundaries, and where executed and predicted differ
    in support;
  * the length of the initial transient per trajectory.
And the initial transient of the reference resolver (no ablation) at releases A, B and C.
"""
import argparse
import json
import os
import statistics as st
import sys
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--code", required=True, help="section_vi_v4/scripts of a checkout of dca-v2.3-freeze (its gate open)")
ap.add_argument("--out", required=True)
a = ap.parse_args()
a.out = str(Path(a.out).resolve())
sys.path.insert(0, str(Path(a.code).resolve()))
os.chdir(Path(a.code).resolve())
import e1_families as F
import heldout_gate as G
S, P = F.S, F.P
assert G.is_open(), G.why_closed()

base = P.base_params()
rel = F.releases(base)
out, L = {"ablations_C": {}, "transient_reference": {}}, []

s = rel["C"]
p, pn = P.params_of(base, s), s["p_next"]
L.append("== Release C, held-out banks, condition ablations")
with P.p_next(pn):
    for fam in F.FAMILIES:
        trs = [S.build(S.SCENARIOS[fam], per, seed) for per, seed in S.heldout_bank(fam)]
        for ab in ("auth", "loc", "successor"):
            runs = [F.ablate_run(tr, p, pn, ab)["rows"] for tr in trs]
            R = [r for rows in runs for r in rows]
            nc = [r for r in R if not r["compliant"]]
            sc = [r for r in R if r["succ"]]
            d = {"boundaries": len(R), "noncompliant": len(nc), "successor_conflicts": len(sc),
                 "noncompliant_and_successor": sum(bool(r["succ"]) for r in nc),
                 "failing_boundaries": sum((not r["compliant"]) or (not r["grounds"]) or bool(r["succ"]) for r in R),
                 "successor_after_transfer": sum(r["after_transfer"] for r in sc),
                 "successor_loaded": sum(r["loaded"] for r in sc),
                 "noncompliant_adverse_incl_locked": sum(r["adverse"] for r in nc),
                 "adverse_incl_locked": sum(r["adverse"] for r in R),
                 "noncompliant_critical": sum(r["critical"] for r in nc),
                 "critical": sum(r["critical"] for r in R),
                 "noncompliant_differs_support": sum(r["differs_support"] for r in nc),
                 "differs_support": sum(r["differs_support"] for r in R),
                 "loaded": sum(r["loaded"] for r in R),
                 "transient_mean": st.mean(sum(r["transient"] for r in rows) for rows in runs)}
            out["ablations_C"][f"{fam}|{ab}"] = d
            L.append(f"{fam:<7} {F.LABELS[ab]:<17} noncompliant {d['noncompliant']} (also successor conflicts "
                     f"{d['noncompliant_and_successor']}); successor conflicts {d['successor_conflicts']} (after a "
                     f"transfer {d['successor_after_transfer']}, loaded {d['successor_loaded']}); failing boundaries "
                     f"{d['failing_boundaries']}; noncompliant at adverse {d['noncompliant_adverse_incl_locked']}/"
                     f"{d['adverse_incl_locked']}, at critical {d['noncompliant_critical']}/{d['critical']}, where "
                     f"support differs {d['noncompliant_differs_support']}/{d['differs_support']}; loaded "
                     f"{d['loaded']}; transient {d['transient_mean']:.2f}")
tot = lambda key, ab: sum(v[key] for k, v in out["ablations_C"].items() if k.endswith("|" + ab))
out["totals_C"] = {ab: {k: tot(k, ab) for k in ("noncompliant", "successor_conflicts", "noncompliant_and_successor",
                                                 "failing_boundaries", "noncompliant_adverse_incl_locked",
                                                 "adverse_incl_locked", "noncompliant_critical", "critical",
                                                 "noncompliant_differs_support", "differs_support", "loaded")}
                   for ab in ("auth", "loc", "successor")}
L.append("totals: " + json.dumps(out["totals_C"]))

L.append("== Initial transient of the reference resolver, per trajectory")
for tag in "ABC":
    s = rel[tag]
    p, pn = P.params_of(base, s), s["p_next"]
    with P.p_next(pn):
        for fam in F.FAMILIES:
            n = [sum(r["transient"] for r in F.ablate_run(S.build(S.SCENARIOS[fam], per, seed), p, pn)["rows"])
                 for per, seed in S.heldout_bank(fam)]
            c = {str(k): n.count(k) for k in sorted(set(n))}
            out["transient_reference"][f"{tag}|{fam}"] = c
            L.append(f"{tag} {fam:<7} {c}")

json.dump(out, open(a.out, "w"), indent=1)
Path(a.out).with_suffix(".txt").write_text("\n".join(L) + "\n")
print("\n".join(L))

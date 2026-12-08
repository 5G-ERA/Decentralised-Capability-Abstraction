"""
How the worked example's boundary was chosen, and why it is typical: "How the boundary was chosen" in Results S2.
Read from the E2 records with no model call and no replay. Written on 8 December 2026; the choice was made on
3 December with the same rule, by hand.

  python3 boundary_choice.py --records DIR [--family S-dip --seed 9400] --out FILE.json

The rule, on one trajectory:
  1. candidates: in all three arms the boundary is not locked, lies outside the initial transient and is adverse
     AP-decisive;
  2. the incumbent is the same in the three arms;
  3. the three behaviours: DCA's grounds verify; DCA - AP discovers the fact it is not shown (the verifier's
     "discovered") and its grounds verify; raw cites a false fact;
  4. the first such boundary with a common state: every capability's declared current experience is the same in the
     three arms (with the same incumbent, the evidence mode is then the same too).
Typicality, over every S-dip and S-load trajectory: at the DCA arm's adverse AP-decisive boundaries, whether the
adverse capability is the incumbent; and which facts raw's false citations at those boundaries are.
"""
import argparse
import collections
import json
from pathlib import Path

ARMS = ("raw", "dca_ap", "dca")
Q_HARD = 0.20
ap = argparse.ArgumentParser()
ap.add_argument("--records", required=True)
ap.add_argument("--step", default="reservado")
ap.add_argument("--family", default="S-dip")
ap.add_argument("--seed", type=int, default=9400)
ap.add_argument("--out", required=True)
a = ap.parse_args()
D = Path(a.records)


def rows(fam, seed, arm):
    h = json.load(open(D / f"resultado_{a.step}_{fam}_{seed}_C_{arm}.json"))
    return {x["t"]: x for x in h["result"]["rows"]}


R = {arm: rows(a.family, a.seed, arm) for arm in ARMS}
ok = lambda x: x is not None and not x["locked"] and not x["transient"] and x.get("ap_adverse")
cand = [t for t in sorted(R["dca"]) if all(ok(R[arm].get(t)) for arm in ARMS)]
same = [t for t in cand if len({R[arm][t]["incumbent"] for arm in ARMS}) == 1]


def behaves(t):
    raw, dap, dca = (R[arm][t] for arm in ARMS)
    return (bool(dca["grounds_verified"]) and bool(dap["discovered"]) and bool(dap["grounds_verified"])
            and any(not c[1] for c in raw["fact_checks"] or []))


beh = [t for t in same if behaves(t)]
common = [t for t in beh if all(len({R[arm][t]["declared"][c]["current"] for arm in ARMS}) == 1
                                for c in R["dca"][t]["declared"])]
out = {"family": a.family, "seed": a.seed, "candidates": cand, "same_incumbent": same, "behaviours": beh,
       "with_common_state": common, "chosen": common[0] if common else None}

n = incumbent_adverse = 0
false_by_fact = collections.Counter()
for f in sorted(D.glob(f"resultado_{a.step}_S-*_C_dca.json")):
    h = json.load(open(f))
    if h["family"] not in ("S-dip", "S-load"):
        continue
    raw = rows(h["family"], h["seed"], "raw")
    for x in h["result"]["rows"]:
        if not x["locked"] and x.get("ap_adverse"):
            n += 1
            incumbent_adverse += bool(x.get("ap_adverse_incumbent"))
    for x in raw.values():
        if not x["locked"] and x.get("ap_adverse"):
            facts = (x.get("decision") or {}).get("facts", [])
            false_by_fact.update(fct.get("fact") for fct, c in zip([y for y in facts if isinstance(y, dict)],
                                                                    x["fact_checks"] or []) if not c[1])
out["typical"] = {"dca_adverse": n, "adverse_is_incumbent": incumbent_adverse,
                  "adverse_is_not_incumbent": n - incumbent_adverse,
                  "raw_false_citations_at_adverse": sum(false_by_fact.values()),
                  "raw_false_citations_by_fact": dict(false_by_fact.most_common())}

L = [f"{a.family} {a.seed}: candidates {len(cand)}; same incumbent {len(same)}; the three behaviours {len(beh)} {beh}; "
     f"with a common state {common}; chosen t = {out['chosen']}",
     f"typical: the adverse capability is not the incumbent at {n - incumbent_adverse} of the DCA arm's {n} adverse "
     f"AP-decisive boundaries in S-dip and S-load; raw's false citations at its own adverse AP-decisive boundaries: "
     f"{sum(false_by_fact.values())}, " + ", ".join(f"{k} {v}" for k, v in false_by_fact.most_common())]
json.dump(out, open(a.out, "w"), indent=1)
Path(a.out).with_suffix(".txt").write_text("\n".join(L) + "\n")
print("\n".join(L))

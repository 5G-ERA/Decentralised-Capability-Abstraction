"""
The Magentic points: which boundaries each arm's Magentic run is given (Renxi's letter of
30 Nov 2026, 20:23, point 3.e).  Selection only: no model, no network.

  python3 e2_magentic_points.py DIR --step STEP --s-dip SEED --s-load SEED [--out FILE]

Rules, as decided in the letter:
  * per arm, 20 points, drawn from that arm's OWN records of the first held-out trajectory of
    S-dip and of S-load (resultado_<step>_<family>_<seed>_C_<arm>.json, as e2_bedrock.py writes);
  * adverse points: up to 14, sampled uniformly from both trajectories, excluding the transient
    (the rows' "ap_adverse" flag, which already excludes the initial transient);
  * ordinary points: the remainder, sampled uniformly;
  * seed 20261130, for both draws;
  * round limit 6, as in the probe; a point that reaches the limit without a decision is a
    decision that does not arrive (applied by the runner, not here).

DECLARED HERE, to be confirmed in the S1 review (not in the letter):
  * a point is a decision boundary (not inside a lock) of the arm's record;
  * "ordinary" = a decision boundary that is neither adverse AP-decisive nor in the initial
    transient (the transient is excluded from both draws);
  * a boundary whose shown reports include a truncated agent report is excluded from both draws:
    its input is defective (letter of 20:23, 3.i: such a boundary is invalid).  A boundary where
    the arm's MANAGER gave no decision stays eligible: what Magentic is given is the reports;
  * each draw uses its own random.Random(20261130) over the eligible boundaries sorted by
    (family, t); adverse first (min(14, available)), then ordinary (20 minus that).

Before the freeze this is exercised on development records only.  The held-out draw is made once,
after the held-out E2 run, and before any Magentic call.
"""
import argparse
import json
import random
from pathlib import Path

SEED = 20261130
N_POINTS, MAX_ADVERSE = 20, 14
ARMS = ("raw", "dca_ap", "dca")


def eligible(rows):
    """(adverse, ordinary) decision boundaries of one record, as lists of t."""
    adv, ordi = [], []
    for r in rows:
        if r.get("locked") or "reports" not in r:
            continue
        if r.get("truncated") and any(x != "orchestrator" for x in r["truncated"]):
            continue
        if r.get("ap_adverse"):
            adv.append(r["t"])
        elif not r.get("transient"):
            ordi.append(r["t"])
    return adv, ordi


def draw(records):
    """records: {family: rows of that arm's record}.  Returns the points, adverse first."""
    adv = sorted((f, t) for f, rows in records.items() for t in eligible(rows)[0])
    ordi = sorted((f, t) for f, rows in records.items() for t in eligible(rows)[1])
    k = min(MAX_ADVERSE, len(adv))
    a = random.Random(SEED).sample(adv, k)
    o = random.Random(SEED).sample(ordi, min(N_POINTS - k, len(ordi)))
    return ([{"family": f, "t": t, "kind": "adverse"} for f, t in sorted(a)]
            + [{"family": f, "t": t, "kind": "ordinary"} for f, t in sorted(o)]), len(adv), len(ordi)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--step", required=True)
    ap.add_argument("--s-dip", type=int, required=True)
    ap.add_argument("--s-load", type=int, required=True)
    ap.add_argument("--out")
    a = ap.parse_args()
    d = Path(a.dir)
    out, lines = {}, []
    for arm in ARMS:
        recs, seeds = {}, {}
        for fam, seed in (("S-dip", a.s_dip), ("S-load", a.s_load)):
            f = d / f"resultado_{a.step}_{fam}_{seed}_C_{arm}.json"
            h = json.load(open(f))
            assert h["release"] == "C" and h["arm"] == arm and h["family"] == fam
            recs[fam], seeds[fam] = h["result"]["rows"], seed
        pts, n_adv, n_ord = draw(recs)
        out[arm] = {"seeds": seeds, "eligible_adverse": n_adv, "eligible_ordinary": n_ord, "points": pts}
        n_a = sum(p["kind"] == "adverse" for p in pts)
        lines.append(f"{arm:<7} eligible adverse {n_adv}, ordinary {n_ord}; drawn {len(pts)} points: {n_a} adverse, "
                     f"{len(pts) - n_a} ordinary; " + ", ".join(f"{p['family']}@{p['t']}{'*' if p['kind'] == 'adverse' else ''}"
                                                           for p in pts))
    text = "\n".join(lines)
    if a.out:
        json.dump(out, open(a.out, "w"), indent=1)
        Path(a.out).with_suffix(".txt").write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()

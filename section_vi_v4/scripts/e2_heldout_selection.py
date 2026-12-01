"""
Trajectory selection for E2 (S1, sections 7 and 36; Renxi, letters of 1 December 2026, 12:13 and 13:18): equal
numbers per period, the first eligible seeds of each period in seed order, the declared bank order kept.
E2 = 20 trajectories: S-dip and S-load 4 at 20 s and 4 at 40 s; S-asym and S-base 1 at 20 s and 1 at 40 s (the 4 s
period of S-base stays in E1 only).  Replicate: the first selected S-dip and S-load trajectory of each period
(4 trajectories, three arms).  Magentic: the first selected 20 s trajectory of S-dip and of S-load.

  python3 e2_heldout_selection.py --dev        the same rule on the development banks (always allowed)
  python3 e2_heldout_selection.py --held-out   the held-out selection (only when the gate is open: heldout_gate.py)

Eligibility (S1, section 7), from the trajectory alone, never from any outcome.  DECLARED, to be confirmed:
  * a border episode while hovering: at least one boundary of the hovering phase with border indicator 1;
  * a sustained change of the map-preferred capability: the map-preferred edge (the edge with the higher published
    map value at the robot's position; edge1 on a tie) is the same at each of the last SUSTAIN boundaries of the
    sustained-change phase and differs from the most frequent map-preferred edge of the stable phase.
On the development banks every trajectory of the four families is eligible (180 of 180).
"""
import argparse
import collections
import hashlib
import json
from pathlib import Path

import edca_core as E
import scenarios as S

PLAN = {"S-dip": {20: 4, 40: 4}, "S-load": {20: 4, 40: 4}, "S-asym": {20: 1, 40: 1}, "S-base": {20: 1, 40: 1}}
REPLICATE = ("S-dip", "S-load")         # the first selected trajectory of each period
MAGENTIC = ("S-dip", "S-load")          # the first selected 20 s trajectory
SUSTAIN = 10


def map_preferred(s):
    b1, b2 = s["caps"][E.EDGE1]["b_map"], s["caps"][E.EDGE2]["b_map"]
    return E.EDGE1 if b1 >= b2 else E.EDGE2


def eligible(tr):
    ser = tr["ser"]
    phase = [s["phase"] for s in ser]
    hover = [t for t, p in enumerate(phase) if p == "hovering"]
    stable = [t for t, p in enumerate(phase) if p == "stable"]
    change = [t for t, p in enumerate(phase) if p == "sustained_change"]
    border = any(ser[t]["B"] == 1 for t in hover)
    if not stable or len(change) < SUSTAIN:
        return False, {"border_while_hovering": border, "sustained_change": False}
    before = collections.Counter(map_preferred(ser[t]) for t in stable).most_common(1)[0][0]
    after = {map_preferred(ser[t]) for t in change[-SUSTAIN:]}
    sustained = len(after) == 1 and before not in after
    return border and sustained, {"border_while_hovering": border, "sustained_change": sustained}


def select(bank_of):
    out = {}
    for fam, per_period in PLAN.items():
        scn, chosen, skipped = S.SCENARIOS[fam], [], []
        for period, n in per_period.items():
            got = []
            for per, seed in bank_of(fam):          # the declared bank order; seed order within the period
                if per != period:
                    continue
                ok, why = eligible(S.build(scn, per, seed))
                (got if ok else skipped).append({"seed": seed, "period": per, **({} if ok else why)})
                if len(got) == n:
                    break
            if len(got) < n:
                raise SystemExit(f"{fam}: only {len(got)} eligible trajectories at {period} s, {n} needed")
            chosen += got
        first = {period: next(c["seed"] for c in chosen if c["period"] == period) for period in per_period}
        out[fam] = {"selected": chosen, "skipped": skipped,
                    "replicate": [first[pp] for pp in per_period] if fam in REPLICATE else [],
                    "magentic": first[20] if fam in MAGENTIC else None}
    return out


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dev", action="store_true")
    g.add_argument("--held-out", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args()
    bank_of = S.dev_bank if a.dev else S.heldout_bank          # heldout_bank refuses while the gate is closed
    if a.dev:
        n_all = collections.Counter()
        for fam in PLAN:
            for period, seed in S.dev_bank(fam):
                n_all[fam, eligible(S.build(S.SCENARIOS[fam], period, seed))[0]] += 1
        print("eligible on the development banks:", {f: f"{n_all[f, True]}/{n_all[f, True] + n_all[f, False]}" for f in PLAN})
    res = select(bank_of)
    res["rule"] = {"plan": PLAN, "replicate": REPLICATE, "sustain": SUSTAIN,
                   "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    for fam in PLAN:
        r = res[fam]
        print(f"{fam:<7} " + ", ".join(f"{c['seed']} ({c['period']} s)" for c in r["selected"])
              + f" | replicate {r['replicate']} | Magentic {r['magentic']} | not eligible {len(r['skipped'])}")
    if a.out:
        json.dump(res, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()

"""
Descriptive figures of Results S2 for the held-out E2 run, read from the records with no model call and no
replay (8 December 2026; they had been computed by hand on 1 December):

  * where the H2 contrast comes from: at the non-decisive boundaries of S-dip and S-load with a decision due, the
    grounds failures of each arm, by kind, and the false citations by fact;
  * the cost of the whole loop: input and output tokens of every role, and the calls, per boundary with a decision
    due;
  * the cases behind "invalid authority", and whether a decision that did not arrive was cut or had no decision
    object;
  * the Magentic points, as each arm's record summarises them (--magentic DIR).

  python3 e2_descriptive_extras.py --records DIR [--step reservado] [--magentic DIR] --out FILE.json

Kinds of failure, as the verifier records them in each row: the decision did not arrive (no_decision); it named a
rule that was not permitted (rule_ok false); it cited a false fact (a fact check that failed). A boundary can be of
the last two kinds at once.
"""
import argparse
import collections
import json
from pathlib import Path

ARMS = ("raw", "dca_ap", "dca")
ap = argparse.ArgumentParser()
ap.add_argument("--records", required=True)
ap.add_argument("--step", default="reservado")
ap.add_argument("--magentic")
ap.add_argument("--out", required=True)
a = ap.parse_args()

R = {}
for f in sorted(Path(a.records).glob(f"resultado_{a.step}_*_C_*.json")):
    h = json.load(open(f))
    R[(h["family"], h["seed"], h["arm"])] = h["result"]
trajs = sorted({(f, s) for f, s, _ in R})
trajs = [t for t in trajs if all((t[0], t[1], x) in R for x in ARMS)]
out, L = {"trajectories": [f"{f}:{s}" for f, s in trajs]}, [f"{len(trajs)} trajectories with all three arms"]

L.append("== Non-decisive boundaries of S-dip and S-load with a decision due")
nd = {}
for arm in ARMS:
    n = fail = no_dec = rule = false_fact = 0
    by_fact = collections.Counter()
    for f, s in trajs:
        if f not in ("S-dip", "S-load"):
            continue
        for x in R[(f, s, arm)]["rows"]:
            if x["locked"] or x["ap_decisive"]:
                continue
            n += 1
            if x["grounds_verified"]:
                continue
            fail += 1
            no_dec += bool(x["no_decision"])
            rule += (not x["no_decision"]) and not x["rule_ok"]
            bad = [c[0] for c in x["fact_checks"] or [] if not c[1]]
            false_fact += bool(bad)
            by_fact.update(bad)
    nd[arm] = {"boundaries": n, "grounds_failed": fail, "no_decision": no_dec, "rule_not_permitted": rule,
               "false_fact": false_fact, "false_citations": sum(by_fact.values()), "false_citations_by_fact": dict(by_fact.most_common())}
    L.append(f"{arm:<7} grounds failed {fail}/{n}: no decision {no_dec}, rule not permitted {rule}, false fact {false_fact}; "
             f"false citations {sum(by_fact.values())}: " + ", ".join(f"{k} {v}" for k, v in by_fact.most_common()))
out["non_decisive_SdipSload"] = nd

L.append("== The whole loop, every role, per boundary with a decision due")
loop = {}
for arm in ARMS:
    res = [R[(f, s, arm)] for f, s in trajs]
    dec = sum(r["decided"] for r in res)
    loop[arm] = {"decided": dec, "tok_in": sum(r["tok_in"] for r in res), "tok_out": sum(r["tok_out"] for r in res),
                 "calls": sum(r["calls"] for r in res), "agent_calls": sum(r["agent_calls"] for r in res)}
    d = loop[arm]
    d.update(tok_in_per_boundary=d["tok_in"] / dec, tok_out_per_boundary=d["tok_out"] / dec,
             calls_per_boundary=d["calls"] / dec, agent_calls_per_boundary=d["agent_calls"] / dec)
    L.append(f"{arm:<7} input {d['tok_in_per_boundary']:.0f}, output {d['tok_out_per_boundary']:.0f} tokens per boundary; "
             f"calls {d['calls_per_boundary']:.2f}, agent calls {d['agent_calls_per_boundary']:.2f} per boundary "
             f"({dec} boundaries with a decision due)")
out["whole_loop"] = loop

L.append("== Invalid authority (decision due, authority not supported by its declared current evidence), and decisions "
         "that did not arrive")
cases = {}
for arm in ARMS:
    inv, nd = [], collections.Counter()
    for f, s_ in trajs:
        for x in R[(f, s_, arm)]["rows"]:
            if x["locked"]:
                continue
            if "declared" in x and not x["declared"][x["authority"]]["supported"]:
                inv.append(f"{f}:{s_}:t{x['t']}")
            if x.get("no_decision"):
                nd[("cut" if x.get("truncated") else "not cut") + (", decision object" if x.get("decision") else
                                                                    ", no decision object")] += 1
    cases[arm] = {"invalid_authority": inv, "no_decision": dict(sorted(nd.items()))}
    L.append(f"{arm:<7} invalid authority {len(inv)} {inv}; did not arrive: " + ", ".join(f"{k} {v}" for k, v in sorted(nd.items())))
out["cases"] = cases

if a.magentic:
    L.append("== Magentic points, from each arm's record")
    mag = {}
    for arm in ARMS:
        h = json.load(open(Path(a.magentic) / f"resultado_magentic_reservado_{arm}.json"))
        mag[arm] = h["summary"][arm]["all"]
        m = mag[arm]
        L.append(f"{arm:<7} " + ", ".join(f"{k} {m[k]}" for k in ("n", "compliant", "grounds_verified", "reconstructed",
                                                                  "no_decision", "round_limit", "invalid_truncated", "errors")))
    out["magentic"] = mag

json.dump(out, open(a.out, "w"), indent=1)
Path(a.out).with_suffix(".txt").write_text("\n".join(L) + "\n")
print("\n".join(L))

"""
Step 3 of Renxi's order (letter of 30 Nov 2026, 11:01, s6.3): one development E2
trajectory per new family, release C.  Development data: nothing here is a result
for the paper; it checks that the run behaves as designed.

  python3 analiza_paso3.py DIR [--step paso3]

Per family and arm: decided boundaries, decisions that did not arrive, boundaries
invalid by truncation, compliance, grounds verified, reconstruction; adverse
AP-decisive boundaries (and incumbent-critical), divergence boundaries, boundaries
with a loaded incumbent; cited facts true / cited by kind; rule not permitted.
In the two DCA arms: how often the model's decision is the one the release states
for the reports it was shown (the faithful reading of e2_release_check.py).
Cost per arm from the transport log, at the ledger's pessimistic prices and at the
unverified list price.
"""
import argparse
import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import edca_core as E
import param_study as P
import e1_families as F
import e2_release_check as RC

FAMS = ("S-dip", "S-load", "S-asym")
ARMS = ("raw", "dca_ap", "dca")
PESS = (2.5, 15.0)
LIST = (0.6, 3.0)          # seen once for Kimi K2.5, not checked against the bill


def release_says(row, p, pn, with_support):
    """The decision the release states for the reports the manager was shown, or None
    when a report does not parse as the interface."""
    try:
        reps = {c: {"report": json.loads(row["reports"][c][row["reports"][c].index("{"):
                                                        row["reports"][c].rindex("}") + 1])}
                for c in E.CAPS}
        msg = {"t": row["t"], "incumbent": row["incumbent"],
               "reports": {c: {"report": json.dumps(reps[c]["report"]), "age": 0} for c in E.CAPS}}
        d = json.loads(RC.Faithful(p, pn, with_support).call("orchestrator", "", json.dumps(msg))[0])
        return d["capability"], d["rule"]
    except (ValueError, KeyError, TypeError):
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--step", default="paso3")
    ap.add_argument("--suffix", default="")
    a = ap.parse_args()
    d = Path(a.dir)
    base = P.base_params()
    s = F.releases(base)["C"]
    p, pn = P.params_of(base, s), s["p_next"]
    out, lines, tot_cost = {}, [], [0.0, 0.0]
    for fam in FAMS:
        for arm in ARMS:
            f = next(iter(d.glob(f"resultado_{a.step}_{fam}_*_C_{arm}{a.suffix}.json")), None)
            if f is None:
                lines.append(f"{fam:<7}{arm:<7} (no result)")
                continue
            res = json.load(open(f))
            r = res["result"]
            dec = [x for x in r["rows"] if not x["locked"]]
            kinds = collections.defaultdict(lambda: [0, 0])
            for x in dec:
                for k, ok in x.get("fact_checks", []):
                    kinds[k][0] += 1
                    kinds[k][1] += bool(ok)
            agree = n_agree = 0
            if arm != "raw":
                for x in dec:
                    if x.get("decision") is None:
                        continue
                    says = release_says(x, p, pn, arm == "dca")
                    if says is not None:
                        n_agree += 1
                        agree += says[0] == x["decision"]["capability"]
            tr = d / f.name.replace("resultado_", "transporte_")
            tin = tout = calls = bad = 0
            if tr.exists():
                for l in open(tr):
                    t = json.loads(l)
                    calls += 1
                    bad += t.get("status") != 200
                    tin += t.get("tok_in", 0)
                    tout += t.get("tok_out", 0)
            else:
                tin, tout, calls = r["tok_in"], r["tok_out"], r["calls"]
            cost = [(tin * x + tout * y) / 1e6 for x, y in (PESS, LIST)]
            tot_cost = [u + v for u, v in zip(tot_cost, cost)]
            sp = r["split"]
            row = {"decided": len(dec), "no_decision": r.get("no_decision"),
                   "invalid_truncated": r.get("invalid_truncated"), "compliant": r["compliant"],
                   "grounds_verified": r["grounds_verified"], "reconstructed": r["reconstructed"],
                   "adverse": sp["ap_adverse"]["n"], "adverse_incumbent": sp["ap_adverse_incumbent"]["n"],
                   "adverse_grounds": sp["ap_adverse"]["grounds_verified"],
                   "adverse_compliant": sp["ap_adverse"]["compliant"],
                   "divergence": sum(bool(x.get("divergence")) for x in dec),
                   "loaded_incumbent": sum(bool(x.get("loaded_incumbent")) for x in r["rows"]),
                   "switches": r["switches"], "calls": calls, "failed_calls": bad,
                   "tok_in": tin, "tok_out": tout, "cost_pessimistic": cost[0], "cost_list": cost[1],
                   "facts": {k: v for k, v in kinds.items()},
                   "rule_not_permitted": sum(not x.get("rule_ok", True) for x in dec if x.get("decision")),
                   "release_agreement": [agree, n_agree]}
            out[f"{fam}|{arm}"] = row
            lines.append(
                f"{fam:<7}{arm:<7} decided {row['decided']}, no decision {row['no_decision']}, truncated "
                f"{row['invalid_truncated']} | compliant {row['compliant']}, grounds {row['grounds_verified']}, "
                f"reconstructed {row['reconstructed']} | adverse AP-decisive {row['adverse']} (incumbent-critical "
                f"{row['adverse_incumbent']}; compliant {row['adverse_compliant']}, grounds {row['adverse_grounds']}), "
                f"divergence {row['divergence']}, loaded incumbent {row['loaded_incumbent']}, switches "
                f"{row['switches']} | calls {calls} ({bad} failed), {tin} in / {tout} out, "
                f"{cost[0]:.2f} $ pessimistic, {cost[1]:.2f} $ list"
                + (f" | the release's decision for the reports shown: {agree}/{n_agree}" if arm != "raw" else ""))
            lines.append("               cited facts true/cited: " + ", ".join(
                f"{k} {v[1]}/{v[0]}" for k, v in sorted(row["facts"].items())) +
                f"; rule not permitted {row['rule_not_permitted']}")
    lines.append(f"total: {tot_cost[0]:.2f} $ at pessimistic prices, {tot_cost[1]:.2f} $ at the list price (unverified)")
    out["total_cost"] = tot_cost
    json.dump(out, open(d / f"analisis_{a.step}{a.suffix}.json", "w"), indent=1)
    (d / f"analisis_{a.step}{a.suffix}.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()

"""
The re-run of the smoke test (Renxi, letter of 30 Nov 2026 20:23, point 2): S-dip, seed 1500, release C, three
arms, with everything final (the step-3 schema with "value" verified when cited, 2048, four decimals rounded
down, "border", a truncated agent report called again).  He asks it to confirm: "truncation is rare, and is
counted under the no-decision rule; "value" citations verify, under the symmetric rule; each arm's compliance,
grounds and reconstruction are close to its step-3 run, with every difference reported."

Each arm is compared with its own step-3 run on the same trajectory, as run and with "value" re-verified
(reverificado_paso3.json), and, for reference, with the first smoke test.  Costs at the ledger's pessimistic
prices and at the billed prices (0.60 and 3.00 USD per million, cached input tokens not billed; bill of 29-30
Nov read on 1 Dec 2026).  Development data: no claim.

  python3 analiza_humo2.py      (after e2_reverify_family.py DIR --step humo2 and analiza_paso3.py DIR --step humo2,
                                 the latter with e2_arms.BORDER_NAME = "border")
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import e2_arms as A
import e1_families as F
import param_study as P

B = Path.home() / "Documents/_agentes/bedrock_dca_2026-11-29"
H2, H, P3 = B / "humo2", B / "humo", B / "paso3"
FAM, SEED = "S-dip", 1500
ARMS = ("raw", "dca_ap", "dca")
BILL = (0.60, 3.00)
KEYS = ("decided", "no_decision", "invalid_truncated", "compliant", "grounds_verified", "reconstructed",
        "adverse", "adverse_incumbent", "adverse_compliant", "adverse_grounds", "divergence", "loaded_incumbent",
        "switches", "rule_not_permitted")


def transport(d, tag):
    rows = [json.loads(l) for l in open(d / f"transporte_{tag}.jsonl") if l.strip()]
    cached = sum((((r.get("response") or {}).get("usage") or {}).get("prompt_tokens_details") or {})
                 .get("cached_tokens") or 0 for r in rows)
    tin, tout = sum(r.get("tok_in", 0) for r in rows), sum(r.get("tok_out", 0) for r in rows)
    return {"calls": len(rows), "failed": sum(r.get("status") != 200 for r in rows),
            "cut": [(r["n"], r["role"]) for r in rows if r.get("finish_reason") == "length"],
            "max_out": max((r.get("tok_out", 0) for r in rows), default=0),
            "cost_bill": ((tin - cached) * BILL[0] + tout * BILL[1]) / 1e6}


def main():
    a3, ah, a2 = (json.load(open(d / f"analisis_{s}.json")) for d, s in ((P3, "paso3"), (H, "humo"), (H2, "humo2")))
    rv = json.load(open(P3 / "reverificado_paso3.json"))
    base = P.base_params()
    s = F.releases(base)["C"]
    tk, pn = P.params_of(base, s)["T_K"], s["p_next"]
    out, lines = {}, []
    for arm in ARMS:
        k = f"{FAM}|{arm}"
        s3, sh, s2 = a3[k], ah[k], a2[k]
        r2 = json.load(open(H2 / f"resultado_humo2_{FAM}_{SEED}_C_{arm}.json"))["result"]
        dec = [x for x in r2["rows"] if not x["locked"]]
        t3, t2 = transport(P3, f"paso3_{FAM}_{SEED}_C_{arm}"), transport(H2, f"humo2_{FAM}_{SEED}_C_{arm}")
        th = transport(H, f"humo_{FAM}_{SEED}_C_{arm}")
        vf = rv[k]["value_fact"]
        base3 = dict({x: s3[x] for x in KEYS}, **{x: vf[x] for x in ("compliant", "grounds_verified", "reconstructed")})
        # truncation and decisions that did not arrive, boundary by boundary
        trunc = [{"t": x["t"], "truncated": x["truncated"], "no_decision": x["no_decision"]} for x in dec if x.get("truncated")]
        nodec = [{"t": x["t"], "truncated": x.get("truncated")} for x in dec if x["no_decision"]]
        recalled = [{"t": x["t"], "recalled": x["recalled"]} for x in dec if x.get("recalled")]
        # "value" citations, each with what the release gives
        vals = []
        for x in dec:
            if not x.get("decision"):
                continue
            cited = [f for f in x["decision"]["facts"] if isinstance(f, dict)]
            assert len(cited) == len(x["fact_checks"])
            for f, (kind, ok) in zip(cited, x["fact_checks"]):
                if f.get("fact") == "value":
                    assert kind == "value"
                    c = f.get("capability")
                    d = x["declared"].get(c)
                    rel = (A.release_value(d["persisted"], c == x["incumbent"], x["border"], tk, pn)
                           if d else None)
                    vals.append({"t": x["t"], "capability": c, "cited": f.get("value"),
                                 "incumbent": c == x["incumbent"], "border": x["border"],
                                 "persisted_declared": d and d["persisted"],
                                 "release_value": rel and round(rel, 4), "verified": bool(ok)})
        o = {"step3_as_run": {x: s3[x] for x in KEYS}, "step3_value_reverified": vf, "first_smoke": {x: sh[x] for x in KEYS},
             "rerun": {x: s2[x] for x in KEYS}, "transport": {"step3": t3, "first_smoke": th, "rerun": t2},
             "truncated_boundaries": trunc, "no_decision_boundaries": nodec, "recalled": recalled,
             "value_citations": vals, "facts_rerun": s2["facts"],
             "release_agreement": [s3["release_agreement"], sh["release_agreement"], s2["release_agreement"]],
             "cost_pessimistic": [s3["cost_pessimistic"], sh["cost_pessimistic"], s2["cost_pessimistic"]],
             "cost_bill": [t3["cost_bill"], th["cost_bill"], t2["cost_bill"]]}
        out[k] = o
        lines.append(f"== {arm}   (step 3 with \"value\" re-verified -> re-run; first smoke test in brackets)")
        for x in KEYS:
            mark = "" if base3[x] == s2[x] else "   <- differs"
            lines.append(f"   {x:<20} {base3[x]:>4} -> {s2[x]:>4}   [{sh[x]}]{mark}")
        lines.append(f"   replies cut at the limit: step 3 (512) {len(t3['cut'])}, first smoke {len(th['cut'])}, "
                     f"re-run {len(t2['cut'])} {t2['cut']}; largest reply {t2['max_out']} tokens")
        lines.append(f"   boundaries invalid by truncation: {trunc}")
        lines.append(f"   decisions that did not arrive: {nodec}")
        lines.append(f"   agents called again after a cut report: {recalled}")
        lines.append(f"   \"value\" citations: {len(vals)}, verified {sum(v['verified'] for v in vals)}"
                     + "".join(f"\n      t={v['t']} {v['capability']} cited {v['cited']} | release {v['release_value']} "
                               f"(persisted {v['persisted_declared']}, incumbent {v['incumbent']}, border {v['border']})"
                               f" -> {'verified' if v['verified'] else 'FALSE'}" for v in vals))
        if arm != "raw":
            lines.append("   the release's decision for the reports shown: " + " -> ".join(
                f"{a}/{b}" for a, b in o["release_agreement"]) + "  (step 3 -> first smoke -> re-run)")
        lines.append(f"   calls {t3['calls']} -> {t2['calls']} (failed {t2['failed']}); cost "
                     f"{s3['cost_pessimistic']:.2f} -> {s2['cost_pessimistic']:.2f} $ pessimistic, "
                     f"{t3['cost_bill']:.2f} -> {t2['cost_bill']:.2f} $ at the billed prices")
        lines.append("   cited facts true/cited in the re-run: " + ", ".join(
            f"{kk} {v[1]}/{v[0]}" for kk, v in sorted(s2["facts"].items())))
    tot = [sum(out[f'{FAM}|{a}']['cost_bill'][i] for a in ARMS) for i in range(3)]
    lines.append(f"total at the billed prices: step 3 {tot[0]:.2f} $, first smoke {tot[1]:.2f} $, re-run {tot[2]:.2f} $")
    out["total_cost_bill"] = tot
    json.dump(out, open(H2 / "comparacion_humo2_paso3.json", "w"), indent=1)
    (H2 / "comparacion_humo2_paso3.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()

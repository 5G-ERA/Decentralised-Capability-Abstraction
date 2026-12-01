"""
Smoke test before the freeze (Renxi, letter of 30 Nov 2026 15:43, point 4): S-dip, seed 1500,
release C, three arms, schema with "value", output limit 2048, four-decimal display.
He asks it to confirm three things: no truncation remains; "value" citations verify; nothing
else changes.  Each arm is compared with its own step-3 run on the same trajectory, as run and
with the "value" fact re-verified (reverificado_paso3.json).  Development data: no claim.

  python3 analiza_humo.py            (after analiza_paso3.py DIR --step humo)
"""
import collections
import json
from pathlib import Path

B = Path.home() / "Documents/_agentes/bedrock_dca_2026-11-29"
H, P3 = B / "humo", B / "paso3"
FAM = "S-dip"
ARMS = ("raw", "dca_ap", "dca")


def transport(d, tag):
    rows = [json.loads(l) for l in open(d / f"transporte_{tag}.jsonl") if l.strip()]
    return {"calls": len(rows), "failed": sum(r.get("status") != 200 for r in rows),
            "cut_by_length": sum(r.get("finish_reason") == "length" for r in rows),
            "cut_agent": sum(r.get("finish_reason") == "length" and r["role"].startswith("agent") for r in rows),
            "cut_manager": sum(r.get("finish_reason") == "length" and r["role"] == "orchestrator" for r in rows),
            "max_out": max((r.get("tok_out", 0) for r in rows), default=0)}


def main():
    a3, ah = json.load(open(P3 / "analisis_paso3.json")), json.load(open(H / "analisis_humo.json"))
    rv = json.load(open(P3 / "reverificado_paso3.json"))
    lines, out = [], {}
    keys = ("decided", "no_decision", "invalid_truncated", "compliant", "grounds_verified", "reconstructed",
            "adverse", "adverse_incumbent", "adverse_grounds", "divergence", "loaded_incumbent", "switches")
    for arm in ARMS:
        k = f"{FAM}|{arm}"
        if k not in ah:
            lines.append(f"{arm:<7} (no result)")
            continue
        s, h = a3[k], ah[k]
        t3 = transport(P3, f"paso3_{FAM}_1500_C_{arm}")
        th = transport(H, f"humo_{FAM}_1500_C_{arm}")
        val = h["facts"].get("value", [0, 0])
        o = {"step3": {x: s[x] for x in keys}, "smoke": {x: h[x] for x in keys},
             "step3_value_reverified": rv[k]["value_fact"], "transport_step3": t3, "transport_smoke": th,
             "value_citations": {"cited": val[0], "verified": val[1]},
             "facts_smoke": h["facts"], "rule_not_permitted": [s["rule_not_permitted"], h["rule_not_permitted"]],
             "release_agreement": [s["release_agreement"], h["release_agreement"]],
             "cost_pessimistic": [s["cost_pessimistic"], h["cost_pessimistic"]],
             "cost_list": [s["cost_list"], h["cost_list"]]}
        out[k] = o
        lines.append(f"== {arm}")
        lines.append(f"   truncation: replies cut {t3['cut_by_length']} in step 3 -> {th['cut_by_length']} now "
                     f"(agents {th['cut_agent']}, manager {th['cut_manager']}); invalid boundaries "
                     f"{s['invalid_truncated']} -> {h['invalid_truncated']}; largest reply {t3['max_out']} -> "
                     f"{th['max_out']} tokens")
        lines.append(f"   \"value\": cited {val[0]}, verified {val[1]} (step 3, not in the schema: "
                     f"{s['facts'].get('value', [0, 0])[0]} cited, all counted false)")
        for x in keys:
            if s[x] != h[x]:
                lines.append(f"   {x}: {s[x]} -> {h[x]}")
        same = [x for x in keys if s[x] == h[x]]
        lines.append(f"   unchanged: {', '.join(same)}")
        lines.append(f"   step 3 with \"value\" re-verified: compliant {rv[k]['value_fact']['compliant']}, grounds "
                     f"{rv[k]['value_fact']['grounds_verified']}, reconstructed {rv[k]['value_fact']['reconstructed']}")
        if arm != "raw":
            lines.append(f"   the release's decision for the reports shown: {s['release_agreement'][0]}/"
                         f"{s['release_agreement'][1]} -> {h['release_agreement'][0]}/{h['release_agreement'][1]}")
        lines.append(f"   rule not permitted {s['rule_not_permitted']} -> {h['rule_not_permitted']}; calls "
                     f"{t3['calls']} -> {th['calls']} (failed {th['failed']}); cost {s['cost_pessimistic']:.2f} -> "
                     f"{h['cost_pessimistic']:.2f} $ pessimistic, {s['cost_list']:.2f} -> {h['cost_list']:.2f} $ list")
        lines.append("   cited facts true/cited now: " + ", ".join(
            f"{kk} {v[1]}/{v[0]}" for kk, v in sorted(h["facts"].items())))
    json.dump(out, open(H / "comparacion_humo_paso3.json", "w"), indent=1)
    (H / "comparacion_humo_paso3.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()

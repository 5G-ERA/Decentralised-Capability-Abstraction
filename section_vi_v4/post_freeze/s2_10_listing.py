"""
Results S2.10, "Effect of listing a derived quantity", recomputed from the records (written 23 December 2026, after the
freeze; development data, supports no claim).

  python3 s2_10_listing.py --records DIR --out OUT.json        (also writes OUT.txt)

DIR holds three runs of one development trajectory, S-dip seed 1500 at release C, each in its own folder with the
three arms' result files and transport logs, as the runs wrote them:

  paso3/   step 3: the decision object without "value" (30 Nov 2026);
  humo/    first smoke test: the object listed each capability's decision-time experience, "value" (30 Nov 2026);
  humo2/   second smoke test: the final object, with "value" verified when cited but not listed (1 Dec 2026).

Each folder must first be replayed with the frozen re-verifier, which writes reverificado_<step>.json beside the records:

  (cd <dca-v2.3-freeze>/section_vi_v4/scripts && python3 e2_reverify_family.py DIR/<step> --step <step>)

That replay feeds every recorded response back through e2_arms.run_arm, checks that every request is byte-identical to
the recorded one and that the decisions and verdicts are as recorded, and recomputes the verdicts with cited "value"
facts verified by derivation under the release. This script only reads its output and the result files:

  - grounds verified per arm: step 3 with "value" verified (the rule the final object uses), against the first smoke
    test as it ran (it ran with "value" verified), and the second smoke test as it ran;
  - compliance per arm in the three runs;
  - in the DCA arm of the first smoke test, the citations of "value": cited, false, and false about a capability other
    than the one the manager chose.
"""
import argparse
import json
from pathlib import Path

ARMS = ("raw", "dca_ap", "dca")
NAMES = {"raw": "Raw", "dca_ap": "DCA-AP", "dca": "DCA"}
STEPS = ("paso3", "humo", "humo2")


def reverified(d, step):
    r = json.load(open(d / step / f"reverificado_{step}.json"))
    return {arm: r[f"S-dip|{arm}"] for arm in ARMS}


def value_citations(result_file):
    """Citations of "value" in a result file: cited, false, false about a capability the manager did not choose."""
    rows = json.load(open(result_file))["result"]["rows"]
    cited = false = other = 0
    for x in rows:
        d = x.get("decision") or {}
        facts, checks = d.get("facts") or [], x.get("fact_checks") or []
        assert len(facts) == len(checks), f"t={x['t']}: facts and checks not aligned"
        for f, (kind, ok) in zip(facts, checks):
            assert f.get("fact") == kind, f"t={x['t']}: {f.get('fact')} != {kind}"
            if kind == "value":
                cited += 1
                if not ok:
                    false += 1
                    other += f.get("capability") != d.get("capability")
    return {"cited": cited, "false": false, "false_about_unchosen": other}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    d, out = Path(a.records), Path(a.out)
    rv = {s: reverified(d, s) for s in STEPS}
    grounds, compliance = {}, {}
    for arm in ARMS:
        p3, h1, h2 = rv["paso3"][arm], rv["humo"][arm], rv["humo2"][arm]
        grounds[arm] = {"step3_value_verified": [p3["value_fact"]["grounds_verified"], p3["decided"]],
                        "listed": [h1["as_run"]["grounds_verified"], h1["decided"]],
                        "final": [h2["as_run"]["grounds_verified"], h2["decided"]]}
        compliance[arm] = {s: [rv[s][arm]["as_run"]["compliant"], rv[s][arm]["decided"]] for s in STEPS}
    cit = value_citations(d / "humo" / "resultado_humo_S-dip_1500_C_dca.json")
    res = {"trajectory": "S-dip 1500, release C (development)",
           "grounds_verified": grounds, "compliance": compliance,
           "dca_value_citations_when_listed": cit,
           "reverified": rv}
    json.dump(res, open(out, "w"), indent=1)
    f = lambda v: f"{v[0]}/{v[1]}"
    lines = ["S2.10  S-dip 1500, release C, development: effect of listing a derived quantity",
             "grounds verified: step 3 (value verified) -> listed -> final object"]
    for arm in ARMS:
        g = grounds[arm]
        lines.append(f"  {NAMES[arm]:<7} {f(g['step3_value_verified'])} -> {f(g['listed'])} -> {f(g['final'])}")
    lines.append("compliance: step 3 -> listed -> final object")
    for arm in ARMS:
        c = compliance[arm]
        lines.append(f"  {NAMES[arm]:<7} {f(c['paso3'])} -> {f(c['humo'])} -> {f(c['humo2'])}")
    lines.append(f"DCA, listed: \"value\" cited {cit['cited']}, false {cit['false']}, "
                 f"of which about a capability the manager did not choose {cit['false_about_unchosen']}")
    out.with_suffix(".txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()

"""
Renxi, letter of 30 Nov 2026 (15:43), point 3: "the verifier must accept a cited value within
0.0001 of the recorded value".  What the verifier does today, and what a tolerance of 0.0001
would change, measured on the step-3 runs offline (no network, no cost).

  python3 e2_tolerance_check.py DIR

The verifier's FACT_TOL is 0.011: 'grounds verified' compares a cited number with the declared
fact at that boundary, and a standing report (event-driven reporting, threshold 0.01) can lag it
by up to 0.01.  For each run, with the "value" fact on (Renxi's point 1):
  0.011    the tolerance as run
  0.0001   the same comparisons at 0.0001 (+1e-9 for floating point)
and, at 0.0001, how many cited numbers fail only because the report they came from was a
standing one (age > 0), and how many "value" citations fail.
  record   0.011 for grounds (against the declared fact), 0.0001 for reconstruction (against the
           numbers in the reports the manager was shown): the proposal put to Renxi.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import e2_arms as A
import param_study as P
import scenarios as S
import e1_families as F
from e2_reverify_family import Replay


def main():
    d = Path(sys.argv[1])
    base = P.base_params()
    rels = F.releases(base)
    lines, out = [], {}
    for f in sorted(d.glob("resultado_paso3_*.json")):
        head = json.load(open(f))
        rows = [json.loads(l) for l in open(d / f.name.replace("resultado_", "transporte_").replace(".json", ".jsonl"))
                if l.strip()]
        s = rels[head["release"]]
        p, pn = P.params_of(base, s), s["p_next"]
        scn = S.SCENARIOS[head["family"]]
        tr = S.build(scn, head["period"], head["seed"])
        A.DISPLAY = {"floor4": ("floor", 4), "round3": ("round", 3)}[head["display"]]
        A.VALUE_FACT = True
        res = {}
        for tol in (0.011, 0.0001 + 1e-9, "record"):
            A.FACT_TOL, A.RECORD_TOL = (0.011, 0.0001 + 1e-9) if tol == "record" else (tol, None)
            r = A.run_arm(head["arm"], None, p, Replay(rows, head["model"], head["max_out"]),
                          series=tr, release={"p_next": pn, "load": scn.load})
            dec = [x for x in r["rows"] if not x["locked"] and x.get("decision")]
            bad = {}
            for x in dec:
                for (k, ok), cited in zip(x["fact_checks"], [c for c in x["decision"]["facts"] if isinstance(c, dict)]):
                    if not ok:
                        age = (x.get("ages") or {}).get(cited.get("capability"))
                        key = (k, "standing" if age else "fresh")
                        bad[key] = bad.get(key, 0) + 1
            adv = r["split"]["ap_adverse"]
            res[tol] = {"decided": r["decided"], "grounds": r["grounds_verified"],
                        "reconstructed": r["reconstructed"], "adverse": adv["n"],
                        "adverse_grounds": adv["grounds_verified"],
                        "failed_citations": {f"{k}|{a}": n for (k, a), n in sorted(bad.items())}}
        A.FACT_TOL, A.RECORD_TOL, A.VALUE_FACT, A.DISPLAY = 0.011, None, False, ("round", 3)
        key = f"{head['family']}|{head['arm']}"
        out[key] = {str(k): v for k, v in res.items()}
        a, b = res[0.011], res[0.0001 + 1e-9]
        lines.append(f"{key:<15} grounds {a['grounds']} -> {b['grounds']}, reconstructed {a['reconstructed']} -> "
                     f"{b['reconstructed']} of {a['decided']} | adverse AP-decisive grounds {a['adverse_grounds']} -> "
                     f"{b['adverse_grounds']} of {a['adverse']}")
        lines.append(f"{'':<15} citations failing at 0.0001: {b['failed_citations']}")
        c = res["record"]
        lines.append(f"{'':<15} record 0.0001 / grounds 0.011: grounds {c['grounds']}, reconstructed "
                     f"{c['reconstructed']} of {c['decided']} | adverse AP-decisive grounds {c['adverse_grounds']} of {c['adverse']}")
    json.dump(out, open(d / "tolerancia_paso3.json", "w"), indent=1)
    (d / "tolerancia_paso3.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()

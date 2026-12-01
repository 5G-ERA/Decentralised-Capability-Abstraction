"""
Re-verify recorded family runs (e2_bedrock.py family) offline: no network, no cost.

  python3 e2_reverify_family.py DIR [--step paso3]

Each recorded response is fed back, in order, through e2_arms.run_arm with the same
trajectory, release and display.  Every request must be byte-identical to the one
recorded (sha256), and the truncation flag comes from the recorded finish reason, so
the closed loop is the one that ran.  The verdicts are recomputed twice: with the
verifier as it ran, and with cited "value" facts verified by derivation under the
release (e2_arms.VALUE_FACT).
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import e2_arms as A
import param_study as P
import scenarios as S
import e1_families as F


class Replay:
    def __init__(self, rows, model, max_out):
        self.rows, self.i, self.model, self.max_out = rows, 0, model, max_out
        self.last_truncated = False

    def call(self, role, system, user):
        r = self.rows[self.i]
        self.i += 1
        body = {"model": self.model,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "max_completion_tokens": self.max_out, "temperature": 0}
        if hashlib.sha256(json.dumps(body).encode()).hexdigest() != r["request_sha256"]:
            raise SystemExit(f"replay diverges from the record at call {self.i} ({role})")
        self.last_truncated = r.get("finish_reason") == "length"
        text = (((r.get("response") or {}).get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        return text, r.get("tok_in", 0), r.get("tok_out", 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--step", default="paso3")
    a = ap.parse_args()
    d = Path(a.dir)
    base = P.base_params()
    rels = F.releases(base)
    out, lines = {}, []
    for f in sorted(d.glob(f"resultado_{a.step}_*.json")):
        head = json.load(open(f))
        tr_path = d / f.name.replace("resultado_", "transporte_").replace(".json", ".jsonl")
        rows = [json.loads(l) for l in open(tr_path) if l.strip()]
        s = rels[head["release"]]
        p, pn = P.params_of(base, s), s["p_next"]
        scn = S.SCENARIOS[head["family"]]
        tr = S.build(scn, head["period"], head["seed"])
        A.DISPLAY = {"floor4": ("floor", 4), "round3": ("round", 3)}[head["display"]]
        sch = head.get("schema", "step3")
        A.SCHEMA_VALUE = sch == "value"                            # the prompt as it ran
        A.BORDER_NAME = head.get("border_fact", "risk")            # letter of 30 Nov 20:23, 3.f
        A.RECALL_TRUNCATED = head.get("truncated_report") == "recalled"   # ... and 3.i
        res = {}
        for vf in (False, True):
            A.VALUE_FACT = vf
            be = Replay(rows, head["model"], head["max_out"])
            r = A.run_arm(head["arm"], None, p, be, series=tr, release={"p_next": pn, "load": scn.load})
            assert be.i == len(rows), f"{f.name}: replayed {be.i} of {len(rows)} calls"
            same = [x.get("decision") for x in r["rows"]] == [x.get("decision") for x in head["result"]["rows"]]
            assert same, f"{f.name}: decisions differ from the record"
            res[vf] = r
        A.VALUE_FACT = False
        r0, r1 = res[False], res[True]
        rec = head["result"]
        if sch in ("value", "final"):   # it ran with "value" verified: the as-run verdicts are r1
            r0 = r1
        assert (r0["grounds_verified"], r0["reconstructed"], r0["compliant"]) == \
               (rec["grounds_verified"], rec["reconstructed"], rec["compliant"]), f"{f.name}: verdicts differ"
        adv = lambda r, k: r["split"]["ap_adverse"][k]
        key = f"{head['family']}|{head['arm']}"
        out[key] = {"calls": len(rows), "decided": r0["decided"],
                    "as_run": {k: r0[k] for k in ("compliant", "grounds_verified", "reconstructed")},
                    "value_fact": {k: r1[k] for k in ("compliant", "grounds_verified", "reconstructed")},
                    "adverse": r0["split"]["ap_adverse"]["n"],
                    "adverse_grounds": [adv(r0, "grounds_verified"), adv(r1, "grounds_verified")]}
        o = out[key]
        lines.append(f"{key:<16} {len(rows)} calls replayed, every request identical, decisions as recorded | "
                     f"grounds {o['as_run']['grounds_verified']} -> {o['value_fact']['grounds_verified']}, "
                     f"reconstructed {o['as_run']['reconstructed']} -> {o['value_fact']['reconstructed']} of "
                     f"{o['decided']} | adverse AP-decisive grounds {o['adverse_grounds'][0]} -> "
                     f"{o['adverse_grounds'][1]} of {o['adverse']}")
    A.DISPLAY, A.SCHEMA_VALUE, A.BORDER_NAME, A.RECALL_TRUNCATED = ("round", 3), False, "risk", False
    json.dump(out, open(d / f"reverificado_{a.step}.json", "w"), indent=1)
    (d / f"reverificado_{a.step}.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()

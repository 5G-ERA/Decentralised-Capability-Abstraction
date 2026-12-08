"""
Table IV, release C (or A, B: argument), held-out banks: per resolver, compliance, switches, reversals and delivered experience
(descriptive; asked by Renxi on 1 Dec 2026, 15:00, after the held-out E1 run).  Runs the FROZEN engine of the tagged
commit (imported from a checkout of dca-v2.3-freeze, through its open gate).  No model, no network.
Written after the freeze; added to the repository on 8 December 2026, with only its paths made arguments.

  python3 tabla_iv_reservado.py [A|B|C] --code ../dca-freeze/section_vi_v4/scripts --out DIR
"""
import hashlib, json, statistics as st, sys
from pathlib import Path
import argparse
_a = argparse.ArgumentParser()
_a.add_argument("release", nargs="?", default="C")
_a.add_argument("--code", required=True, help="section_vi_v4/scripts of a checkout of dca-v2.3-freeze (its gate open)")
_a.add_argument("--out", required=True, help="directory for the output files")
ARGS = _a.parse_args()
ARGS.out = str(Path(ARGS.out).resolve())
CLONE = Path(ARGS.code).resolve().parent
sys.path.insert(0, str(CLONE / "scripts"))
import os; os.chdir(CLONE / "scripts")
import edca_core as E, param_study as P, scenarios as S, e1_families as F, heldout_gate as G
assert G.is_open(), G.why_closed()
REL = ARGS.release
base = P.base_params(); s = F.releases(base)[REL]; p, pn = P.params_of(base, s), s["p_next"]
out, lines = {}, [f"Table IV, release {REL}, held-out banks: per resolver, compliance; switches and reversals per trajectory (mean); delivered experience (mean)"]
tot = {}
with P.p_next(pn):
    for fam in F.FAMILIES:
        trs = [S.build(S.SCENARIOS[fam], per, seed) for per, seed in S.heldout_bank(fam)]
        for label, mcls, prm in F.six(base, p):
            c = {"compliant": 0, "n": 0}; sw, rv, ex = [], [], []
            for tr in trs:
                o = S.run(mcls, tr, prm, pn, facts=True)
                c["compliant"] += o["facts"]["compliant"]; c["n"] += o["facts"]["n"]
                sw.append(o["switches"]); rv.append(o["reversals"]); ex.append(o["mean"])
            out[f"{fam}|{label}"] = {"trajectories": len(trs), "compliant": c["compliant"], "boundaries": c["n"],
                                     "switches_mean": st.mean(sw), "reversals_mean": st.mean(rv), "experience_mean": st.mean(ex)}
            t = tot.setdefault(label, {"compliant": 0, "n": 0, "sw": [], "rv": [], "ex": []})
            t["compliant"] += c["compliant"]; t["n"] += c["n"]; t["sw"] += sw; t["rv"] += rv; t["ex"] += ex
for label, t in tot.items():
    out[f"all|{label}"] = {"trajectories": len(t["sw"]), "compliant": t["compliant"], "boundaries": t["n"],
                           "switches_mean": st.mean(t["sw"]), "reversals_mean": st.mean(t["rv"]), "experience_mean": st.mean(t["ex"])}
for fam in ("all",) + F.FAMILIES:
    lines.append(f"== {fam}")
    for label, *_ in F.six(base, p):
        d = out[f"{fam}|{label}"]
        lines.append(f"   {label:<28} compliant {d['compliant']}/{d['boundaries']}; switches {d['switches_mean']:.2f}; "
                     f"reversals {d['reversals_mean']:.2f}; delivered experience {d['experience_mean']:.4f}")
out["_meta"] = {"script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), "gate": "open", "release": s}
dst = Path(ARGS.out) / f"table_iv_{REL}_resolvers"
json.dump(out, open(dst.with_suffix(".json"), "w"), indent=1)
dst.with_suffix(".txt").write_text("\n".join(lines) + "\n")
print("\n".join(lines))

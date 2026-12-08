"""
S1 section 24 on the held-out banks: each resolver's median shortfall against the clairvoyant bound, at releases A, B
and C, per family, and its reasoning shortfall = that median minus the grounding shortfall (the development best in
family, evaluated on the held-out banks without reselection: results/heldout/e1_families_best_eval_heldout.json).
Descriptive, asked by Renxi on 1 Dec 2026 after the held-out E1 run; frozen engine of the tagged commit, imported from
a checkout of dca-v2.3-freeze through its open gate.  No model, no network.
Written after the freeze; added to the repository on 8 December 2026, with only its paths made arguments.

  python3 shortfall_split_reservado.py --code ../dca-freeze/section_vi_v4/scripts --out DIR [--best FILE]

--best defaults to results/heldout/e1_families_best_eval_heldout.json of this repository.
"""
import hashlib, json, os, statistics as st, sys
from pathlib import Path
import argparse
_a = argparse.ArgumentParser()
_a.add_argument("--best", default=str(Path(__file__).resolve().parents[1] / "results/heldout/e1_families_best_eval_heldout.json"))
_a.add_argument("--code", required=True, help="section_vi_v4/scripts of a checkout of dca-v2.3-freeze (its gate open)")
_a.add_argument("--out", required=True, help="directory for the output files")
ARGS = _a.parse_args()
ARGS.out = str(Path(ARGS.out).resolve())
ARGS.best = str(Path(ARGS.best).resolve())
CLONE = Path(ARGS.code).resolve().parent
sys.path.insert(0, str(CLONE / "scripts")); os.chdir(CLONE / "scripts")
import param_study as P, scenarios as S, e1_families as F, heldout_gate as G
assert G.is_open(), G.why_closed()
base = P.base_params(); rel = F.releases(base)
best = json.load(open(ARGS.best))
out, lines = {}, ["Shortfall split on the held-out banks: median shortfall (reasoning shortfall = median - grounding)"]
for fam in F.FAMILIES:
    bank = [(tr, S.clairvoyant(tr)["mean"]) for tr in (S.build(S.SCENARIOS[fam], per, seed) for per, seed in S.heldout_bank(fam))]
    g = best[fam]["best"]["median_shortfall"]
    lines.append(f"== {fam}: grounding shortfall {g:.4f} ({best[fam]['best']['resolver']} at {best[fam]['best']['setting_id']}); {len(bank)} trajectories")
    for tag in "ABC":
        s = rel[tag]; p, pn = P.params_of(base, s), s["p_next"]
        cells = []
        with P.p_next(pn):
            for label, mcls, prm in F.six(base, p):
                m = st.median(cl - S.run(mcls, tr, prm, pn)["mean"] for tr, cl in bank)
                out[f"{fam}|{tag}|{label}"] = {"median_shortfall": m, "reasoning_shortfall": m - g, "grounding_shortfall": g}
                cells.append(f"{label} {m:.4f} ({m - g:+.4f})")
        lines.append(f"   {tag}: " + "; ".join(cells))
out["_meta"] = {"script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
dst = Path(ARGS.out) / "shortfall_split"
json.dump(out, open(dst.with_suffix(".json"), "w"), indent=1); dst.with_suffix(".txt").write_text("\n".join(lines) + "\n")
print("\n".join(lines))

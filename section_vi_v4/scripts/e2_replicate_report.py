"""
The declared replicate, reported descriptively (Renxi, letter of 1 December 2026, 12:13, 3(b); S1, section 36):
per arm, the agreement of the authority sequence between the two runs of the same trajectory, and the difference
in compliance and grounds.  It enters no hypothesis test; H2 uses the first run only.

  python3 e2_replicate_report.py FIRST_DIR FIRST_STEP SECOND_DIR SECOND_STEP --seeds FAMILY:SEED ... [--out FILE]

Agreement [declared, to be confirmed]: the share of the trajectory's boundaries at which the same capability holds
authority after the decision in both runs.  Compliance and grounds: each run's counts over its own decided
boundaries (a boundary inside a lock is not decided).
"""
import argparse
import json
from pathlib import Path

ARMS = ("raw", "dca_ap", "dca")


def load(d, step, fam, seed, arm):
    names = (f"resultado_{step}_{fam}_{seed}_C_{arm}.json", f"resultado_{step}_{fam}_{seed}_C_{arm}_dry.json")
    f = next((Path(d) / n for n in names if (Path(d) / n).exists()), None)     # exact: "dca" must not match "dca_ap"
    if f is None:
        raise SystemExit(f"no record {step} {fam} {seed} {arm} in {d}")
    return json.load(open(f))["result"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("first_dir")
    ap.add_argument("first_step")
    ap.add_argument("second_dir")
    ap.add_argument("second_step")
    ap.add_argument("--seeds", nargs="+", required=True, help="FAMILY:SEED, e.g. S-dip:9400")
    ap.add_argument("--out")
    a = ap.parse_args()
    out, lines = {}, []
    for arm in ARMS:
        per, n_b = [], 0
        for fs in a.seeds:
            fam, seed = fs.split(":")
            r1, r2 = (load(a.first_dir, a.first_step, fam, seed, arm), load(a.second_dir, a.second_step, fam, seed, arm))
            assert len(r1["rows"]) == len(r2["rows"]), f"{fam} {seed} {arm}: different horizons"
            same = sum(x["authority"] == y["authority"] for x, y in zip(r1["rows"], r2["rows"]))
            n = len(r1["rows"])
            row = {"family": fam, "seed": int(seed), "boundaries": n, "same_authority": same, "agreement": same / n,
                   "first": {k: r1[k] for k in ("decided", "compliant", "grounds_verified")},
                   "second": {k: r2[k] for k in ("decided", "compliant", "grounds_verified")}}
            row["difference"] = {k: row["second"][k] - row["first"][k] for k in ("compliant", "grounds_verified")}
            per.append(row)
            n_b += n
        pooled = sum(p["same_authority"] for p in per) / n_b
        out[arm] = {"trajectories": per, "agreement_pooled": pooled}
        lines.append(f"{arm:<7} agreement {pooled:.3f} over {n_b} boundaries | " + "; ".join(
            f"{p['family']} {p['seed']}: {p['agreement']:.3f}, compliance {p['first']['compliant']}/{p['first']['decided']}"
            f" -> {p['second']['compliant']}/{p['second']['decided']}, grounds {p['first']['grounds_verified']}"
            f" -> {p['second']['grounds_verified']}" for p in per))
    if a.out:
        json.dump(out, open(a.out, "w"), indent=1)
        Path(a.out).with_suffix(".txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()

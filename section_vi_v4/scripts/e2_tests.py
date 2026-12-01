"""
The declared tests of E2 and fact discovery (Renxi, letter of 1 December 2026, 13:18, points 3.1 and 3.2; S1,
sections 36 and 38).  Reads the records; no model, no network.

  python3 e2_tests.py E2_DIR --step STEP [--magentic DIR --magentic-step STEP] [--out FILE]

H1, per endpoint (compliance, grounds verified, full reconstruction): for each trajectory, the DCA arm's rate minus
the raw arm's (rate = count over the arm's decided boundaries), over the E2 trajectories; one-sided exact paired
sign-flip test of the mean difference (all 2^n sign patterns); Holm adjustment over the three endpoints, alpha 0.05.

H2: for each S-dip and S-load trajectory, Delta2 = DCA minus DCA - AP in the rate of grounds verified at adverse
AP-decisive boundaries (initial transient excluded); one-sided exact sign-flip test of its mean, alpha 0.05.
Contrast, reported beside it: the same Delta2 at non-decisive boundaries (expected zero), two-sided.  The share
Delta2/Delta1 is estimated by h2_estimate.py, as declared.

Magentic points: grounds verified and full reconstruction, DCA against raw, one-sided Fisher exact test, Holm over
the two endpoints, alpha 0.05 (letter of 1 Dec 2026, 14:00, 4).  Everything else at those points is descriptive.

Fact discovery, per arm, pooled over the trajectories (letter of 1 Dec 2026, 14:00, 1 and 3): the decision cites the
deciding fact AND the citation verifies; at AP-decisive boundaries (initial transient excluded) the deciding fact is
the support status or current experience of a capability whose support differs from its history, and at
border-region boundaries the border indicator.  Denominator: every boundary of the set at which a decision was due;
a decision that does not arrive counts as not citing.  The cited-only share is reported beside it (Results S2).

Accepted (letter of 14:00): the sign-flip test as the paired test; a trajectory with no adverse AP-decisive boundary
in DCA or in DCA - AP has no Delta2 and is left out of the H2 test (counted apart).  The H2 test, like the estimator,
is over the 16 S-dip and S-load trajectories.
"""
import argparse
import json
import math
from pathlib import Path

ARMS = ("raw", "dca_ap", "dca")
H1_ENDPOINTS = ("compliant", "grounds_verified", "reconstructed")
ALPHA = 0.05


def sign_flip(d, alternative="greater"):
    """Exact paired sign-flip test of the mean of d: the share of the 2^n sign patterns whose sum is at least the
    observed one (greater) or at least as far from zero (two-sided).  Gray-code enumeration."""
    n = len(d)
    if n == 0:
        return None
    obs = sum(d)
    tot = -sum(abs(x) for x in d)            # all signs negative
    signs = [False] * n
    count = 0
    eps = 1e-12
    for k in range(1 << n):
        if k:
            i = (k & -k).bit_length() - 1      # the bit that changes in the Gray code
            signs[i] = not signs[i]
            tot += 2 * abs(d[i]) if signs[i] else -2 * abs(d[i])
        if alternative == "greater":
            count += tot >= obs - eps
        else:
            count += abs(tot) >= abs(obs) - eps
    return count / (1 << n)


def holm(ps):
    m = len(ps)
    order = sorted(range(m), key=lambda i: ps[i])
    adj, run = [0.0] * m, 0.0
    for r, i in enumerate(order):
        run = max(run, min(1.0, (m - r) * ps[i]))
        adj[i] = run
    return adj


def fisher_greater(a, n1, b, n2):
    """One-sided Fisher exact test: P(X >= a) for the first group's successes, margins fixed."""
    k = a + b
    def pmf(x):
        return math.comb(n1, x) * math.comb(n2, k - x) / math.comb(n1 + n2, k)
    return sum(pmf(x) for x in range(a, min(n1, k) + 1))


def record(d, step, fam, seed, arm):
    for name in (f"resultado_{step}_{fam}_{seed}_C_{arm}.json", f"resultado_{step}_{fam}_{seed}_C_{arm}_dry.json"):
        if (Path(d) / name).exists():
            return json.load(open(Path(d) / name))["result"]
    return None


def trajectories(d, step):
    out = set()
    for f in Path(d).glob(f"resultado_{step}_*_C_raw*.json"):
        parts = f.stem.replace("_dry", "").split("_")
        out.add((parts[-4], int(parts[-3])))
    return sorted(out)


def rate(rows, key, sel):
    sub = [r for r in rows if not r["locked"] and sel(r)]
    return (sum(bool(r.get(key)) for r in sub) / len(sub)) if sub else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("e2_dir")
    ap.add_argument("--step", required=True)
    ap.add_argument("--magentic")
    ap.add_argument("--magentic-step", default="magentic_reservado")
    ap.add_argument("--out")
    a = ap.parse_args()
    trs = trajectories(a.e2_dir, a.step)
    R = {(f, s, arm): record(a.e2_dir, a.step, f, s, arm) for f, s in trs for arm in ARMS}
    trs = [(f, s) for f, s in trs if all(R[(f, s, arm)] for arm in ARMS)]
    out, lines = {"trajectories": [f"{f}:{s}" for f, s in trs]}, [f"{len(trs)} trajectories with all three arms"]
    # H1
    ps, h1 = [], {}
    for e in H1_ENDPOINTS:
        d = [R[(f, s, "dca")][e] / R[(f, s, "dca")]["decided"] - R[(f, s, "raw")][e] / R[(f, s, "raw")]["decided"]
             for f, s in trs]
        p = sign_flip(d)
        ps.append(p)
        h1[e] = {"mean_difference": sum(d) / len(d) if d else None, "p": p, "n": len(d)}
    for e, padj in zip(H1_ENDPOINTS, holm(ps)):
        h1[e].update(p_holm=padj, reject=padj <= ALPHA)
        lines.append(f"H1 {e:<17} mean DCA - raw {h1[e]['mean_difference']:+.4f} over {h1[e]['n']}; one-sided "
                     f"p {h1[e]['p']:.6f}, Holm {padj:.6f} -> {'supported' if padj <= ALPHA else 'not supported'}")
    out["H1"] = h1
    # H2
    adv = lambda r: r.get("ap_adverse")
    non = lambda r: not r["ap_decisive"]
    d2, d2n, left = [], [], []
    for f, s in trs:
        if f not in ("S-dip", "S-load"):
            continue
        g = {arm: rate(R[(f, s, arm)]["rows"], "grounds_verified", adv) for arm in ("dca", "dca_ap")}
        gn = {arm: rate(R[(f, s, arm)]["rows"], "grounds_verified", non) for arm in ("dca", "dca_ap")}
        if None in g.values():
            left.append(f"{f}:{s}")
            continue
        d2.append(g["dca"] - g["dca_ap"])
        if None not in gn.values():
            d2n.append(gn["dca"] - gn["dca_ap"])
    p2, p2n = sign_flip(d2), sign_flip(d2n, "two-sided")
    out["H2"] = {"delta2_adverse": d2, "p_one_sided": p2, "reject": p2 is not None and p2 <= ALPHA,
                 "left_out": left, "contrast_non_decisive": {"delta2": d2n, "p_two_sided": p2n}}
    if d2:
        line = (f"H2 Delta2 at adverse AP-decisive: mean {sum(d2) / len(d2):+.4f} over {len(d2)} trajectories "
                f"(left out {len(left)}); one-sided p {p2:.6f} -> {'supported' if p2 <= ALPHA else 'not supported'}")
        if d2n:
            line += f" | contrast, non-decisive: mean {sum(d2n) / len(d2n):+.4f}, two-sided p {p2n:.6f}"
        lines.append(line)
    # fact discovery
    fd = {}
    for arm in ARMS:
        rs = [R[(f, s, arm)] for f, s in trs]
        fd[arm] = {"ap_decisive": [sum(r["discovered"] for r in rs), sum(r["ap_decisive"] for r in rs)],
                   "ap_decisive_cited_only": [sum(r.get("discovered_cited", 0) for r in rs), sum(r["ap_decisive"] for r in rs)],
                   "border": [sum(r.get("discovered_border", 0) for r in rs), sum(r.get("border_region", 0) for r in rs)],
                   "border_cited_only": [sum(r.get("discovered_border_cited", 0) for r in rs),
                                         sum(r.get("border_region", 0) for r in rs)]}
        f_ = fd[arm]
        lines.append(f"fact discovery {arm:<7} AP-decisive {f_['ap_decisive'][0]}/{f_['ap_decisive'][1]} (cited only "
                     f"{f_['ap_decisive_cited_only'][0]}); border region {f_['border'][0]}/{f_['border'][1]} (cited only "
                     f"{f_['border_cited_only'][0]})")
    out["fact_discovery"] = fd
    # Magentic
    if a.magentic:
        runs = {}
        for arm in ("raw", "dca"):
            for name in (f"resultado_{a.magentic_step}_{arm}.json", f"resultado_{a.magentic_step}_{arm}_dry.json"):
                if (Path(a.magentic) / name).exists():
                    runs[arm] = [r for r in json.load(open(Path(a.magentic) / name))["runs"] if not r["cut"]]
        mg = {}
        for e in ("grounds_verified", "reconstructed"):
            k = {arm: sum(bool(r["verdict"][e]) for r in runs[arm]) for arm in runs}
            n = {arm: len(runs[arm]) for arm in runs}
            mg[e] = {"dca": [k["dca"], n["dca"]], "raw": [k["raw"], n["raw"]],
                     "p_one_sided": fisher_greater(k["dca"], n["dca"], k["raw"], n["raw"])}
        keys = list(mg)
        for e, padj in zip(keys, holm([mg[e]["p_one_sided"] for e in keys])):
            mg[e].update(p_holm=padj, reject=padj <= ALPHA)
            lines.append(f"Magentic H1 {e:<15} DCA {mg[e]['dca'][0]}/{mg[e]['dca'][1]} against raw {mg[e]['raw'][0]}/"
                         f"{mg[e]['raw'][1]}: Fisher one-sided p {mg[e]['p_one_sided']:.6f}, Holm {padj:.6f} -> "
                         f"{'supported' if padj <= ALPHA else 'not supported'}")
        out["magentic"] = mg
    if a.out:
        json.dump(out, open(a.out, "w"), indent=1)
        Path(a.out).with_suffix(".txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()

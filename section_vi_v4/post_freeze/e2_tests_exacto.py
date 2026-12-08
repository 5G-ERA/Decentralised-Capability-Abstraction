"""
Exact recomputation of the sign-flip tests of e2_tests.py (frozen at dca-v2.3-freeze), in rational arithmetic.

Why: the frozen sign_flip() walks the 2^n sign patterns in Gray-code order and keeps a running float sum, adding and
subtracting 2|d_i| over 2^n steps.  Over 2^20 steps the rounding error exceeds its tolerance of 1e-12, so a pattern
whose sum equals the observed one -- the observed pattern itself included -- can be missed.  On the held-out records
it reported p = 0 for grounds verified, below the smallest possible value 1/2^20.

Same data, same definitions, same tests: per-trajectory rates as Fractions (count over decided boundaries), each
difference scaled to an integer over a common denominator, and the 2^n pattern sums enumerated in integers.  No
model, no network.  Written after the freeze; added to the repository on 8 December 2026 unchanged.

  python3 e2_tests_exacto.py E2_DIR STEP [--out FILE]
"""
import json
import sys
from fractions import Fraction
from math import lcm
from pathlib import Path

E2, STEP = Path(sys.argv[1]), sys.argv[2]
OUT = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else None
ARMS = ("raw", "dca_ap", "dca")
H1_ENDPOINTS = ("compliant", "grounds_verified", "reconstructed")
ALPHA = Fraction(5, 100)


def load():
    R = {}
    for f in E2.glob(f"resultado_{STEP}_*_C_*.json"):
        h = json.load(open(f))
        R[(h["family"], h["seed"], h["arm"])] = h["result"]
    trs = sorted({(f, s) for f, s, _ in R})
    return R, [t for t in trs if all((t[0], t[1], a) in R for a in ARMS)]


def sign_flip_exact(d, alternative="greater"):
    """Exact: share of the 2^n sign patterns with sum >= observed (greater) or |sum| >= |observed| (two-sided)."""
    n = len(d)
    den = lcm(*[x.denominator for x in d]) if d else 1
    a = [int(x * den) for x in d]
    obs = sum(a)
    # meet in the middle: sums of the first half and of the second half, then count pairs exactly
    h = n // 2
    def sums(v):
        s = [0]
        for x in v:
            s = [y + x for y in s] + [y - x for y in s]
        return s
    left, right = sums(a[:h]), sorted(sums(a[h:]))
    import bisect
    if alternative != "greater" and obs == 0:
        return Fraction(1)                                                   # every |sum| >= 0
    count = 0
    for L in left:
        if alternative == "greater":
            count += len(right) - bisect.bisect_left(right, obs - L)
        else:
            t = abs(obs)                                                     # t > 0: the two sets are disjoint
            count += len(right) - bisect.bisect_left(right, t - L)          # L + R >= t
            count += bisect.bisect_right(right, -t - L)                      # L + R <= -t
    return Fraction(count, 1 << n)


def holm(ps):
    m = len(ps)
    order = sorted(range(m), key=lambda i: ps[i])
    adj, run = [Fraction(0)] * m, Fraction(0)
    for r, i in enumerate(order):
        run = max(run, min(Fraction(1), (m - r) * ps[i]))
        adj[i] = run
    return adj


def rate(rows, key, sel):
    sub = [r for r in rows if not r["locked"] and sel(r)]
    return Fraction(sum(bool(r.get(key)) for r in sub), len(sub)) if sub else None


R, trs = load()
out, L = {"trajectories": [f"{f}:{s}" for f, s in trs]}, [f"{len(trs)} trajectories with all three arms (exact)"]
ps, h1 = [], {}
for e in H1_ENDPOINTS:
    d = [Fraction(R[(f, s, "dca")][e], R[(f, s, "dca")]["decided"]) -
         Fraction(R[(f, s, "raw")][e], R[(f, s, "raw")]["decided"]) for f, s in trs]
    p = sign_flip_exact(d)
    ps.append(p)
    h1[e] = {"mean_difference": float(sum(d) / len(d)), "p": float(p), "p_fraction": f"{p.numerator}/{p.denominator}",
             "n": len(d), "positive": sum(x > 0 for x in d), "zero": sum(x == 0 for x in d), "negative": sum(x < 0 for x in d)}
for e, padj in zip(H1_ENDPOINTS, holm(ps)):
    h1[e].update(p_holm=float(padj), reject=padj <= ALPHA)
    x = h1[e]
    L.append(f"H1 {e:<17} mean DCA - raw {x['mean_difference']:+.4f} over {x['n']} ({x['positive']} +, {x['zero']} 0, "
             f"{x['negative']} -); one-sided p {x['p']:.3g} (= {x['p_fraction']}), Holm {x['p_holm']:.3g} -> "
             f"{'supported' if x['reject'] else 'not supported'}")
out["H1"] = h1
adv = lambda r: r.get("ap_adverse")
non = lambda r: not r["ap_decisive"]
d2, d2n, left = [], [], []
for f, s in trs:
    if f not in ("S-dip", "S-load"):
        continue
    g = {a: rate(R[(f, s, a)]["rows"], "grounds_verified", adv) for a in ("dca", "dca_ap")}
    gn = {a: rate(R[(f, s, a)]["rows"], "grounds_verified", non) for a in ("dca", "dca_ap")}
    if None in g.values():
        left.append(f"{f}:{s}")
        continue
    d2.append(g["dca"] - g["dca_ap"])
    if None not in gn.values():
        d2n.append(gn["dca"] - gn["dca_ap"])
p2, p2n = sign_flip_exact(d2), sign_flip_exact(d2n, "two-sided")
out["H2"] = {"mean": float(sum(d2) / len(d2)), "p_one_sided": float(p2), "p_fraction": f"{p2.numerator}/{p2.denominator}",
             "reject": p2 <= ALPHA, "left_out": left,
             "signs": [sum(x > 0 for x in d2), sum(x == 0 for x in d2), sum(x < 0 for x in d2)],
             "contrast_non_decisive": {"mean": float(sum(d2n) / len(d2n)), "p_two_sided": float(p2n),
                                       "p_fraction": f"{p2n.numerator}/{p2n.denominator}",
                                       "signs": [sum(x > 0 for x in d2n), sum(x == 0 for x in d2n), sum(x < 0 for x in d2n)]}}
H = out["H2"]
L.append(f"H2 Delta2 at adverse AP-decisive: mean {H['mean']:+.4f} over {len(d2)} ({H['signs'][0]} +, {H['signs'][1]} 0, "
         f"{H['signs'][2]} -; left out {len(left)}); one-sided p {H['p_one_sided']:.6f} (= {H['p_fraction']}) -> "
         f"{'supported' if H['reject'] else 'not supported'} | contrast, non-decisive: mean "
         f"{H['contrast_non_decisive']['mean']:+.4f} ({'/'.join(map(str, H['contrast_non_decisive']['signs']))} +/0/-), "
         f"two-sided p {H['contrast_non_decisive']['p_two_sided']:.6f} (= {H['contrast_non_decisive']['p_fraction']})")
if OUT:
    json.dump(out, open(OUT, "w"), indent=1)
    Path(OUT).with_suffix(".txt").write_text("\n".join(L) + "\n")
print("\n".join(L))

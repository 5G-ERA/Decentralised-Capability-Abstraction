"""
H2 as restated by Renxi (letter of 30 Nov 2026, 15:43, point 5): at adverse AP-decisive
boundaries, the share of the full interface's gain over the raw arm that is due to explicit
Authority Partitioning,

        share = [DCA - (DCA - AP)] / [DCA - raw],

with a 95% interval clustered by trajectory.

  python3 h2_estimate.py DIR [--step paso3] [--families S-dip S-load] [--metric grounds_verified]

DECLARED HERE, to be confirmed by Renxi before the freeze:
  * metric: grounds verified (the figure his letter quotes, 26/29 against 31/31); compliance and
    reconstruction are printed beside it;
  * each arm's rate is pooled over the adverse AP-decisive boundaries of all its trajectories in
    the families named (the H2 primary families, S-dip and S-load);
  * interval: percentile bootstrap over trajectories (a trajectory is resampled with its three
    arms), 2000 resamples, seed 20261130; a resample whose denominator is not positive has no
    share and is counted apart.
The share is not bounded to [0, 1].  Development data only, until the held-out run.
"""
import argparse
import json
import random
from pathlib import Path

ARMS = ("raw", "dca_ap", "dca")


def rate(cells, metric):
    n = sum(c["n"] for c in cells)
    return (sum(c[metric] for c in cells) / n) if n else float("nan"), n


def share(trajs, metric):
    r = {a: rate([t[a] for t in trajs], metric)[0] for a in ARMS}
    den = r["dca"] - r["raw"]
    return (r["dca"] - r["dca_ap"]) / den if den > 0 else None, r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--step", default="paso3")
    ap.add_argument("--families", nargs="*", default=["S-dip", "S-load"])
    ap.add_argument("--metric", default="grounds_verified")
    a = ap.parse_args()
    d = Path(a.dir)
    trajs = {}
    for f in sorted(d.glob(f"resultado_{a.step}_*.json")):
        h = json.load(open(f))
        if h["family"] not in a.families or "_dry" in f.name:
            continue
        adv = h["result"]["split"]["ap_adverse"]
        trajs.setdefault((h["family"], h["seed"]), {})[h["arm"]] = adv
    trajs = [t for t in trajs.values() if all(x in t for x in ARMS)]
    lines = [f"trajectories with all three arms: {len(trajs)} ({', '.join(a.families)})"]
    for m in ("compliant", "grounds_verified", "reconstructed"):
        s, r = share(trajs, m)
        ns = {x: rate([t[x] for t in trajs], m)[1] for x in ARMS}
        lines.append(f"{m:<17} raw {r['raw']:.3f} (n {ns['raw']}), DCA-AP {r['dca_ap']:.3f} (n {ns['dca_ap']}), "
                     f"DCA {r['dca']:.3f} (n {ns['dca']}) -> share "
                     + ("undefined (DCA - raw <= 0)" if s is None else f"{s:.3f}")
                     + ("   <- H2 metric" if m == a.metric else ""))
    if len(trajs) >= 2:
        rng = random.Random(20261130)
        boots, undefined = [], 0
        for _ in range(2000):
            s, _r = share([rng.choice(trajs) for _ in trajs], a.metric)
            if s is None:
                undefined += 1
            else:
                boots.append(s)
        boots.sort()
        if boots:
            lo, hi = boots[int(0.025 * len(boots))], boots[int(0.975 * len(boots)) - 1]
            lines.append(f"95% interval clustered by trajectory ({a.metric}): [{lo:.3f}, {hi:.3f}]; "
                         f"{undefined} of 2000 resamples without a share")
        if len(trajs) < 5:
            lines.append(f"(with {len(trajs)} trajectories the interval says little)")
    print("\n".join(lines))
    (d / f"h2_{a.step}.txt").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()

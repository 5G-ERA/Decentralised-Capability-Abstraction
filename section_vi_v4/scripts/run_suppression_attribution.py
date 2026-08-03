"""
Protocol v7 s7.3 — controlled counterfactual attribution of transfer suppression.

Question: when Full E-DCA declines a transfer that a raw QoE preference would
have taken, WHICH mechanism did the work?  Mechanisms considered (s7.3):
persistence (SRE experience reference), K_base, K_ctx, transfer margin eps_sw,
warm-up retention, hard support gate, tie handling, and combinations.

Method — per-boundary controlled replay, no re-simulation.  Full E-DCA is run
with trace=True on the development bank; every persisted meta-decision record
(s17) already contains everything the arbiter consumed (qbar, X_real, the
snapshot, the supported set, the warm flag).  The decision is then recomputed
from that record with individual mechanisms disabled.  Nothing outside the
record is used: no future information, no re-run under a different history, so
the attribution cannot leak.  Downstream trajectory effects are deliberately
NOT propagated — this is a per-boundary attribution, and the aggregate
behavioural effect of each mechanism is what the Table III ablations measure.

Definitions
  raw preference   argmax of windowed QoE qbar over the supported set (i.e. what
                   QoE-Max would do at this boundary), computed WITHOUT the tie
                   RNG (deterministic order) so the attribution is replayable.
  suppressed       boundary where the raw preference is a non-incumbent, the
                   incumbent is supported, the boundary is not locked, and Full
                   E-DCA nonetheless retained the incumbent.
  P_c (release)    share of suppressed boundaries at which disabling ONLY
                   mechanism c releases the transfer  -> c was necessary there.
  S_c (sole)       share of suppressed boundaries still suppressed when ONLY c
                   is active -> c alone is sufficient there.
  combined-only    suppressed boundaries no single mechanism releases.

Outputs:
  results/suppression_attribution.csv
  results/suppression_attribution_boundaries.json  (per-boundary attribution)
"""
import argparse
import csv
import json
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from edca_core import (World, Trajectory, run_trial, FullEDCA, CAPS, FAMILIES,
                       load_params, k_base, clip01, config_hash,
                       P_NEXT, Q_HARD)

DEV_SEED_BASE = {"normal": 1000, "high_freq": 1100, "low_freq": 1200}
PRIMARY_NOISE = 0.05
MECHANISMS = ("persistence", "K_base", "K_ctx", "margin", "warmup", "support")
ALL_ON = {m: True for m in MECHANISMS}


def decide(rec, p, mask):
    """Recompute the arbitration at this boundary under a mechanism mask.

    Reads only the persisted record.  Ties are resolved deterministically by
    CAPS order instead of consuming the tie stream, so the counterfactual is
    replay-exact; `tied` is reported separately as a diagnostic.
    """
    d = rec["decision"]
    a = d["incumbent"]
    qbar, X, B = rec["qbar"], rec["X_real"], rec["B"]
    ref = X if mask["persistence"] else qbar
    tk, tol = p["T_K"], p["tie_tol"]

    if mask["support"]:
        supported = list(d["supported"])
    else:
        supported = list(CAPS)

    V = {}
    for o in CAPS:
        if o == a:
            V[o] = clip01(ref[a])
        else:
            kb_full = k_base(ref[o], tk)
            kb = kb_full if mask["K_base"] else 0.0
            kc = P_NEXT * B * kb_full if mask["K_ctx"] else 0.0
            V[o] = clip01(ref[o] - kb - kc)

    Vs = {o: V[o] for o in supported}
    vmax = max(Vs.values())
    winners = [o for o in supported if Vs[o] >= vmax - tol]
    tied = len([o for o in winners if o != a]) > 1

    if a not in supported:
        return winners[0], "forced_reselection", tied
    if a in winners:
        return a, "retain_incumbent_winner", tied
    if rec["warm"] and mask["warmup"]:
        return a, "warmup_retention", tied
    if mask["margin"] and vmax <= Vs[a] + p["eps_sw"]:
        return a, "margin_retention", tied
    alts = [o for o in winners if o != a]
    return alts[0], "transfer", tied


def raw_preference(rec, p):
    """What a raw windowed-QoE preference would choose among supported.

    Restricted to the supported set because the hard support gate is part of
    the SHARED arbiter (QoE-Max obeys it too), so this is the like-for-like
    contrast.  A consequence is that the support gate can never appear as the
    suppressing mechanism in the mask analysis; the boundaries where the gate
    removed the globally-best capability from the table are counted separately
    as `support_gate_blocked_preference`.
    """
    d = rec["decision"]
    a, qbar = d["incumbent"], rec["qbar"]
    sup = list(d["supported"])
    best = max(sup, key=lambda o: (qbar[o], -CAPS.index(o)))
    global_best = max(CAPS, key=lambda o: (qbar[o], -CAPS.index(o)))
    return best, a, global_best not in sup


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=30, help="trials per family")
    ap.add_argument("--config", default=str(Path(__file__).resolve().parent.parent /
                                            "config/frozen_candidate_v1.json"))
    args = ap.parse_args()

    base = load_params(args.config)
    p = dict(base, noise_level=PRIMARY_NOISE)
    root = Path(__file__).resolve().parent.parent
    world = World()

    per_family = {}
    boundaries = []
    for fam in FAMILIES:
        stat = {"boundaries": 0, "unlocked": 0, "raw_pref_transfer": 0,
                "suppressed": 0, "realised": 0, "tied": 0, "gate_blocked": 0,
                "release": {m: 0 for m in MECHANISMS},
                "sole": {m: 0 for m in MECHANISMS},
                "combined_only": 0}
        for i in range(args.n):
            traj = Trajectory(fam, DEV_SEED_BASE[fam] + i, world,
                              amp_override=p.get("hover_amp"))
            res = run_trial(FullEDCA, traj, p, trace=True)
            for rec in res["records"]:
                stat["boundaries"] += 1
                d = rec["decision"]
                if "V" not in d:                    # locked boundary
                    continue
                stat["unlocked"] += 1
                best, a, gate_blocked = raw_preference(rec, p)
                stat["gate_blocked"] += gate_blocked
                if best == a:
                    continue
                stat["raw_pref_transfer"] += 1
                if d["transferred"]:
                    stat["realised"] += 1
                    continue
                if a not in d["supported"]:         # forced reselection, not suppression
                    continue
                stat["suppressed"] += 1

                rel = []
                for m in MECHANISMS:
                    mask = dict(ALL_ON, **{m: False})
                    tgt, ground, tied = decide(rec, p, mask)
                    if tgt != a:
                        stat["release"][m] += 1
                        rel.append(m)
                sole = []
                for m in MECHANISMS:
                    mask = {k: (k == m) for k in MECHANISMS}
                    tgt, ground, tied = decide(rec, p, mask)
                    if tgt == a:
                        stat["sole"][m] += 1
                        sole.append(m)
                _, _, tied_now = decide(rec, p, ALL_ON)
                stat["tied"] += tied_now
                if not rel:
                    stat["combined_only"] += 1
                boundaries.append({
                    "family": fam, "seed": traj.seed, "t": rec["t"],
                    "phase": rec["phase"], "incumbent": a, "raw_target": best,
                    "released_by": rel, "sufficient_alone": sole,
                    "tied": tied_now,
                })
        per_family[fam] = stat

    pooled = {"boundaries": 0, "unlocked": 0, "raw_pref_transfer": 0,
              "suppressed": 0, "realised": 0, "tied": 0, "gate_blocked": 0,
              "release": {m: 0 for m in MECHANISMS},
              "sole": {m: 0 for m in MECHANISMS}, "combined_only": 0}
    for s in per_family.values():
        for k in ("boundaries", "unlocked", "raw_pref_transfer", "suppressed",
                  "realised", "tied", "gate_blocked", "combined_only"):
            pooled[k] += s[k]
        for m in MECHANISMS:
            pooled["release"][m] += s["release"][m]
            pooled["sole"][m] += s["sole"][m]

    rows = []
    for fam, s in list(per_family.items()) + [("pooled", pooled)]:
        n = max(s["suppressed"], 1)
        for m in MECHANISMS:
            rows.append({
                "family": fam, "noise_level": PRIMARY_NOISE, "mechanism": m,
                "suppressed_boundaries": s["suppressed"],
                "released_when_removed": s["release"][m],
                "P_c_release_share": round(s["release"][m] / n, 5),
                "suppressed_when_sole_active": s["sole"][m],
                "S_c_sole_share": round(s["sole"][m] / n, 5),
            })
        rows.append({
            "family": fam, "noise_level": PRIMARY_NOISE,
            "mechanism": "combined_only_no_single_release",
            "suppressed_boundaries": s["suppressed"],
            "released_when_removed": s["combined_only"],
            "P_c_release_share": round(s["combined_only"] / n, 5),
            "suppressed_when_sole_active": "", "S_c_sole_share": "",
        })
        rows.append({
            "family": fam, "noise_level": PRIMARY_NOISE,
            "mechanism": "support_gate_blocked_preference",
            "suppressed_boundaries": s["unlocked"],
            "released_when_removed": s["gate_blocked"],
            "P_c_release_share": round(s["gate_blocked"] / max(s["unlocked"], 1), 5),
            "suppressed_when_sole_active": "", "S_c_sole_share": "",
        })
        rows.append({
            "family": fam, "noise_level": PRIMARY_NOISE,
            "mechanism": "_totals(boundaries|unlocked|raw_pref|suppressed|realised|tied)",
            "suppressed_boundaries": (f"{s['boundaries']}|{s['unlocked']}|"
                                      f"{s['raw_pref_transfer']}|{s['suppressed']}|"
                                      f"{s['realised']}|{s['tied']}"),
            "released_when_removed": "", "P_c_release_share": "",
            "suppressed_when_sole_active": "", "S_c_sole_share": "",
        })

    with open(root / "results/suppression_attribution.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    with open(root / "results/suppression_attribution_boundaries.json", "w") as f:
        json.dump(boundaries, f, indent=0)

    print(f"s7.3 suppression attribution — Full E-DCA, dev bank, noise "
          f"±{PRIMARY_NOISE:.0%}, n={args.n}/family, config_hash={config_hash(p)}")
    for fam, s in list(per_family.items()) + [("pooled", pooled)]:
        n = max(s["suppressed"], 1)
        print(f"\n--- {fam}: {s['boundaries']} boundaries, {s['unlocked']} unlocked, "
              f"{s['raw_pref_transfer']} raw-preference transfers, "
              f"{s['realised']} realised, {s['suppressed']} suppressed "
              f"({s['suppressed']/max(s['raw_pref_transfer'],1):.1%} of raw preferences)")
        print(f"    {'mechanism':<14}{'released when removed':>24}{'sufficient alone':>20}")
        for m in MECHANISMS:
            print(f"    {m:<14}{s['release'][m]:>10} ({s['release'][m]/n:>6.1%})"
                  f"{s['sole'][m]:>12} ({s['sole'][m]/n:>6.1%})")
        print(f"    {'combined only':<14}{s['combined_only']:>10} "
              f"({s['combined_only']/n:>6.1%})   (no single mechanism releases)")
        print(f"    support gate removed the globally-best capability from the "
              f"table at {s['gate_blocked']} / {s['unlocked']} unlocked boundaries "
              f"({s['gate_blocked']/max(s['unlocked'],1):.1%})")
    print("\nwrote results/suppression_attribution.csv, "
          "suppression_attribution_boundaries.json")


if __name__ == "__main__":
    main()

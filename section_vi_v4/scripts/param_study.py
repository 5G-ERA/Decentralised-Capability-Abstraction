"""
Parameter verification before the freeze (Renxi's letter of 29 Nov 2026,
17:01, sections 2-5).  Development bank only, E1 only, no language model.

  python3 param_study.py step1     gap between the edges vs the effective
                                   transfer threshold, at the frozen setting
  python3 param_study.py step2     clairvoyant bound (dynamic programming)
  python3 param_study.py step3     Latin-hypercube sample of resolver settings
  python3 param_study.py step4     baselines given the same tuning budget
  python3 param_study.py select    the declared selection rule, applied

Resolver parameters varied (the boundary interval is 1 s and is hard-wired in
the engine, so seconds = boundaries):
  window T_R 2-10 s, half-life of the experience update 2-40 s
  (alpha = 1 - 0.5 ** (1 / half_life)), transfer margin 0-0.20, T_K 2-8 s,
  p_next 0-0.6.
System parameters are never touched: hover amplitude 0.6 m, lock 2 s at 0.25,
noise 5 %, the three families.

The engine is not modified.  p_next is a module constant in edca_core and in
replay_mdr; it is set on both modules for the duration of a setting and
restored afterwards.

Definitions (DECLARED HERE unless marked RQ = Renxi's wording):
  adverse AP-decisive  (RQ) history favours a capability that current evidence
                       does not support: X_prev >= q_hard and evidence < q_hard
  benign AP-decisive   the opposite direction
  initial transient    the run of AP-decisive boundaries starting at t = 0
  divergence boundary  (RQ) both edges supported and their ranking by persisted
                       experience differs from their ranking by current
                       experience
  S_AP                 (RQ) share of adverse AP-decisive boundaries at which the
                       resolver without the support gate, on the same basis,
                       chooses differently from the full resolver
  S_cal                the same at divergence boundaries, for the resolver
                       without persistence (preference from the window alone)
  S_risk               the same at border-region boundaries, for the resolver
                       without the border term
  clairvoyant bound    best delivered experience over all switching sequences
                       with the observed series known in advance; a transfer
                       costs two boundaries at q_switch; authority may only be
                       held by, or handed to, a supported capability; no
                       warm-up, margin or lock-out rule
  regret               clairvoyant mean experience minus the resolver's
  activation threshold for adverse exposure: NOT FIXED in the letters; the
                       selection is reported for 3 % and 5 % of boundaries
"""
import collections
import json
import math
import random
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import edca_core as E
import replay_mdr as R
from e1_ablations import arbitrate
from run_dev import DEV_SEED_BASE

OUT = Path("../results")
CAPS, EDGES = E.CAPS, (E.EDGE1, E.EDGE2)
FROZEN_PNEXT = E.P_NEXT
LHS_N, LHS_SEED = 200, 20261129
RANGES = {"T_R": (2, 10), "half_life": (2.0, 40.0), "eps_sw": (0.0, 0.20),
          "T_K": (2.0, 8.0), "p_next": (0.0, 0.6)}


def base_params():
    with open("../config/frozen_candidate_v1.json") as f:
        return dict(E.DEFAULT_PARAMS, **json.load(f)["params"])


def alpha_of(half_life):
    return 1.0 - 0.5 ** (1.0 / half_life)


def half_life_of(alpha):
    return math.log(0.5) / math.log(1.0 - alpha)


def bank(base, n=30):
    world = E.World()
    out = []
    for fam in E.FAMILIES:
        for i in range(n):
            seed = DEV_SEED_BASE[fam] + i
            assert seed not in range(9000, 9450), "held-out gate"
            traj = E.Trajectory(fam, seed, world, amp_override=base.get("hover_amp"))
            rng = random.Random(E.derive_seed(seed, "noise"))
            qs = [{c: E.make_snapshot(world, traj, t, rng, base["noise_level"])["caps"][c]["q_obs"]
                   for c in CAPS} for t in range(traj.horizon)]
            out.append({"fam": fam, "traj": traj, "qs": qs})
    return world, out


class p_next:
    """Context manager: set p_next on the engine and the replayer."""

    def __init__(self, v):
        self.v = v

    def __enter__(self):
        E.P_NEXT = self.v
        R.P_NEXT = self.v

    def __exit__(self, *a):
        E.P_NEXT = FROZEN_PNEXT
        R.P_NEXT = FROZEN_PNEXT


# ---------------------------------------------------------------------------
# Step 2: clairvoyant bound.
# ---------------------------------------------------------------------------
def clairvoyant(qs, start):
    T = len(qs)
    NEG = float("-inf")
    V = [dict.fromkeys(CAPS, 0.0) for _ in range(T + 2)]
    choice = [dict.fromkeys(CAPS, None) for _ in range(T)]
    for t in range(T - 1, -1, -1):
        sup = [c for c in CAPS if qs[t][c] >= E.Q_HARD]
        for c in CAPS:
            best, arg = NEG, None
            if c in sup:                                    # retain
                best, arg = qs[t][c] + V[t + 1][c], c
            for o in sup:                                   # transfer: lock at t and t+1
                if o == c:
                    continue
                v = E.Q_SW + (E.Q_SW + V[t + 2][o] if t + 1 < T else 0.0)
                if v > best + 1e-12:
                    best, arg = v, o
            V[t][c], choice[t][c] = best, arg
    c, t, total, transfers = start, 0, V[0][start], []
    while t < T:
        o = choice[t][c]
        if o != c:
            transfers.append({"t": t, "from": c, "to": o,
                              "forced": qs[t][c] < E.Q_HARD})
            c, t = o, t + 2
        else:
            t += 1
    return total / T, transfers


def step2(base, world, B):
    rows = []
    for b in B:
        mean, tr = clairvoyant(b["qs"], b["traj"].preferred(0))
        b["clair"] = mean
        rows.append({"family": b["fam"], "seed": b["traj"].seed, "mean_experience": mean,
                     "transfers": len(tr), "forced": sum(x["forced"] for x in tr),
                     "by_preference": sum(not x["forced"] for x in tr),
                     "phases": collections.Counter(b["traj"].phase(x["t"]) for x in tr)})
    return rows


# ---------------------------------------------------------------------------
# One setting of the resolver, full E-DCA, with the validity quantities.
# ---------------------------------------------------------------------------
def evaluate(params, pn, world, B, method=E.FullEDCA, replay=True, facts=True, gaps=None):
    tot = collections.Counter()
    fam_c = {f: collections.Counter() for f in E.FAMILIES}
    per = []
    tk = params["T_K"]
    with p_next(pn):
        for b in B:
            traj, fam = b["traj"], b["fam"]
            res = E.run_trial(method, traj, params, trace=facts)
            nf = E.run_trial(method, traj, dict(params, noise_level=0.0))
            o = E.outcomes(res, traj)
            a1, a0 = E._authority_series(res, traj), E._authority_series(nf, traj)
            row = {"family": fam, "mean_experience": o["mean_qoe"],
                   "regret": b["clair"] - o["mean_qoe"], "switches": o["n_switch"],
                   "reversals": o["reversals"], "delay": o["response_delay"],
                   "d_auth": sum(x != y for x, y in zip(a1, a0)) / traj.horizon}
            per.append(row)
            if not facts:
                continue
            recs = res["records"]
            if replay:
                clean = not R.replay_trial(recs, params, world)
                tot["recon"] += len(recs) if clean else 0
                tot["recon_n"] += len(recs)
            transient = True
            fc = fam_c[fam]
            for r in recs:
                dec = r["decision"]
                inc = dec["incumbent"]
                tot["n"] += 1
                fc["n"] += 1
                holder = dec.get("target", inc)
                tot["compliant"] += r["q_in"][holder] >= E.Q_HARD
                adverse = [c for c in CAPS
                           if r["q_in"][c] < E.Q_HARD and r["X_prev"][c] >= E.Q_HARD]
                benign = [c for c in CAPS
                          if r["q_in"][c] >= E.Q_HARD and r["X_prev"][c] < E.Q_HARD]
                ap = bool(adverse or benign)
                transient = transient and ap
                if transient:
                    tot["transient"] += 1
                    continue
                if adverse:
                    tot["adverse"] += 1
                    fc["adverse"] += 1
                    tot["adverse_incumbent"] += inc in adverse
                elif benign:
                    tot["benign"] += 1
                if dec["locked"]:
                    continue
                if dec.get("transferred"):
                    tot["transfers"] += 1
                    tot["transfers_preference"] += dec["ground"] == "transfer"
                    fc["pref"] += dec["ground"] == "transfer"
                rng0 = random.Random(0)
                X, sup, warm = r["X_real"], dec["supported"], r["warm"]
                # S_AP: gate removed, same basis
                if adverse:
                    tot["act_ap"] += 1
                    fc["act_ap"] += 1
                    m = arbitrate(dec["V"], list(CAPS), inc, warm, True, params, rng0)[0]
                    d = m != dec["target"]
                    tot["s_ap"] += d
                    fc["s_ap"] += d
                # S_cal: no persistence, at divergence boundaries
                if all(e in sup for e in EDGES):
                    dx = X[E.EDGE1] - X[E.EDGE2]
                    dq = r["q_in"][E.EDGE1] - r["q_in"][E.EDGE2]
                    if dx * dq < 0:
                        tot["act_cal"] += 1
                        fc["act_cal"] += 1
                        Vp = E.NoPersistence(params).values(inc, r["qbar"], r["snap"])
                        m = arbitrate(Vp, sup, inc, warm, True, params, rng0)[0]
                        d = m != dec["target"]
                        tot["s_cal"] += d
                        fc["s_cal"] += d
                # S_risk: no border term, in the border region
                if r["B"] == 1:
                    tot["act_risk"] += 1
                    Vc = {c: E.clip01(X[c] - (0.0 if c == inc else E.k_base(X[c], tk)))
                          for c in CAPS}
                    m = arbitrate(Vc, sup, inc, warm, True, params, rng0)[0]
                    tot["s_risk"] += m != dec["target"]
                # Step 1: gap of the best supported alternative against its threshold
                if gaps is not None and inc in EDGES:
                    other = E.EDGE2 if inc == E.EDGE1 else E.EDGE1
                    if other in sup and inc in sup:
                        thr = params["eps_sw"] + E.k_base(X[other], tk) * (1 + pn * r["B"])
                        gaps.append({"family": fam, "phase": r["phase"], "B": r["B"],
                                     "gap": X[other] - X[inc], "threshold": thr})
    med = lambda k, rows=per: st.median(x[k] for x in rows)
    out = {"median_regret": med("regret"), "mean_regret": st.mean(x["regret"] for x in per),
           "mean_experience": st.mean(x["mean_experience"] for x in per),
           "median_switches": med("switches"), "mean_switches": st.mean(x["switches"] for x in per),
           "median_reversals": med("reversals"),
           "mean_reversals": st.mean(x["reversals"] for x in per),
           "median_delay": med("delay"), "mean_d_auth": st.mean(x["d_auth"] for x in per),
           "by_family": {f: {"median_regret": st.median(x["regret"] for x in per if x["family"] == f),
                             "mean_d_auth": st.mean(x["d_auth"] for x in per if x["family"] == f)}
                         for f in E.FAMILIES}}
    if facts:
        out.update({k: tot[k] for k in (
            "n", "compliant", "recon", "recon_n", "transient", "adverse", "benign",
            "adverse_incumbent", "transfers", "transfers_preference",
            "act_ap", "s_ap", "act_cal", "s_cal", "act_risk", "s_risk")})
        for f in E.FAMILIES:
            out["by_family"][f].update(
                adverse_share=fam_c[f]["adverse"] / fam_c[f]["n"],
                pref_transfers=fam_c[f]["pref"],
                act_cal=fam_c[f]["act_cal"], s_cal=fam_c[f]["s_cal"],
                act_ap=fam_c[f]["act_ap"], s_ap=fam_c[f]["s_ap"])
    return out


def separation(params, pn, B):
    """Closed-loop separation of the three E-DCA resolvers: share of boundaries
    at which authority differs from full E-DCA, and each one's operation."""
    out = {}
    with p_next(pn):
        auth = {}
        for m in (E.FullEDCA, E.NoPersistence, E.NoContext):
            rows = []
            for b in B:
                res = E.run_trial(m, b["traj"], params)
                o = E.outcomes(res, b["traj"])
                auth.setdefault(m.name, []).append(E._authority_series(res, b["traj"]))
                rows.append((b["clair"] - o["mean_qoe"], o["n_switch"], o["reversals"]))
            out[m.name] = {"median_regret": st.median(r[0] for r in rows),
                           "mean_switches": st.mean(r[1] for r in rows),
                           "median_reversals": st.median(r[2] for r in rows)}
        for name in (E.NoPersistence.name, E.NoContext.name):
            d = n = 0
            for a, c in zip(auth[E.FullEDCA.name], auth[name]):
                d += sum(x != y for x, y in zip(a, c))
                n += len(a)
            out[name]["authority_differs_from_full"] = d / n
    return out


def lhs(n, seed, ranges=None):
    ranges = ranges or RANGES
    rng = random.Random(seed)
    cols = {}
    for k, (lo, hi) in ranges.items():
        strata = list(range(n))
        rng.shuffle(strata)
        cols[k] = [lo + (hi - lo) * (s + rng.random()) / n for s in strata]
    pts = []
    for i in range(n):
        pts.append({"T_R": min(10, max(2, round(cols["T_R"][i]))),
                    "half_life": cols["half_life"][i], "eps_sw": cols["eps_sw"][i],
                    "T_K": cols["T_K"][i], "p_next": cols["p_next"][i]})
    return pts


def params_of(base, s):
    return dict(base, W_R=int(s["T_R"]), alpha_X=alpha_of(s["half_life"]),
                eps_sw=s["eps_sw"], T_K=s["T_K"])


def frozen_setting(base):
    return {"T_R": base["W_R"], "half_life": half_life_of(base["alpha_X"]),
            "eps_sw": base["eps_sw"], "T_K": base["T_K"], "p_next": FROZEN_PNEXT}


def distance(s, f):
    return math.sqrt(sum(((s[k] - f[k]) / (RANGES[k][1] - RANGES[k][0])) ** 2 for k in RANGES))


def main():
    mode = sys.argv[1]
    base = base_params()
    world, B = bank(base)
    c2 = step2(base, world, B)
    frozen = frozen_setting(base)

    if mode == "step2":
        json.dump(c2, open(OUT / "param_step2_clairvoyant.json", "w"), indent=1)
        print(f"clairvoyant bound, {len(c2)} trajectories")
        for fam in E.FAMILIES:
            rs = [r for r in c2 if r["family"] == fam]
            ph = collections.Counter()
            for r in rs:
                ph.update(r["phases"])
            print(f"  {fam:<10} mean experience {st.mean(r['mean_experience'] for r in rs):.4f}  "
                  f"transfers per trajectory: median {st.median(r['transfers'] for r in rs)}, "
                  f"mean {st.mean(r['transfers'] for r in rs):.2f} "
                  f"(forced {st.mean(r['forced'] for r in rs):.2f}, by preference "
                  f"{st.mean(r['by_preference'] for r in rs):.2f}); by phase {dict(ph)}")
        print("  regret of each resolver at the frozen setting (median | mean), switches (mean)")
        for m in E.METHODS:
            r = evaluate(base, FROZEN_PNEXT, world, B, method=m, facts=False)
            print(f"  {m.name:<22} {r['median_regret']:.4f} | {r['mean_regret']:.4f}   "
                  f"switches {r['mean_switches']:.2f}  reversals {r['mean_reversals']:.2f}")

    elif mode == "step1":
        gaps = []
        r = evaluate(base, FROZEN_PNEXT, world, B, gaps=gaps)
        json.dump({"frozen": frozen, "summary": r, "gaps": gaps},
                  open(OUT / "param_step1_gap.json", "w"))
        print(f"frozen setting {frozen}")
        print(f"decided boundaries with an edge incumbent and both edges supported: {len(gaps)}")
        print(f"  {'family':<10}{'phase':<18}{'n':>6}{'gap p50':>9}{'p95':>8}{'max':>8}"
              f"{'thr p50':>9}{'margin max':>12}{'gap>thr':>9}")
        for fam in E.FAMILIES + ("all",):
            for ph in ("stable", "hovering", "sustained_change", "recovery"):
                g = [x for x in gaps if x["phase"] == ph and (fam == "all" or x["family"] == fam)]
                if not g:
                    continue
                gs = sorted(x["gap"] for x in g)
                q = lambda p: gs[min(len(gs) - 1, int(p * len(gs)))]
                print(f"  {fam:<10}{ph:<18}{len(g):>6}{q(.5):>9.3f}{q(.95):>8.3f}{gs[-1]:>8.3f}"
                      f"{st.median(x['threshold'] for x in g):>9.3f}"
                      f"{max(x['gap'] - x['threshold'] for x in g):>12.3f}"
                      f"{sum(x['gap'] > x['threshold'] for x in g):>9}")
        print(f"  validity at the frozen setting: adverse AP-decisive {r['adverse']} "
              f"(incumbent {r['adverse_incumbent']}), benign {r['benign']}; "
              f"S_AP {r['s_ap']}/{r['act_ap']}; divergence boundaries {r['act_cal']}, "
              f"S_cal {r['s_cal']}/{r['act_cal']}; border {r['act_risk']}, "
              f"S_risk {r['s_risk']}/{r['act_risk']}; transfers {r['transfers']} "
              f"(by preference {r['transfers_preference']})")

    elif mode == "step3":
        pts = [dict(frozen, id="frozen_candidate_v1")] + [dict(s, id=f"lhs{i:03d}")
                                                          for i, s in enumerate(lhs(LHS_N, LHS_SEED))]
        rows = []
        for k, s in enumerate(pts):
            r = evaluate(params_of(base, s), s["p_next"], world, B)
            r["setting"] = s
            r["distance_to_frozen"] = distance(s, frozen)
            rows.append(r)
            if k % 20 == 0:
                print(f"  {k}/{len(pts)} settings", flush=True)
        json.dump(rows, open(OUT / "param_step3_lhs.json", "w"), indent=1)
        print(f"wrote {len(rows)} settings")

    elif mode == "step4":
        rows = []
        for w in range(2, 11):
            r = evaluate(dict(base, W_R=w), FROZEN_PNEXT, world, B, method=E.QoEMax, facts=False)
            rows.append({"resolver": "qoe_max", "T_R": w, "T_K": None, **r})
            for tk in (2, 3, 4, 5, 6, 7, 8):
                r = evaluate(dict(base, W_R=w, T_K=float(tk)), FROZEN_PNEXT, world, B,
                             method=E.FixedUtility, facts=False)
                rows.append({"resolver": "fixed_utility", "T_R": w, "T_K": tk, **r})
        json.dump(rows, open(OUT / "param_step4_baselines.json", "w"), indent=1)
        for name in ("qoe_max", "fixed_utility"):
            rs = [r for r in rows if r["resolver"] == name]
            ok = [r for r in rs if r["median_reversals"] <= 1] or rs
            best = min(ok, key=lambda r: r["median_regret"])
            cur = [r for r in rs if r["T_R"] == base["W_R"] and r["T_K"] in (None, int(base["T_K"]))][0]
            print(f"  {name:<14} settings {len(rs)}; with median reversals <= 1: "
                  f"{sum(r['median_reversals'] <= 1 for r in rs)}")
            for tag, r in (("as configured", cur), ("best by the rule", best)):
                print(f"     {tag:<17} T_R {r['T_R']} T_K {r['T_K']}  median regret "
                      f"{r['median_regret']:.4f}  switches {r['mean_switches']:.2f}  "
                      f"median reversals {r['median_reversals']}  D_auth {r['mean_d_auth']:.4f}")

    elif mode == "ceiling":
        # dense search where the first sample found preference-driven transfers
        box = {"T_R": (2, 10), "half_life": (2.0, 12.0), "eps_sw": (0.0, 0.08),
               "T_K": (2.0, 8.0), "p_next": (0.0, 0.6)}
        pts = [dict(s, id=f"c{i:03d}") for i, s in enumerate(lhs(400, 20261130, box))]
        rows = []
        for k, s in enumerate(pts):
            prm = params_of(base, s)
            r = evaluate(prm, s["p_next"], world, B)
            r["setting"] = s
            r["distance_to_frozen"] = distance(s, frozen)
            r["variants"] = separation(prm, s["p_next"], B)
            rows.append(r)
            if k % 50 == 0:
                print(f"  {k}/{len(pts)} settings", flush=True)
        json.dump({"box": box, "rows": rows},
                  open(OUT / "param_ceiling_search.json", "w"), indent=1)
        print(f"wrote {len(rows)} settings")

    elif mode == "select":
        rows = json.load(open(OUT / "param_step3_lhs.json"))
        n = len(rows)
        print(f"{n} settings (frozen_candidate_v1 + {n - 1} Latin-hypercube points)")
        print(f"  compliance = 1 in {sum(r['compliant'] == r['n'] for r in rows)}/{n}; "
              f"full reconstruction = 1 in {sum(r['recon'] == r['recon_n'] for r in rows)}/{n}")
        print(f"  median reversals <= 1 in {sum(r['median_reversals'] <= 1 for r in rows)}/{n}")
        print(f"  S_cal > 0 in at least two families: "
              f"{sum(sum(r['by_family'][f]['s_cal'] > 0 for f in E.FAMILIES) >= 2 for r in rows)}/{n}; "
              f"S_cal > 0 anywhere: {sum(r['s_cal'] > 0 for r in rows)}/{n}")
        print(f"  preference-driven transfers > 0: "
              f"{sum(r['transfers_preference'] > 0 for r in rows)}/{n}")
        fz = rows[0]

        def show(tag, r):
            s = r["setting"]
            fams = " ".join(f"{100 * r['by_family'][f]['adverse_share']:.1f}%" for f in E.FAMILIES)
            print(f"  {tag:<28} T_R {s['T_R']:>2} half-life {s['half_life']:>5.1f} eps {s['eps_sw']:.3f} "
                  f"T_K {s['T_K']:.2f} p_next {s['p_next']:.2f} | median regret {r['median_regret']:.4f} "
                  f"switches {r['mean_switches']:.2f} med.rev {r['median_reversals']} "
                  f"D_auth {r['mean_d_auth']:.4f} | adverse {fams} | "
                  f"S_AP {r['s_ap']}/{r['act_ap']} S_cal {r['s_cal']}/{r['act_cal']} "
                  f"S_risk {r['s_risk']}/{r['act_risk']} | pref. transfers {r['transfers_preference']}")
        show("frozen_candidate_v1", fz)
        for thr in (0.03, 0.05):
            c12 = [r for r in rows if r["compliant"] == r["n"] and r["recon"] == r["recon_n"]
                   and r["median_reversals"] <= 1]
            c3 = [r for r in c12 if all(r["by_family"][f]["adverse_share"] >= thr
                                        for f in E.FAMILIES)]
            c4 = [r for r in c3 if sum(r["by_family"][f]["s_cal"] > 0
                                       for f in E.FAMILIES) >= 2]
            pool = c4 or c3
            print(f"\n  activation threshold {thr:.0%} of boundaries in every family: "
                  f"feasible after constraints 1-2: {len(c12)}, after 3: {len(c3)}, after 4: {len(c4)}")
            if pool:
                best = min(pool, key=lambda r: (round(r["median_regret"], 6),
                                                r["distance_to_frozen"]))
                show("selected by the rule", best)
            else:
                print("  no feasible setting")
        best_any = min(rows, key=lambda r: r["median_regret"])
        show("\n  lowest median regret, no constraint", best_any)


if __name__ == "__main__":
    main()

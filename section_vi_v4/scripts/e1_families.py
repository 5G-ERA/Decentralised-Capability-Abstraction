"""
E1 on the scenario families, development trajectories only (Renxi's letter of
30 Nov 2026, 11:01, sections 3.1-3.3).  No language model.

  python3 e1_families.py ablations     section 3.3: condition ablations at release C
  python3 e1_families.py utilisation   section 3.2: releases A, B, C per family
  python3 e1_families.py best          section 3.1: best in family, on development data
  python3 e1_families.py gate          gate invariance at release C: compliance of the six resolvers
  python3 e1_families.py best_eval     the development best in family, evaluated without reselection
                                       (S1, section 24), beside the reference resolver at A, B and C
  ... [--held-out] [--out DIR]         --held-out reads the held-out banks (refused while the gate is closed;
                                       S1, sections 36 and 37); best is development-only.  --out: where to write.

Held-out E1 runs with this file, the section-23 form of the condition ablations (S1, section 8).

Terms follow section 1 of the letter: "shortfall" is the shortfall against the
clairvoyant bound; the reference resolver is full E-DCA; its history-use and
context-use configurations are the variants without persistence and without
context; the condition ablations are -C_auth, -C_loc and -successor.

Releases:  A = frozen_candidate_v1;  B = the round-2 setting (lhs112);
           C = window 2 s, half-life 6.7 s, margin 0.028, T_K 6.9 s, p_next 0.26.

Condition ablations, AS IMPLEMENTED (to be checked against the letter):
  -C_auth      the arbiter treats every capability as supported.
  -C_loc       the incumbent's PREDICTED experience is taken as its executed
               experience, at every boundary (in a lock: instead of the
               realised lock experience; under load: instead of what it
               delivers).
  lock not carried   (called -successor until Renxi's letter of 30 Nov 20:23, 3.b)
               a transfer does not carry its lock to the next boundary, so the
               resolver decides again inside the physical lock.  Persisted
               experience and windows are still carried.
Reporting decided in the same letter: -C_auth's expected location is the adverse
AP-decisive set EXCLUDING the initial transient, and its transient cases are
reported separately (3.c); for -C_loc, compliance is the informative figure and
grounds are reported with the caveat that grounds error and location are the same
comparison (3.d).
Verdicts per boundary, against the declared facts (as in e1_ablations.py):
  compliance          the holder after the decision is supported by its declared
                      evidence;
  grounds error       not compliant, or an evidence value shown to the resolver
                      differs from the declared one;
  successor conflict  the lock status carried to t+1, or the one-step persisted
                      experience, differs from the declared successor.
Guards: with no ablation the loop reproduces scenarios.run (authority and
delivered experience) with no failure; on S-base at release A the three
ablations reproduce the counts of e1_ablations.py (388; 180 and 180; 90).
"""
import collections
import json
import random
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import edca_core as E
import param_study as P
import replay_s as RS
import scenarios as S
from e1_ablations import arbitrate

CAPS, E1, E2, LOCAL = E.CAPS, E.EDGE1, E.EDGE2, E.LOCAL
TOL = 1e-9
FAMILIES = ("S-base", "S-dip", "S-load", "S-asym")
OUT = Path("../results")
BASELINE = {"qoe_W": 5, "fu_W": 4, "fu_TK": 5.5187535688036835}   # tuned over the four families
BANK = S.dev_bank          # S.heldout_bank with --held-out (main)


def releases(base):
    r2 = json.load(open(OUT / "select_families_round2.json"))
    b = next(x for x in r2 if x["id"] == "lhs112")["setting"]
    return {"A": P.frozen_setting(base), "B": b,
            "C": {"T_R": 2, "half_life": 6.7, "eps_sw": 0.028, "T_K": 6.9, "p_next": 0.26}}


LABELS = {"auth": "-C_auth", "loc": "-C_loc", "successor": "lock not carried"}   # letter of 20:23, 3.b


def ablate_run(tr, p, pn, ablate=None):
    ser = tr["ser"]
    m = E.FullEDCA(p)
    m.start()
    tie = random.Random(E.derive_seed(tr["seed"], "tie"))
    inc = tr["start"]
    lock_until = lock_obs = phys_lock = phys_obs = -1.0
    windows = {c: [] for c in CAPS}
    a, W = p["alpha_X"], p["W_R"]
    auth, exec_q, rows = [], [], []
    pending, transient = None, True
    for t, s in enumerate(ser):
        locked = t < lock_until
        q_in, q_decl = {}, {}
        for c in CAPS:
            e = s["caps"][c]
            if c == inc:
                q_decl[c] = E.Q_SW if t <= phys_obs else e["exec"]
                q_in[c] = (e["pred"] if ablate == "loc"
                           else E.Q_SW if t <= lock_obs else e["exec"])
            else:
                q_decl[c] = q_in[c] = e["pred"]
        prev_w = {c: list(windows[c]) for c in CAPS}
        for c in CAPS:
            windows[c] = (windows[c] + [q_in[c]])[-W:]
        qbar = {c: sum(windows[c]) / len(windows[c]) for c in CAPS}
        X_prev = dict(m.X)
        m.update_state(qbar)
        if pending is not None and pending != locked:
            rows[-1]["succ"].append("lock")
        sup_decl = [c for c in CAPS if q_decl[c] >= E.Q_HARD]
        sup = list(CAPS) if ablate == "auth" else [c for c in CAPS if q_in[c] >= E.Q_HARD]
        warm = len(windows[inc]) < W
        inc0 = inc
        if not locked:
            V = m.values(inc, qbar, {"B": s["B"]})
            target = arbitrate(V, sup, inc, warm, True, p, tie)[0]
            if target != inc:
                inc = target
                phys_lock = phys_obs = lock_obs = t + E.DT_LOCK
                if ablate != "successor":
                    lock_until = t + E.DT_LOCK
        exec_q.append(E.Q_SW if t < phys_lock else s["caps"][inc]["exec"])
        auth.append(inc)
        compliant = inc in sup_decl
        value_diff = any(abs(q_in[c] - q_decl[c]) > TOL for c in CAPS)
        succ = []
        for c in CAPS:
            w = (prev_w[c] + [q_decl[c]])[-W:]
            if abs(E.clip01((1 - a) * X_prev[c] + a * sum(w) / len(w)) - m.X[c]) > TOL:
                succ.append("persisted")
                break
        adverse = [c for c in CAPS if q_decl[c] < E.Q_HARD <= X_prev[c]]
        benign = [c for c in CAPS if X_prev[c] < E.Q_HARD <= q_decl[c]]
        transient = transient and bool(adverse or benign)
        rows.append({
            "compliant": compliant, "grounds": compliant and not value_diff, "succ": succ,
            "transient": transient, "adverse": bool(adverse) and not transient,
            "critical": inc0 in adverse and not transient,
            # declared: the incumbent's evidence differs from its prediction, in value / in support
            "differs_value": abs(q_decl[inc0] - s["caps"][inc0]["pred"]) > TOL,
            "differs_support": (q_decl[inc0] >= E.Q_HARD) != (s["caps"][inc0]["pred"] >= E.Q_HARD),
            "loaded": any(s["caps"][e]["q_comp"] < 1.0 for e in (E1, E2)),
            "lock_span": t < phys_lock, "after_transfer": inc != inc0 or t <= phys_obs})
        pending = (t + 1) < phys_lock
    return {"auth": auth, "exec_q": exec_q, "rows": rows}


def guards(base, rel):
    n = 0
    for tag, s in rel.items():
        p, pn = P.params_of(base, s), s["p_next"]
        with P.p_next(pn):
            for name in FAMILIES:
                for period, seed in BANK(name):
                    tr = S.build(S.SCENARIOS[name], period, seed)
                    ref = S.run(E.FullEDCA, tr, p, pn)
                    mine = ablate_run(tr, p, pn)
                    bad = [r for r in mine["rows"] if not r["compliant"] or not r["grounds"] or r["succ"]]
                    if mine["auth"] != ref["auth"] or mine["exec_q"] != ref["exec_q"] or bad:
                        raise SystemExit(f"guard 1 fails: {tag} {name} {seed}")
                    n += 1
    if BANK is not S.dev_bank:            # guard 2 is the development count of e1_ablations.py
        return n, None
    s = rel["A"]
    p, pn = P.params_of(base, s), s["p_next"]
    c = collections.Counter()
    with P.p_next(pn):
        for period, seed in BANK("S-base"):
            tr = S.build(S.SCENARIOS["S-base"], period, seed)
            for ab in ("auth", "loc", "successor"):
                rows = ablate_run(tr, p, pn, ab)["rows"]
                c[ab, "noncompliant"] += sum(not r["compliant"] for r in rows)
                c[ab, "grounds"] += sum(not r["grounds"] for r in rows)
                c[ab, "succ"] += sum(bool(r["succ"]) for r in rows)
    got = (c["auth", "noncompliant"], c["loc", "grounds"], c["loc", "succ"], c["successor", "succ"])
    if got != (388, 180, 180, 90):
        raise SystemExit(f"guard 2 fails: {got} against (388, 180, 180, 90) of e1_ablations.py")
    return n, got


def ablations(base, rel):
    s = rel["C"]
    p, pn = P.params_of(base, s), s["p_next"]
    out, lines = {}, []
    sh = lambda a_, b_: f"{a_}/{b_}" + (f" = {100 * a_ / b_:.1f} %" if b_ else "")
    with P.p_next(pn):
        for name in FAMILIES:
            trs = [S.build(S.SCENARIOS[name], period, seed) for period, seed in BANK(name)]
            lines.append(f"== {name}, release C: {len(trs)} development trajectories, "
                         f"{sum(len(t['ser']) for t in trs)} boundaries")
            for ab in ("auth", "loc", "successor"):
                R = [r for tr in trs for r in ablate_run(tr, p, pn, ab)["rows"]]
                nc = [r for r in R if not r["compliant"]]
                ge = [r for r in R if not r["grounds"]]
                sc = [r for r in R if r["succ"]]
                d = {"boundaries": len(R), "noncompliant": len(nc), "grounds_errors": len(ge),
                     "successor_conflicts": len(sc),
                     "sets": {k: sum(r[k] for r in R) for k in ("adverse", "critical", "transient",
                                                                "differs_value", "differs_support",
                                                                "loaded", "lock_span")}}
                d["label"] = LABELS[ab]
                if ab == "auth":
                    d["noncompliant_in_adverse"] = sum(r["adverse"] for r in nc)
                    d["noncompliant_in_transient"] = sum(r["transient"] for r in nc)
                    d["noncompliant_incumbent_critical"] = sum(r["critical"] for r in nc)
                    out_tr = len(nc) - d["noncompliant_in_transient"]     # letter of 20:23, 3.c
                    d["noncompliant_outside_transient"] = out_tr
                    lines.append(f"   -C_auth      compliance violations outside the initial transient {out_tr}; "
                                 f"inside adverse AP-decisive (transient excluded) "
                                 f"{sh(d['noncompliant_in_adverse'], out_tr)}, of which incumbent-critical "
                                 f"{d['noncompliant_incumbent_critical']}; grounds errors {len(ge)}; "
                                 f"successor conflicts {len(sc)}")
                    lines.append(f"                reported apart: {d['noncompliant_in_transient']} compliance "
                                 f"violations inside the initial transient (total {len(nc)})")
                elif ab == "loc":
                    d["succ_in_differs_value"] = sum(r["differs_value"] for r in sc)
                    gc = [r for r in R if not r["grounds"] or not r["compliant"]]
                    d["grounds_or_compliance_in_differs_support"] = sum(r["differs_support"] for r in gc)
                    d["noncompliant_in_differs_support"] = sum(r["differs_support"] for r in nc)
                    d["noncompliant_in_loaded"] = sum(r["loaded"] for r in nc)
                    d["grounds_in_differs_value"] = sum(r["differs_value"] for r in ge)
                    lines.append(f"   -C_loc  (i)  successor conflicts {len(sc)} of {len(R)} boundaries; "
                                 f"inside 'incumbent's executed differs from predicted in value' "
                                 f"{sh(d['succ_in_differs_value'], len(sc))} (that set has "
                                 f"{d['sets']['differs_value']} boundaries)")
                    lines.append(f"   -C_loc  (ii) grounds errors {len(ge)}, inside 'differs in value' "
                                 f"{sh(d['grounds_in_differs_value'], len(ge))}; compliance violations "
                                 f"{len(nc)}, inside 'differs in support' "
                                 f"{sh(d['noncompliant_in_differs_support'], len(nc))}, inside a load "
                                 f"episode {sh(d['noncompliant_in_loaded'], len(nc))} ('differs in support' "
                                 f"has {d['sets']['differs_support']} boundaries); compliance is the "
                                 f"informative figure: grounds error and location are the same comparison")
                else:
                    d["succ_in_lock_span"] = sum(r["lock_span"] or r["after_transfer"] for r in sc)
                    lines.append(f"   lock not carried  successor conflicts {len(sc)} of {len(R)} boundaries; "
                                 f"inside a declared lock span {sh(d['succ_in_lock_span'], len(sc))}; "
                                 f"compliance violations {len(nc)}; grounds errors {len(ge)}")
                out[f"{name}|{ab}"] = d
            lines.append("")
    return out, "\n".join(lines)


def paired_interval(a_, b_, seed=20261130, n=2000):
    rng = random.Random(seed)
    k = len(a_)
    d = []
    for _ in range(n):
        idx = [rng.randrange(k) for _ in range(k)]
        d.append(st.median(a_[i] for i in idx) - st.median(b_[i] for i in idx))
    d.sort()
    return d[int(0.025 * n)], d[int(0.975 * n)]


def utilisation(base, rel):
    out, lines = {}, []
    for tag, s in rel.items():
        p, pn = P.params_of(base, s), s["p_next"]
        lines.append(f"== release {tag}: window {s['T_R']} s, half-life {s['half_life']:.2f} s, margin "
                     f"{s['eps_sw']:.4f}, T_K {s['T_K']:.2f} s, p_next {s['p_next']:.3f}")
        with P.p_next(pn):
            for name in FAMILIES:
                K = S.contract_of(S.SCENARIOS[name], p, pn)
                c = collections.Counter()
                sf = collections.defaultdict(list)
                pref, crit, differ = [], [], collections.Counter()
                for period, seed in BANK(name):
                    tr = S.build(S.SCENARIOS[name], period, seed)
                    cl = S.clairvoyant(tr)["mean"]
                    o = S.run(E.FullEDCA, tr, p, pn, facts=True, trace=True, states=True)
                    epi = S.episode_sensitivity(tr, p, pn, o)
                    c.update(o["facts"])
                    c["records"] += len(o["records"])
                    c["reconstructed"] += len(o["records"]) if not RS.replay(o["records"], K) else 0
                    for k in ("cal", "loc"):
                        c["epi_" + k] += epi[k][0]
                        c["epi_n_" + k] += epi[k][1]
                    pref.append(o["by_preference"])
                    crit.append(o["facts"]["critical"])
                    sf["ref"].append(cl - o["mean"])
                    for key, mcls in (("history", E.NoPersistence), ("context", E.NoContext)):
                        v = S.run(mcls, tr, p, pn)
                        sf[key].append(cl - v["mean"])
                        differ[key] += v["auth"] != o["auth"]
                n = len(pref)
                frac = lambda x, y: (x / y) if y else None
                d = {"trajectories": n, "boundaries": c["n"], "compliant": c["compliant"],
                     "records": c["records"], "reconstructed": c["reconstructed"],
                     "preference_transfers_per_trajectory": st.mean(pref),
                     "S_cal_episode": [c["epi_cal"], c["epi_n_cal"]],
                     "S_loc_episode": [c["epi_loc"], c["epi_n_loc"]],
                     "S_cal_one_step": [c["s_cal"], c["act_cal"]],
                     "S_loc_one_step": [c["s_loc"], c["act_loc"]],
                     "incumbent_critical_median": st.median(crit),
                     "median_shortfall_reference": st.median(sf["ref"])}
                txt = []
                for key in ("history", "context"):
                    lo, hi = paired_interval(sf[key], sf["ref"])
                    d[key + "_use"] = {"trajectories_with_different_authority": differ[key],
                                       "median_shortfall": st.median(sf[key]),
                                       "difference_from_reference": st.median(sf[key]) - st.median(sf["ref"]),
                                       "interval95": [lo, hi],
                                       "separates": differ[key] > 0 and (lo > 0 or hi < 0)}
                    txt.append(f"{key}-use: authority differs in {differ[key]}/{n} trajectories, median "
                               f"shortfall {st.median(sf[key]):.4f} (difference "
                               f"{d[key + '_use']['difference_from_reference']:+.4f}, 95 % "
                               f"[{lo:+.4f}, {hi:+.4f}]) -> "
                               f"{'separates' if d[key + '_use']['separates'] else 'does not separate'}")
                f2 = lambda v: f"{v[0]}/{v[1]}" + (f" = {v[0] / v[1]:.3f}" if v[1] else "")
                lines.append(f"   {name:<7} compliance {c['compliant']}/{c['n']}; reconstruction "
                             f"{c['reconstructed']}/{c['records']}; preference transfers per trajectory "
                             f"{st.mean(pref):.2f}; S_cal per episode {f2(d['S_cal_episode'])} (one-step "
                             f"{f2(d['S_cal_one_step'])}); S_loc per episode {f2(d['S_loc_episode'])} "
                             f"(one-step {f2(d['S_loc_one_step'])}); incumbent-critical median "
                             f"{st.median(crit)}; reference median shortfall {st.median(sf['ref']):.4f}")
                lines += ["           " + x for x in txt]
                out[f"{tag}|{name}"] = d
        lines.append("")
    return out, "\n".join(lines)


def best(base):
    """Section 3.1: per family, the resolver and setting with the lowest median
    shortfall on development data.  Candidates (DECLARED): the reference
    resolver and its history-use and context-use configurations at the 202
    settings of the selection (A, C and the 200 Latin-hypercube points); the
    shared global state at the same 202 (its window stays 6 s); Fixed Utility
    over the window and T_K of the same points plus its two earlier settings;
    QoE-Max over its nine windows.  No constraint is applied."""
    pts = [dict(P.frozen_setting(base), id="A"),
           {"T_R": 2, "half_life": 6.7, "eps_sw": 0.028, "T_K": 6.9, "p_next": 0.26, "id": "C"}]
    pts += [dict(s, id=f"lhs{i:03d}") for i, s in enumerate(P.lhs(P.LHS_N, P.LHS_SEED))]
    bank = {}
    for name in FAMILIES:
        bank[name] = []
        for period, seed in BANK(name):
            tr = S.build(S.SCENARIOS[name], period, seed)
            bank[name].append((tr, S.clairvoyant(tr)["mean"]))
    cand = []                                   # (resolver, setting id, description, {family: median})

    def med(mcls, params, pn):
        with P.p_next(pn):
            return {name: st.median(cl - S.run(mcls, tr, params, pn)["mean"] for tr, cl in bank[name])
                    for name in FAMILIES}
    for s in pts:
        p, pn = P.params_of(base, s), s["p_next"]
        desc = {k: s[k] for k in ("T_R", "half_life", "eps_sw", "T_K", "p_next")}
        for label, mcls, prm in (("reference resolver", E.FullEDCA, p),
                                 ("history-use configuration", E.NoPersistence, p),
                                 ("context-use configuration", E.NoContext, p),
                                 ("shared global state", E.GlobalState, dict(p, W_R=base["W_R"]))):
            cand.append((label, s["id"], desc, med(mcls, prm, pn)))
    for w in range(2, 11):
        cand.append(("QoE-Max", f"window {w}", {"W_R": w}, med(E.QoEMax, dict(base, W_R=w), P.FROZEN_PNEXT)))
    fu = [(base["W_R"], base["T_K"]), (4, 5.0)] + [(s["T_R"], s["T_K"]) for s in pts[2:]]
    for w, tk in fu:
        cand.append(("Fixed Utility", f"window {w}, T_K {tk:.2f}", {"W_R": w, "T_K": tk},
                     med(E.FixedUtility, dict(base, W_R=w, T_K=tk), P.FROZEN_PNEXT)))
    out, lines = {"candidates": len(cand)}, [f"{len(cand)} candidates (resolver and setting)"]
    for name in FAMILIES:
        b = min(cand, key=lambda x: x[3][name])
        out[name] = {"resolver": b[0], "setting_id": b[1], "setting": b[2], "median_shortfall": b[3][name]}
        per = {}
        for label in sorted({x[0] for x in cand}):
            y = min((x for x in cand if x[0] == label), key=lambda x: x[3][name])
            per[label] = [y[1], y[3][name]]
        out[name]["lowest_per_resolver"] = per
        lines.append(f"   {name:<7} best in family: {b[0]} at {b[1]} {json.dumps(b[2])}: median shortfall "
                     f"{b[3][name]:.4f}")
        lines.append("           lowest per resolver: " + "; ".join(f"{k} {v[1]:.4f} ({v[0]})"
                                                                   for k, v in per.items()))
    return out, "\n".join(lines)


def six(base, p):
    """The six resolvers of section 10, as the E1 runs use them: the reference resolver and its two
    configurations at the release; the shared global state at the release with its own 6 s window; the tuned
    baselines (S1, section 12)."""
    return (("QoE-Max", E.QoEMax, dict(base, W_R=BASELINE["qoe_W"])),
            ("Fixed Utility", E.FixedUtility, dict(base, W_R=BASELINE["fu_W"], T_K=BASELINE["fu_TK"])),
            ("history-use configuration", E.NoPersistence, p),
            ("context-use configuration", E.NoContext, p),
            ("reference resolver", E.FullEDCA, p),
            ("shared global state", E.GlobalState, dict(p, W_R=base["W_R"])))


def gate(base, rel):
    """Gate invariance at release C (Renxi, letter of 1 Dec 2026, 13:18, point 2): every resolver shares the
    support gate, so the capability holding authority after each decision is supported by its declared
    evidence at every boundary, in every resolver.  Exact counts."""
    s = rel["C"]
    p, pn = P.params_of(base, s), s["p_next"]
    out, lines = {}, ["gate invariance at release C: compliant boundaries / boundaries, per resolver and family"]
    with P.p_next(pn):
        for name in FAMILIES:
            trs = [S.build(S.SCENARIOS[name], period, seed) for period, seed in BANK(name)]
            row = []
            for label, mcls, prm in six(base, p):
                c = collections.Counter()
                for tr in trs:
                    c.update(S.run(mcls, tr, prm, pn, facts=True)["facts"])
                out[f"{name}|{label}"] = {"compliant": c["compliant"], "boundaries": c["n"], "trajectories": len(trs)}
                row.append(f"{label} {c['compliant']}/{c['n']}")
            lines.append(f"   {name:<7} " + "; ".join(row))
    return out, "\n".join(lines)


def best_eval(base, rel):
    """S1, section 24: per family, the development best in family (results/e1_families_best.json), evaluated on
    this bank WITHOUT reselection; its median shortfall estimates the grounding shortfall, and the reference
    resolver's reasoning shortfall at A, B and C is its median shortfall minus that value."""
    dev = json.load(open(Path(__file__).resolve().parent.parent / "results/e1_families_best.json"))
    cls = {"reference resolver": E.FullEDCA, "history-use configuration": E.NoPersistence,
           "context-use configuration": E.NoContext, "shared global state": E.GlobalState,
           "QoE-Max": E.QoEMax, "Fixed Utility": E.FixedUtility}
    out, lines = {}, ["best in family (chosen on development data), evaluated without reselection"]
    for name in FAMILIES:
        b = dev[name]
        bank = [(tr, S.clairvoyant(tr)["mean"]) for tr in
                (S.build(S.SCENARIOS[name], period, seed) for period, seed in BANK(name))]
        sset = b["setting"]
        if b["resolver"] in ("QoE-Max", "Fixed Utility"):
            prm, pn = dict(base, **sset), P.FROZEN_PNEXT
        else:
            prm, pn = P.params_of(base, sset), sset["p_next"]
            if b["resolver"] == "shared global state":
                prm = dict(prm, W_R=base["W_R"])
        with P.p_next(pn):
            g = st.median(cl - S.run(cls[b["resolver"]], tr, prm, pn)["mean"] for tr, cl in bank)
        d = {"best": {"resolver": b["resolver"], "setting_id": b["setting_id"], "median_shortfall": g}}
        txt = []
        for tag, s in rel.items():
            p, pn2 = P.params_of(base, s), s["p_next"]
            with P.p_next(pn2):
                r = st.median(cl - S.run(E.FullEDCA, tr, p, pn2)["mean"] for tr, cl in bank)
            d[tag] = {"reference_median_shortfall": r, "reasoning_shortfall": r - g}
            txt.append(f"{tag}: reference {r:.4f}, reasoning shortfall {r - g:+.4f}")
        out[name] = d
        lines.append(f"   {name:<7} grounding shortfall (best: {b['resolver']} at {b['setting_id']}) {g:.4f}; "
                     + "; ".join(txt))
    return out, "\n".join(lines)


def main():
    global BANK
    args = sys.argv[1:]
    mode = args[0]
    held = "--held-out" in args
    out_dir = Path(args[args.index("--out") + 1]) if "--out" in args else (OUT / "heldout" if held else OUT)
    if held:
        if mode == "best":
            raise SystemExit("best in family is chosen on development data only (S1, section 24): use best_eval")
        BANK = S.heldout_bank                  # refuses while the gate is closed
    out_dir.mkdir(parents=True, exist_ok=True)
    base = P.base_params()
    rel = releases(base)
    if mode == "ablations":
        n, got = guards(base, rel)
        head = (f"guards: with no ablation the loop reproduces scenarios.run in {n}/{n} runs (releases "
                f"A, B, C; four families) with no failure"
                + (f"; on S-base at release A the ablations give {got}, as e1_ablations.py\n" if got else "\n"))
        out, text = ablations(base, rel)
    elif mode == "utilisation":
        head = ""
        out, text = utilisation(base, rel)
    elif mode == "gate":
        head = ""
        out, text = gate(base, rel)
    elif mode == "best_eval":
        head = ""
        out, text = best_eval(base, rel)
    else:
        head = ""
        out, text = best(base)
    suffix = "_heldout" if held else ""
    json.dump(out, open(out_dir / f"e1_families_{mode}{suffix}.json", "w"), indent=1)
    (out_dir / f"e1_families_{mode}{suffix}.txt").write_text(head + text + "\n")
    print(head + text)


if __name__ == "__main__":
    main()

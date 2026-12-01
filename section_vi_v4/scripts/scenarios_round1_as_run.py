"""
Scenario families (Renxi's letter of 29 Nov 2026, 17:37, sections 3-4) and the
design-validity criteria, checked on development trajectories.  No language
model.  The frozen engine (edca_core.py) is not modified: this module runs the
same loop over a scenario's own evidence series, and before reporting it
checks that on S-base it reproduces the engine's transfers and delivered
experience for the six resolvers.

System constants, fixed in every family: lock 2 s, lock experience 0.25,
boundary interval 1 s, floor 0.20, the noise model, corridor 20 m.

Families (construction v1; values marked * are OURS and need confirming):

  S-base   unchanged: three behaviour families (20, 4, 40 s), amplitude 0.6 m.
  S-dip    hover amplitude 1.5 m; periods 20 and 40 s.  Nothing else changes.
  S-load   S-base geometry, periods 20 and 40 s, plus unannounced load
           episodes on one edge: about one per 60 s (exponential gaps),
           lasting 10-30 s, random edge.  * During an episode the edge's
           compute-side quality is a LEVEL drawn from 0.15-0.40 (the letter
           says "drops by a depth drawn from 0.15-0.40"; with the release's
           composition, experience = min(network, compute), a compute quality
           of 0.60-0.85 would change nothing near the border and could never
           go below the floor).  Levels below 0.20 take the edge below the
           floor; the others do not.  The signal is unchanged: the edge's
           PREDICTED experience (from its signal) ignores the load, and only
           its EXECUTED experience (while it holds authority) shows it.
  S-asym   asymmetric edges, periods 20 and 40 s, amplitude 0.6 m, noise 5 %
           on Edge1 and 10 % on Edge2.  Edge2's peak signal is 30 % higher
           (15.6 against 12 Mbps) and its coverage 20 % narrower.  * In the
           20 m corridor Edge1's coverage is 11 m, so an Edge2 coverage of
           8.8 m would leave no point where both edges are supported.  Edge1
           is therefore given a coverage of 12.5 m (slope 0.704) and Edge2
           10 m (slope 1.24), and the robot hovers around the point where the
           two experiences cross (about 10.9 m) instead of the midline.

Development seeds: S-asym 1300-1329, S-load 1400-1429, S-dip 1500-1529; in
each, the first 15 use the 20 s period and the last 15 the 40 s period *.
Held-out seeds 9000-9449 are refused.

Evidence, per boundary and capability: the incumbent's is EXECUTED (what it
delivers), any other capability's is PREDICTED (from its signal through its
owner's map); the two boundaries after a transfer carry the realised lock
experience.  In S-base, S-dip and S-asym executed and predicted coincide.

Design-validity criteria (letter, section 4), as computed here:
  1 clairvoyant behaviour   S-asym: median preference transfers per trajectory
                            >= 1.  S-load: share of loaded edge-boundaries on
                            which the clairvoyant holds the loaded edge <=
                            20 %.  S-dip: of the support losses of an edge the
                            clairvoyant was holding in the 5 boundaries before
                            *, the share it had already left >= 80 %.
  2 activation              tested set >= 3 % of boundaries in each period:
                            adverse AP-decisive (S-dip), history-present
                            divergence (S-load, S-asym); S-dip also needs a
                            median of >= 5 incumbent-critical adverse
                            boundaries per trajectory.
  3 sensitivity             S >= 0.05 by one-step counterfactual on the same
                            basis: S_AP (S-dip), S_cal and S_loc (S-load),
                            S_cal (S-asym).  S_loc is taken over the
                            boundaries at which the incumbent's executed
                            experience differs from its predicted one *.
  4 headroom                range of median regret over the six resolvers >=
                            twice the 95 % bootstrap half-width of one
                            resolver's median regret; the LARGEST half-width
                            of the six is used * (2000 resamples, fixed seed).
"""
import collections
import json
import random
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import edca_core as E
from e1_ablations import arbitrate
import param_study as P

CAPS, E1, E2, LOCAL = E.CAPS, E.EDGE1, E.EDGE2, E.LOCAL
HELD_OUT = range(9000, 9450)
PERIOD_FAMILY = {20: "normal", 40: "low_freq", 4: "high_freq"}
L = 20.0


class Scenario:
    def __init__(self, name, maps=None, noise=None, amp=0.6, hover="midline",
                 load=False, tests=None):
        self.name = name
        self.maps = maps or {E1: (12.0, 0.8), E2: (12.0, 0.8)}
        self.noise = noise or {E1: 0.05, E2: 0.05}
        self.amp, self.hover, self.load, self.tests = amp, hover, load, tests

    def b_map(self, cap, x):
        b0, k = self.maps[cap]
        return max(0.0, b0 - k * (x if cap == E1 else L - x))

    def crossing(self):
        lo, hi = 0.0, L
        f = lambda x: E.q_net_edge(self.b_map(E1, x)) - E.q_net_edge(self.b_map(E2, x))
        for _ in range(60):
            mid = (lo + hi) / 2
            if f(mid) > 0:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2


SCENARIOS = {
    "S-base": Scenario("S-base"),
    "S-dip": Scenario("S-dip", amp=1.5, tests="AP"),
    "S-load": Scenario("S-load", load=True, tests="cal+loc"),
    "S-asym": Scenario("S-asym", maps={E1: (12.0, 0.704), E2: (15.6, 1.24)},
                       noise={E1: 0.05, E2: 0.10}, hover="crossing", tests="cal"),
}
DEV = {"S-asym": 1300, "S-load": 1400, "S-dip": 1500}


def dev_bank(name):
    """[(period_s, seed)] of the development trajectories of a family."""
    if name == "S-base":
        return ([(20, 1000 + i) for i in range(30)] + [(4, 1100 + i) for i in range(30)]
                + [(40, 1200 + i) for i in range(30)])
    b = DEV[name]
    return [(20, b + i) for i in range(15)] + [(40, b + 15 + i) for i in range(15)]


def episodes(seed, T):
    rng = random.Random(E.derive_seed(seed, "load"))
    out, t = [], 0.0
    while True:
        t += rng.expovariate(1.0 / 60.0)
        dur = rng.uniform(10.0, 30.0)
        edge = rng.choice((E1, E2))
        level = rng.uniform(0.15, 0.40)
        if t >= T:
            return out
        out.append({"start": int(t), "end": min(T, int(t + dur)), "edge": edge, "level": level})
        t += dur


def build(scn, period, seed, noise=True):
    """The evidence series of one trajectory."""
    assert seed not in HELD_OUT, "held-out gate"
    traj = E.Trajectory(PERIOD_FAMILY[period], seed, E.World(), amp_override=scn.amp)
    if scn.hover == "crossing":
        traj.mid = scn.crossing()
    rng = random.Random(E.derive_seed(seed, "noise"))
    eps_list = episodes(seed, traj.horizon) if scn.load else []
    ser = []
    for t in range(traj.horizon):
        x = traj.x(t)
        caps = {LOCAL: {"pred": E.Q_LOCAL, "exec": E.Q_LOCAL, "q_comp": E.Q_LOCAL, "b_map": None}}
        for c in (E1, E2):
            bm = scn.b_map(c, x)
            lvl = scn.noise[c] if noise else 0.0
            eps = rng.uniform(-lvl, lvl)
            qn = E.q_net_edge(bm * (1.0 + eps))
            qc = 1.0
            for ep in eps_list:
                if ep["edge"] == c and ep["start"] <= t < ep["end"]:
                    qc = ep["level"]
            caps[c] = {"b_map": bm, "q_net": qn, "q_comp": qc,
                       "pred": min(qn, 1.0), "exec": min(qn, qc)}
        b1, b2 = caps[E1]["b_map"], caps[E2]["b_map"]
        ser.append({"t": t, "x": x, "phase": traj.phase(t), "caps": caps,
                    "B": 1 if abs(b1 - b2) / max(b1, b2, E.EPS_B) < E.B_REL else 0})
    x0 = traj.x(0)
    q0 = {LOCAL: E.Q_LOCAL, E1: E.q_net_edge(scn.b_map(E1, x0)), E2: E.q_net_edge(scn.b_map(E2, x0))}
    start = max(CAPS, key=lambda c: q0[c])
    return {"seed": seed, "period": period, "ser": ser, "start": start, "traj": traj,
            "episodes": eps_list}


def v_full(X, inc, B, tk, pn):
    out = {}
    for o in CAPS:
        if o == inc:
            out[o] = E.clip01(X[o])
        else:
            kb = E.k_base(X[o], tk)
            out[o] = E.clip01(X[o] - kb - pn * B * kb)
    return out


def run(method_cls, tr, p, pn, facts=False):
    """The engine's loop over a scenario series.  With facts=True (full E-DCA)
    the activation sets and one-step counterfactuals are recorded."""
    ser = tr["ser"]
    m = method_cls(p)
    m.start()
    tie_rng = random.Random(E.derive_seed(tr["seed"], "tie"))
    incumbent = tr["start"]
    lock_until = lock_obs_until = -1.0
    windows = {c: [] for c in CAPS}
    exec_q, transfers, auth = [], [], []
    c = collections.Counter()
    transient = True
    a, W, tk = p["alpha_X"], p["W_R"], p["T_K"]
    for t, s in enumerate(ser):
        locked = t < lock_until
        q_in = {}
        for cap in CAPS:
            if t <= lock_obs_until and cap == incumbent:
                q_in[cap] = E.Q_SW
            elif cap == incumbent:
                q_in[cap] = s["caps"][cap]["exec"]
            else:
                q_in[cap] = s["caps"][cap]["pred"]
        prev_w = {cap: list(windows[cap]) for cap in CAPS}
        for cap in CAPS:
            windows[cap] = (windows[cap] + [q_in[cap]])[-W:]
        qbar = {cap: sum(windows[cap]) / len(windows[cap]) for cap in CAPS}
        if isinstance(m, E.GlobalState):
            m.observe(qbar)
        X_prev = dict(m.X)
        m.update_state(qbar)
        supported = [cap for cap in CAPS if q_in[cap] >= E.Q_HARD]
        warm = len(windows[incumbent]) < W
        inc0 = incumbent
        target = incumbent
        if not locked:
            V = m.values(incumbent, qbar, {"B": s["B"]})
            target, ground, *_ = arbitrate(V, supported, incumbent, warm, m.uses_margin, p, tie_rng)
            if target != incumbent:
                transfers.append((t, incumbent, target, ground))
                incumbent = target
                lock_until = lock_obs_until = t + E.DT_LOCK
        exec_q.append(E.Q_SW if t < lock_until else s["caps"][incumbent]["exec"])
        auth.append(incumbent)
        if not facts:
            continue
        X = m.X
        adverse = [cap for cap in CAPS if q_in[cap] < E.Q_HARD and X_prev[cap] >= E.Q_HARD]
        benign = [cap for cap in CAPS if q_in[cap] >= E.Q_HARD and X_prev[cap] < E.Q_HARD]
        transient = transient and bool(adverse or benign)
        c["n"] += 1
        holder_q = E.Q_SW if t < lock_until else q_in.get(incumbent, 0.0) if incumbent == inc0 \
            else E.Q_SW
        c["compliant"] += holder_q >= E.Q_HARD
        if transient:
            c["transient"] += 1
            continue
        c["adverse"] += bool(adverse)
        c["critical"] += inc0 in adverse
        c["benign"] += bool(benign) and not adverse
        div = (E1 in supported and E2 in supported and
               (X[E1] - X[E2]) * (q_in[E1] - q_in[E2]) < 0)
        c["divergence"] += div
        loc = (not (t <= lock_obs_until and inc0 == incumbent and t > 0 and locked)
               and abs(s["caps"][inc0]["exec"] - s["caps"][inc0]["pred"]) > 1e-9
               and q_in[inc0] != E.Q_SW)
        c["exec_ne_pred"] += loc
        if locked:
            continue
        r0 = random.Random(0)
        if adverse:
            c["act_ap"] += 1
            c["s_ap"] += arbitrate(V, list(CAPS), inc0, warm, True, p, r0)[0] != target
        if div:
            c["act_cal"] += 1
            Vp = E.NoPersistence(p).values(inc0, qbar, {"B": s["B"]})
            c["s_cal"] += arbitrate(Vp, supported, inc0, warm, True, p, r0)[0] != target
        if loc:
            c["act_loc"] += 1
            qp = s["caps"][inc0]["pred"]
            w2 = (prev_w[inc0] + [qp])[-W:]
            X2 = dict(X)
            X2[inc0] = E.clip01((1 - a) * X_prev[inc0] + a * sum(w2) / len(w2))
            sup2 = [cap for cap in CAPS if (qp if cap == inc0 else q_in[cap]) >= E.Q_HARD]
            V2 = v_full(X2, inc0, s["B"], tk, pn)
            c["s_loc"] += arbitrate(V2, sup2, inc0, warm, True, p, r0)[0] != target
    rev = sum(1 for i in range(1, len(transfers))
              if transfers[i][0] - transfers[i - 1][0] <= E.REVERSAL_WIN
              and transfers[i][2] == transfers[i - 1][1])
    return {"exec_q": exec_q, "transfers": transfers, "auth": auth, "facts": c,
            "mean": sum(exec_q) / len(exec_q), "switches": len(transfers), "reversals": rev,
            "by_preference": sum(g == "transfer" for *_, g in transfers)}


def clairvoyant(tr):
    ser = tr["ser"]
    T = len(ser)
    NEG = float("-inf")
    V = [dict.fromkeys(CAPS, 0.0) for _ in range(T + 3)]
    ch = [dict.fromkeys(CAPS, None) for _ in range(T)]
    for t in range(T - 1, -1, -1):
        s = ser[t]["caps"]
        for c in CAPS:
            best, arg = NEG, None
            if s[c]["exec"] >= E.Q_HARD:
                best, arg = s[c]["exec"] + V[t + 1][c], c
            for o in CAPS:
                if o == c or s[o]["pred"] < E.Q_HARD:
                    continue
                v = E.Q_SW * min(2, T - t) + V[t + 2][o]
                if v > best + 1e-12:
                    best, arg = v, o
            V[t][c], ch[t][c] = best, arg
    c, t, holder, transfers = tr["start"], 0, [], []
    while t < T:
        o = ch[t][c]
        if o is None:                       # nothing supported: stay (cannot happen with Local)
            holder.append(c)
            t += 1
        elif o != c:
            transfers.append({"t": t, "from": c, "to": o,
                              "forced": ser[t]["caps"][c]["exec"] < E.Q_HARD})
            holder += [o] * min(2, T - t)
            c, t = o, t + 2
        else:
            holder.append(c)
            t += 1
    return {"mean": V[0][tr["start"]] / T, "holder": holder[:T], "transfers": transfers}


def half_width(values, seed=20261129, n=2000):
    rng = random.Random(seed)
    k = len(values)
    meds = sorted(st.median(rng.choices(values, k=k)) for _ in range(n))
    return (meds[int(0.975 * n)] - meds[int(0.025 * n)]) / 2


def resolver_params(base, setting):
    ed = P.params_of(base, setting)
    # baselines keep their own settings, whatever the E-DCA setting: QoE-Max and
    # Fixed Utility as tuned on S-base, the shared global state as specified
    # (window of six boundaries)
    return {E.QoEMax: dict(ed, W_R=5), E.FixedUtility: dict(ed, W_R=4, T_K=5.0),
            E.NoPersistence: ed, E.NoContext: ed, E.FullEDCA: ed,
            E.GlobalState: dict(ed, W_R=base["W_R"])}


def check_family(name, base, setting):
    scn = SCENARIOS[name]
    pn = setting["p_next"]
    prm = resolver_params(base, setting)
    rows = []
    with P.p_next(pn):
        for period, seed in dev_bank(name):
            tr = build(scn, period, seed)
            tr0 = build(scn, period, seed, noise=False)
            cl = clairvoyant(tr)
            r = {"period": period, "seed": seed, "clair": cl, "res": {}}
            for mcls, p in prm.items():
                o = run(mcls, tr, p, pn, facts=mcls is E.FullEDCA)
                o0 = run(mcls, tr0, p, pn)
                o["regret"] = cl["mean"] - o["mean"]
                o["d_auth"] = sum(x != y for x, y in zip(o["auth"], o0["auth"])) / len(o["auth"])
                r["res"][mcls.name] = o
            # criterion 1 quantities
            ser, h = tr["ser"], cl["holder"]
            r["clair_pref"] = sum(not x["forced"] for x in cl["transfers"])
            loaded = held = 0
            for t, s in enumerate(ser):
                for e in (E1, E2):
                    if s["caps"][e]["q_comp"] < 1.0:
                        loaded += 1
                        held += h[t] == e
            r["loaded"], r["loaded_held"] = loaded, held
            dips = left = 0
            for e in (E1, E2):
                for t in range(1, len(ser)):
                    if ser[t]["caps"][e]["exec"] < E.Q_HARD <= ser[t - 1]["caps"][e]["exec"]:
                        if e in h[max(0, t - 5):t]:
                            dips += 1
                            left += h[t - 1] != e
            r["dips"], r["dips_left"] = dips, left
            rows.append(r)
    return rows


def report(name, rows, tag):
    scn = SCENARIOS[name]
    full = [r["res"][E.FullEDCA.name] for r in rows]
    tot = collections.Counter()
    for f in full:
        tot.update(f["facts"])
    L_ = [f"== {name} at {tag}: {len(rows)} development trajectories, "
          f"{tot['n']} boundaries (initial transient {tot['transient']})"]
    L_.append(f"   clairvoyant: mean experience {st.mean(r['clair']['mean'] for r in rows):.4f}; "
              f"preference transfers per trajectory, median "
              f"{st.median(r['clair_pref'] for r in rows)}; forced, median "
              f"{st.median(len(r['clair']['transfers']) - r['clair_pref'] for r in rows)}")
    verdict = {}
    if name == "S-asym":
        v = st.median(r["clair_pref"] for r in rows)
        verdict["1 clairvoyant"] = (v >= 1, f"median preference transfers {v} (need >= 1)")
    if name == "S-load":
        a, b = sum(r["loaded_held"] for r in rows), sum(r["loaded"] for r in rows)
        verdict["1 clairvoyant"] = (b > 0 and a / b <= 0.20,
                                    f"holds a loaded edge on {a}/{b} loaded edge-boundaries "
                                    f"= {100 * a / max(1, b):.1f} % (need <= 20 %)")
    if name == "S-dip":
        a, b = sum(r["dips_left"] for r in rows), sum(r["dips"] for r in rows)
        verdict["1 clairvoyant"] = (b > 0 and a / b >= 0.80,
                                    f"had left before {a}/{b} support losses = "
                                    f"{100 * a / max(1, b):.1f} % (need >= 80 %)")
    key = {"AP": "adverse", "cal": "divergence", "cal+loc": "divergence"}.get(scn.tests, "adverse")
    per = {}
    for period in sorted({r["period"] for r in rows}):
        fs = [r["res"][E.FullEDCA.name]["facts"] for r in rows if r["period"] == period]
        per[period] = sum(f[key] for f in fs) / sum(f["n"] for f in fs)
    ok2 = all(v >= 0.03 for v in per.values())
    txt2 = f"{key} share " + ", ".join(f"{p} s: {100 * v:.1f} %" for p, v in per.items())
    crit = [f["facts"]["critical"] for f in full]
    if name == "S-dip":
        ok2 = ok2 and st.median(crit) >= 5
        txt2 += f"; incumbent-critical adverse per trajectory, median {st.median(crit)} (need >= 5)"
    verdict["2 activation"] = (ok2, txt2 + " (need >= 3 % in each)")
    S = {k: (tot["s_" + k], tot["act_" + k]) for k in ("ap", "cal", "loc")}
    need = {"AP": ("ap",), "cal": ("cal",), "cal+loc": ("cal", "loc")}.get(scn.tests, ())
    ok3 = all(S[k][1] > 0 and S[k][0] / S[k][1] >= 0.05 for k in need)
    verdict["3 sensitivity"] = (ok3, ", ".join(
        f"S_{k} {S[k][0]}/{S[k][1]}" + (f" = {S[k][0] / S[k][1]:.3f}" if S[k][1] else "")
        for k in ("ap", "cal", "loc")) + f" (need >= 0.05 for: {', '.join(need) or 'none'})")
    meds, hws = {}, {}
    for mcls in E.METHODS:
        reg = [r["res"][mcls.name]["regret"] for r in rows]
        meds[mcls.name], hws[mcls.name] = st.median(reg), half_width(reg)
    rng_ = max(meds.values()) - min(meds.values())
    hw = max(hws.values())
    verdict["4 headroom"] = (rng_ >= 2 * hw,
                             f"range of median regret {rng_:.4f}; largest bootstrap half-width "
                             f"{hw:.4f}; twice that {2 * hw:.4f} "
                             f"(full E-DCA's half-width {hws[E.FullEDCA.name]:.4f})")
    for k, (ok, txt) in verdict.items():
        L_.append(f"   criterion {k:<14} {'PASS' if ok else 'FAIL'}   {txt}")
    L_.append(f"   compliance {tot['compliant']}/{tot['n'] }; adverse {tot['adverse']} "
              f"(incumbent-critical {tot['critical']}), benign {tot['benign']}, divergence "
              f"{tot['divergence']}, executed != predicted {tot['exec_ne_pred']}")
    L_.append(f"   {'resolver':<22}{'median regret':>14}{'experience':>12}{'switches':>10}"
              f"{'by pref.':>10}{'med.rev':>9}{'D_auth':>9}")
    for mcls in E.METHODS:
        rs = [r["res"][mcls.name] for r in rows]
        L_.append(f"   {mcls.name:<22}{meds[mcls.name]:>14.4f}{st.mean(x['mean'] for x in rs):>12.4f}"
                  f"{st.mean(x['switches'] for x in rs):>10.2f}"
                  f"{st.mean(x['by_preference'] for x in rs):>10.2f}"
                  f"{st.median(x['reversals'] for x in rs):>9}"
                  f"{st.mean(x['d_auth'] for x in rs):>9.4f}")
    return "\n".join(L_), {k: v[0] for k, v in verdict.items()}


def engine_guard(base):
    """On S-base the loop must reproduce the frozen engine."""
    scn, n = SCENARIOS["S-base"], 0
    for period, seed in dev_bank("S-base"):
        tr = build(scn, period, seed)
        traj = E.Trajectory(PERIOD_FAMILY[period], seed, E.World(),
                            amp_override=base.get("hover_amp"))
        for mcls in E.METHODS:
            ref = E.run_trial(mcls, traj, base)
            mine = run(mcls, tr, base, E.P_NEXT)
            if ([x[:3] for x in ref["transfers"]] != [x[:3] for x in mine["transfers"]]
                    or ref["exec_q"] != mine["exec_q"]):
                raise SystemExit(f"scenario loop diverges from the engine: {mcls.name} {seed}")
            n += 1
    return n


def main():
    base = P.base_params()
    n = engine_guard(base)
    settings = {"3 % setting (window 2 s, half-life 6.7 s, margin 0.028, T_K 6.9 s, p_next 0.26)":
                {"T_R": 2, "half_life": 6.7, "eps_sw": 0.028, "T_K": 6.9, "p_next": 0.26},
                "frozen_candidate_v1": P.frozen_setting(base)}
    out = [f"engine guard: {n}/{n} S-base runs reproduce the frozen engine "
           f"(transfers and delivered experience, six resolvers)", ""]
    summary = {}
    for tag, s in settings.items():
        for name in ("S-dip", "S-load", "S-asym", "S-base"):
            rows = check_family(name, base, s)
            text, v = report(name, rows, tag)
            out += [text, ""]
            summary[f"{name} | {tag}"] = v
    text = "\n".join(out)
    Path("../results/scenario_criteria_round1.txt").write_text(text + "\n")
    json.dump(summary, open("../results/scenario_criteria_round1.json", "w"), indent=1)
    print(text)


if __name__ == "__main__":
    main()

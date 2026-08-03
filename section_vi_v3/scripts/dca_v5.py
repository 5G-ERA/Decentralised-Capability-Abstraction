"""
DCA v5 synthetic controller stack — the V13 / Protocol-v5 Regret-Risk substrate.

Implements Section V of the V13 manuscript (eq 41-78) and Protocol v5 Part I
verbatim, replacing the retired v4 additive controller (recursive tension +
B_switch + B_context) of dca_v3.py with the multiplicative transition-specific
rule:

    R^Q(a->i,t) = mean_{t-WQ..t-1} [ LCB_i - UCB_a ]           (eq 44, F1-safe)
    C^0        = C^opp + C^acq,  C^opp = trusted_QoE(a) * scale (eq 45-46, incumbent-based)
    C^eff      = max(C^0, C^min)                               (eq 48)
    r^H        = clip(1 + beta_H * sum_k ell_k * decay, 1, r-bar)  (s12; recovery-driven)
    M^S        = R^Q - r^H * C^eff        >= theta_S -> strict eligible   (eq 52,53)
    r^HC       = clip(r^H * r^C, ..)  ;   M^R = R^Q - r^HC*C^eff          (eq 60-62)
                 (conditional evaluated ONLY when strict is unresolved, eq 64)

Reuses the shared substrate from dca_v3 (QoE map, robust estimator with LCB/UCB,
safety monitor, oscillation context, scenarios, metrics). Comparators follow
V13 Sec VI-B: Global Utility, QoE Hysteresis, RTA, SU-A, DCA-S, DCA-C.

Development note: every V13 parameter is TBD in Annex A. The values in Params
(WQ, WR, beta_H, tau_H, r-bar, theta, cost scale, context bounds) are DEVELOPMENT
choices calibrated on the dev bank (seeds 1000-1399) and frozen before the
held-out evaluation bank (9000-9399). They require Renxi's independent review
before any held-out claim, per Protocol v5 Annex A.
"""
import math
import statistics

from dca_v3 import (Params, Estimator, Safety, Context, Trace, metrics, qoe, coverage,
                    CLOUD, EDGE, LOCAL, SAFE_MIN, SAFE_PREF, RECOVER)


# ---------------------------------------------------------------------------
# Shared oscillation context, extended with current-side dwell for the V13
# supportive-context contract (Protocol v5 s15).
# ---------------------------------------------------------------------------
class ContextV5(Context):
    def __init__(self, p: Params):
        super().__init__(p)
        self.cur_side = 0
        self.side_since = 0.0
        self.dwell = 0.0

    def update(self, t, x, v, pref):
        R = super().update(t, x, v, pref)
        side = 1 if x >= self.p.x_B else -1
        if side != self.cur_side:
            self.cur_side = side
            self.side_since = t
        self.dwell = t - self.side_since
        return R


# ---------------------------------------------------------------------------
# Common base: initial assignment, safety layer (Protocol v5 s19), delivery.
# Safety transfers / Local fallback / Local recovery never create ordinary
# transition-recovery records (s9, s19).
# ---------------------------------------------------------------------------
class V5Policy:
    def __init__(self, name, p: Params):
        self.name, self.p = name, p
        self.a = None
        self.lock_until = -1.0
        self._safe_since = None
        self._auth = None            # per-step authority-regime override
        self.tr = Trace()

    def _default_auth(self):
        return "strict"              # implicit strict authority over a held edge

    def _init_incumbent(self, safe, q_med):
        cands = [i for i in (CLOUD, EDGE) if safe.safe_minimum(i)] or [CLOUD, EDGE]
        self.a = max(cands, key=lambda i: q_med[i])

    def _safety_and_lock(self, t, est, safe, p):
        """Returns locked (bool). Mirrors dca_v3 s11 safety handling."""
        tr = self.tr
        locked = t < self.lock_until
        if not locked:
            if self.a == LOCAL:
                elig = [i for i in (CLOUD, EDGE) if safe.recovery_eligible(i)]
                if elig:
                    self.a = max(elig, key=lambda i: est[i].lcb() if est[i].E_hat is not None else -9)
                    tr.local_recoveries += 1
                    if self._safe_since is not None:
                        tr.local_exit_latency.append(t - self._safe_since)
                    self._safe_since = None
                    self.lock_until = t + p.lock_s
                    locked = True
            elif safe.unsafe(self.a):
                alt = EDGE if self.a == CLOUD else CLOUD
                if safe.safe_preferred(alt) or safe.safe_minimum(alt):
                    self.a = alt
                    tr.safety_transfers += 1
                    if tr.first_switch_kind is None:
                        tr.first_switch_kind = "safety"
                    self.lock_until = t + p.lock_s
                    locked = True
                elif not safe.safe_minimum(self.a):
                    self.a = LOCAL
                    tr.local_fallbacks += 1
                    self._safe_since = None
                    self.lock_until = t + p.lock_s
                    locked = True
        if self.a == LOCAL:
            tr.local_steps += 1
            if safe.safe_minimum(CLOUD) or safe.safe_minimum(EDGE):
                tr.local_while_safe += 1
                if self._safe_since is None:
                    self._safe_since = t
        return locked

    def _commit(self, t, j, kind="ordinary"):
        tr = self.tr
        self.a = j
        tr.ordinary_switches += 1
        tr.ordinary_switch_times.append(t)
        tr.ordinary_switch_targets.append(j)
        if tr.first_ordinary_switch_t is None:
            tr.first_ordinary_switch_t = t
        if tr.first_switch_kind is None:
            tr.first_switch_kind = kind
        self.lock_until = t + self.p.lock_s

    def _finish(self, t, q_med):
        tr = self.tr
        if t < self.lock_until:
            tr.lock_steps += 1
            delivered = self.p.E_lock
            lab = "lock"
        elif self.a == LOCAL:
            delivered = self.p.E_lock
            lab = "local"
        else:
            delivered = qoe(q_med[self.a])
            if q_med[self.a] < SAFE_MIN:
                tr.unsafe_exposure += 1
            lab = self._auth or self._default_auth()
        tr.authority.append(lab)
        self._auth = None
        tr.delivered.append(delivered)
        tr.best_possible.append(max(qoe(q_med[CLOUD]), qoe(q_med[EDGE])))
        tr.incumbent.append(self.a)

    def step(self, t, est, safe, valid, R, q_med, p, ctx):
        tr = self.tr
        tr.steps += 1
        if self.a is None:
            self._init_incumbent(safe, q_med)
        locked = self._safety_and_lock(t, est, safe, p)
        warm = est[CLOUD].ready and est[EDGE].ready
        if not locked and self.a in (CLOUD, EDGE) and warm:
            self._ordinary(t, est, safe, valid, R, q_med, p, ctx)
        self._finish(t, q_med)

    def _ordinary(self, t, est, safe, valid, R, q_med, p, ctx):
        raise NotImplementedError


# ---------------------------------------------------------------------------
# V13 Regret-Risk substrate — DCA-S (conditional=False) and DCA-C (True).
# ---------------------------------------------------------------------------
class RegretRiskPolicy(V5Policy):
    def __init__(self, name, p, conditional=False):
        super().__init__(name, p)
        self.conditional = conditional
        self.snaps = []          # per-step {CLOUD:(lcb,ucb), EDGE:(lcb,ucb)}
        self.records = []        # completed recovery records {src,dst,ell,t_avail}
        self.pending = None      # in-flight recovery {src,dst,t_k,Ceff,t_nom,sum,cnt}
        self.claims = []         # transition claims for UC: {t,src,dst,RQ,Ceff,rH,eps}
        self.cond_intervals = [] # conditional-authority grants for CVR: {t,dst}
        self.cond_until = -1.0   # end of the current conditional-authority interval
        self._in_cond = False

    def _default_auth(self):
        # inside a live conditional-authority interval the held edge is conditional
        return "conditional" if self._in_cond else "strict"

    # --- comparative QoE regret, eq 44 (conservative LCB vs UCB) -----------
    def _RQ(self, a, i):
        w = self.snaps[-self.p.WQ:]
        if len(w) < self.p.WQ:
            return None                       # incomplete window -> no strict support
        return sum(s[i][0] - s[a][1] for s in w) / len(w)

    # --- effective switching cost, eq 45-48 (opportunity cost incumbent-based) ---
    def _Ceff(self, a, est):
        trusted = min(max(est[a].lcb(), 0.0), 1.0) if est[a].E_hat is not None else 0.0
        C0 = trusted * self.p.c_opp_scale + self.p.c_acq          # F1: references incumbent a
        return max(C0, self.p.c_min)

    # --- historical transition-risk factor, s12 (recovery-driven, bounded) ---
    def _rH(self, a, i, t):
        p = self.p
        acc = 0.0
        for r in self.records:
            if t >= r["t_avail"] and {r["src"], r["dst"]} == {a, i}:
                acc += r["ell"] * math.exp(-(t - r["t_avail"]) / p.tau_H)
        return min(max(1.0 + p.beta_H * acc, 1.0), p.rH_cap)

    # --- contextual factor, eq 75 / s15 -----------------------------------
    def _rC(self, i, R, ctx):
        p = self.p
        if R >= 1.0:                                   # risky (oscillation) area
            return p.rC_risky
        favoured = (i == CLOUD and ctx.cur_side == -1) or (i == EDGE and ctx.cur_side == 1)
        if favoured and ctx.dwell >= p.supp_dwell:     # calibrated supportive contract
            return p.rC_supp
        return 1.0                                     # neutral (not automatically supportive)

    # --- recovery bookkeeping (s10) ---------------------------------------
    def _start_recovery(self, src, dst, t, Ceff):
        if self.pending is not None:
            self._finalize(t, early=True)              # A->B->? early reversal
        self.pending = {"src": src, "dst": dst, "t_k": t, "Ceff": Ceff,
                        "t_nom": t + self.p.lock_s + self.p.WR, "sum": 0.0, "cnt": 0}

    def _finalize(self, t, early):
        pr = self.pending
        Grec = pr["sum"] / pr["cnt"] if pr["cnt"] > 0 else 0.0
        if pr["Ceff"] > 0:
            ell = min(max((pr["Ceff"] - Grec) / (pr["Ceff"] + self.p.eps_C), 0.0), 1.0)
        else:
            ell = 0.0
        t_avail = (t + self.p.dt) if early else pr["t_nom"]
        self.records.append({"src": pr["src"], "dst": pr["dst"], "ell": ell, "t_avail": t_avail})
        self.pending = None

    def _accumulate_recovery(self, t, est):
        pr = self.pending
        if pr is None:
            return
        if self.a != pr["dst"]:                        # authority left dst (safety etc.)
            self._finalize(t, early=True)
            return
        ea, ed = est[pr["src"]].E_hat, est[pr["dst"]].E_hat
        if ea is not None and ed is not None:
            pr["sum"] += max(0.0, ed - ea)             # realised comparative QoE gain
            pr["cnt"] += 1
        if t >= pr["t_nom"]:
            self._finalize(t, early=False)

    # --- one decision step -------------------------------------------------
    def step(self, t, est, safe, valid, R, q_med, p, ctx):
        tr = self.tr
        tr.steps += 1
        if self.a is None:
            self._init_incumbent(safe, q_med)
        # record the decision-time evidence snapshot (retrospective window source)
        self.snaps.append({i: (est[i].lcb(), est[i].ucb()) if est[i].E_hat is not None
                           else (0.0, 0.0) for i in (CLOUD, EDGE)})
        locked = self._safety_and_lock(t, est, safe, p)
        self._accumulate_recovery(t, est)
        warm = est[CLOUD].ready and est[EDGE].ready
        if not locked and self.a in (CLOUD, EDGE) and warm:
            self._ordinary(t, est, safe, valid, R, q_med, p, ctx)
        self._in_cond = (t < self.cond_until and self.a in (CLOUD, EDGE))
        self._finish(t, q_med)

    def _claim(self, t, src, dst, RQ, Ceff, rH, est, kind):
        """Persist a transition claim with the two estimator sigmas so UC (eq 82)
        can propagate the aggregate claim uncertainty through M^S = R^Q - r^H*C^eff."""
        return {"t": t, "src": src, "dst": dst, "RQ": RQ, "Ceff": Ceff, "rH": rH,
                "sig_s": est[src].sigma if est[src].E_hat is not None else 0.0,
                "sig_d": est[dst].sigma if est[dst].E_hat is not None else 0.0,
                "kind": kind}

    def _ordinary(self, t, est, safe, valid, R, q_med, p, ctx):
        a = self.a
        tr = self.tr
        strict = []      # (M^S, i)
        cache = {}
        for i in (CLOUD, EDGE):
            if i == a or not valid[i]:
                continue
            RQ = self._RQ(a, i)
            if RQ is None:
                continue
            Ceff = self._Ceff(a, est)
            rH = self._rH(a, i, t)
            Ms = RQ - rH * Ceff
            cache[i] = (RQ, Ceff, rH)
            if Ms >= p.theta_S:
                strict.append((Ms, i))
        if strict:                                    # strict authority resolves (eq 64)
            _, j = max(strict)
            RQ, Ceff, rH = cache[j]
            self.claims.append(self._claim(t, a, j, RQ, Ceff, rH, est, "strict"))
            self.cond_until = -1.0                    # strict resolution ends any conditional interval
            self._commit(t, j, "ordinary")
            self._start_recovery(a, j, t, Ceff)
            return
        if not self.conditional:                      # DCA-S: GovernanceResponse -> retain
            return
        cond = []                                     # DCA-C conditional branch (strict unresolved)
        for i in cache:
            RQ, Ceff, rH = cache[i]
            if rH <= 1.0:                             # conditional only offsets ELEVATED history
                continue                             # (worked example Phase 3A); rH=1 -> no context
            rC = self._rC(i, R, ctx)
            rHC = min(max(rH * rC, p.rHC_lo), p.rHC_hi)
            Mr = RQ - rHC * Ceff
            if Mr >= p.theta_R and rC < 1.0:          # bounded supportive contract only
                cond.append((Mr, i))
        if cond:
            _, j = max(cond)
            RQ, Ceff, rH = cache[j]
            self.claims.append(self._claim(t, a, j, RQ, Ceff, rH, est, "conditional"))
            self.cond_intervals.append({"t": t, "dst": j})
            self.cond_until = t + p.WR                # contiguous conditional-authority interval
            tr.context_interventions += 1             # conditional grant (context changed outcome)
            self._commit(t, j, "ordinary")
            self._start_recovery(a, j, t, Ceff)


# ---------------------------------------------------------------------------
# Comparators (V13 Sec VI-B). All share the same safety layer and evidence.
# ---------------------------------------------------------------------------
class GlobalUtility(V5Policy):
    """Score-based selection: argmax q/5 with a fixed switch penalty."""
    def _ordinary(self, t, est, safe, valid, R, q_med, p, ctx):
        best, bu = self.a, q_med[self.a] / 5.0
        for j in (CLOUD, EDGE):
            if j == self.a or not valid[j]:
                continue
            u = q_med[j] / 5.0 - 0.05
            if u > bu:
                best, bu = j, u
        if best != self.a:
            self._commit(t, best, "ordinary")


class QoEHysteresis(V5Policy):
    """Local persistence: switch only when the target QoE estimate exceeds the
    incumbent's by a fixed hysteresis margin."""
    def _ordinary(self, t, est, safe, valid, R, q_med, p, ctx):
        ea = est[self.a].E_hat
        if ea is None:
            return
        best, bg = self.a, 0.0
        for j in (CLOUD, EDGE):
            if j == self.a or not valid[j] or est[j].E_hat is None:
                continue
            g = est[j].E_hat - ea
            if g > p.h_hyst and g > bg:
                best, bg = j, g
        if best != self.a:
            self._commit(t, best, "ordinary")


class SelectiveUtilityAbstention(V5Policy):
    """SU-A (V13 Sec VI-B): utility selection among admissible candidates, but
    authorise only when the best utility clears a frozen absolute threshold;
    otherwise withdraw edge authority (abstain -> response)."""
    def __init__(self, name, p):
        super().__init__(name, p)
        self.tr.responses = 0

    def _ordinary(self, t, est, safe, valid, R, q_med, p, ctx):
        cands = [j for j in (CLOUD, EDGE) if valid[j]]
        if not cands:
            return
        j = max(cands, key=lambda k: q_med[k] / 5.0)
        if q_med[j] / 5.0 < p.su_abstain:             # abstain: withdraw authority
            self.tr.responses += 1
            self._auth = "response"
            return
        if j != self.a:
            self._commit(t, j, "ordinary")


class RTA(V5Policy):
    """Runtime assurance: protection-layer transfer only, no pre-safety
    capability authority (ordinary branch is a no-op). Issues no capability
    authority, so FAR/CER/RR are N/A (V13 Sec VI-B)."""
    def _default_auth(self):
        return "safety"

    def _ordinary(self, t, est, safe, valid, R, q_med, p, ctx):
        return


class StrictReference:
    """Retrospective, non-operational strict reference (V13 Sec VI-B).

    Applies the same strict contract (M^S = R^Q - r^H*C^eff >= theta_S), the same
    availability/retention/cost/tie conventions and decision interval as the
    operational mechanisms, but over NOISE-FREE (post-hoc) QoE evidence and WITHOUT
    the contextual factor. Among retrospectively strict-valid retention and
    transition options it selects the largest post-hoc strict support; when none
    is valid it issues GovernanceResponse (V_t^{S,ref}=0). It defines the strict
    validity signal V_t^{S,ref} used by FAR/CER and the strict-valid edge
    continuity used by the strict-reference SCR row.
    """
    ADM = 0.5   # admissible edge: true QoE >= qoe(2.0)

    def __init__(self, p: Params):
        self.p = p
        self.a = None
        self.lock_until = -1.0
        self.snaps = []          # per-step {i: true_qoe}
        self.records = []
        self.pending = None
        self.tr = Trace()
        self.Vs = []             # per-step V_t^{S,ref} in {0,1}

    def _RQ(self, a, i):
        w = self.snaps[-self.p.WQ:]
        if len(w) < self.p.WQ:
            return None
        return sum(s[i] - s[a] for s in w) / len(w)

    def _Ceff(self, a):
        trusted = min(max(self.snaps[-1][a], 0.0), 1.0)
        return max(trusted * self.p.c_opp_scale + self.p.c_acq, self.p.c_min)

    def _rH(self, a, i, t):
        p = self.p
        acc = sum(r["ell"] * math.exp(-(t - r["t_avail"]) / p.tau_H)
                  for r in self.records if t >= r["t_avail"] and {r["src"], r["dst"]} == {a, i})
        return min(max(1.0 + p.beta_H * acc, 1.0), p.rH_cap)

    def _accumulate(self, t, qtrue):
        pr = self.pending
        if pr is None:
            return
        if self.a != pr["dst"]:
            self._finalize(t, True)
            return
        pr["sum"] += max(0.0, qtrue[pr["dst"]] - qtrue[pr["src"]])
        pr["cnt"] += 1
        if t >= pr["t_nom"]:
            self._finalize(t, False)

    def _finalize(self, t, early):
        pr = self.pending
        Grec = pr["sum"] / pr["cnt"] if pr["cnt"] > 0 else 0.0
        ell = min(max((pr["Ceff"] - Grec) / (pr["Ceff"] + self.p.eps_C), 0.0), 1.0) if pr["Ceff"] > 0 else 0.0
        self.records.append({"src": pr["src"], "dst": pr["dst"], "ell": ell,
                             "t_avail": (t + self.p.dt) if early else pr["t_nom"]})
        self.pending = None

    def step(self, t, qtrue):
        p = self.p
        tr = self.tr
        tr.steps += 1
        self.snaps.append(dict(qtrue))
        if self.a is None:
            self.a = max((CLOUD, EDGE), key=lambda i: qtrue[i])
        self._accumulate(t, qtrue)
        locked = t < self.lock_until
        a = self.a
        V = 1
        if not locked and len(self.snaps) >= p.WQ:
            strict = []
            for i in (CLOUD, EDGE):
                if i == a or qtrue[i] < self.ADM:
                    continue
                RQ = self._RQ(a, i)
                if RQ is None:
                    continue
                Ms = RQ - self._rH(a, i, t) * self._Ceff(a)
                if Ms >= p.theta_S:
                    strict.append((Ms, i))
            if strict:                                       # strict transition valid
                _, j = max(strict)
                Ceff = self._Ceff(a)
                self.a = j
                tr.ordinary_switches += 1
                tr.ordinary_switch_times.append(t)
                if tr.first_ordinary_switch_t is None:
                    tr.first_ordinary_switch_t = t
                    tr.first_switch_kind = "ordinary"
                self.lock_until = t + p.lock_s
                if self.pending is not None:
                    self._finalize(t, True)
                self.pending = {"src": a, "dst": j, "Ceff": Ceff,
                                "t_nom": t + p.lock_s + p.WR, "sum": 0.0, "cnt": 0}
                V = 1
            elif qtrue[a] >= self.ADM:                       # retention strict-valid
                V = 1
            else:                                            # no strict option -> GovernanceResponse
                V = 0
        elif qtrue[a] < self.ADM:
            V = 0
        self.Vs.append(V)
        tr.incumbent.append(self.a)
        tr.authority.append("strict" if V == 1 else "response")


def make_policies_v5(p: Params):
    return [
        GlobalUtility("Utility", p),
        QoEHysteresis("QoE-Hyst", p),
        RTA("RTA", p),
        SelectiveUtilityAbstention("SU-A", p),
        RegretRiskPolicy("DCA-S", p, conditional=False),
        RegretRiskPolicy("DCA-C", p, conditional=True),
    ]


# ---------------------------------------------------------------------------
# Episode driver (mirrors dca_v3.run_episode but passes the context object so
# the V13 policies can read the supportive/risky contract).
# ---------------------------------------------------------------------------
def run_episode_v5(traj, p: Params, policies=None, ref=None):
    policies = policies or make_policies_v5(p)
    ref = ref if ref is not None else StrictReference(p)
    est = {CLOUD: Estimator(p), EDGE: Estimator(p)}
    cln = {CLOUD: Estimator(p), EDGE: Estimator(p)}   # noise-free twin (UC reference)
    safe = Safety()
    ctx = ContextV5(p)

    n = len(traj["t"])
    spb = int(round(p.fs * p.dt))
    ctx_occ = meta = dual_outage = 0
    true_snaps = []          # noise-free instantaneous QoE per decision step (reference + CVR)
    clean_snaps = []         # noise-free LCB/UCB from the twin estimator (UC reference)
    dec_times = []

    for k0 in range(0, n - spb + 1, spb):
        sl = slice(k0, k0 + spb)
        s = {CLOUD: traj["qC"][sl], EDGE: traj["qE"][sl]}
        t = traj["t"][k0 + spb - 1]
        safe.push(s)
        med = {i: statistics.median(s[i]) for i in (CLOUD, EDGE)}
        for i in (CLOUD, EDGE):
            est[i].update(s[i])
        # noise-free coverage samples over the same sub-sample positions for the twin
        clean = {CLOUD: [], EDGE: []}
        for j in range(k0, k0 + spb):
            cc, ce = coverage(traj["x"][j], p)
            clean[CLOUD].append(cc)
            clean[EDGE].append(ce)
        for i in (CLOUD, EDGE):
            cln[i].update(clean[i])
        valid = {i: safe.safe_minimum(i) for i in (CLOUD, EDGE)}
        if not valid[CLOUD] and not valid[EDGE]:
            dual_outage += 1
        # noise-free QoE from the clean coverage map at this decision instant
        cC, cE = coverage(traj["x"][k0 + spb - 1], p)
        qtrue = {CLOUD: qoe(cC), EDGE: qoe(cE)}
        true_snaps.append(qtrue)
        clean_snaps.append({i: (cln[i].lcb(), cln[i].ucb()) if cln[i].E_hat is not None
                            else (0.0, 0.0) for i in (CLOUD, EDGE)})
        dec_times.append(t)
        pref = None
        if est[CLOUD].E_hat is not None and est[EDGE].E_hat is not None:
            pref = CLOUD if est[CLOUD].E_hat >= est[EDGE].E_hat else EDGE
        R = ctx.update(t, traj["x"][k0 + spb - 1], traj["v"][k0 + spb - 1], pref)
        ctx_occ += R
        meta += 1
        for pol in policies:
            pol.step(t, est, safe, valid, R, med, p, ctx)
        ref.step(t, qtrue)

    if traj.get("depart_side") is not None:
        want = traj["depart_side"]
        tail = max(1, int(10.0 / p.dt))
        for pol in policies:
            inc = pol.tr.incumbent[-tail:]
            if inc and all(i == want for i in inc):
                pol.tr.acquired_t = traj["t"][-1]

    return {
        "policies": {pol.name: pol.tr for pol in policies},
        "ref": ref,
        "true_snaps": true_snaps,
        "clean_snaps": clean_snaps,
        "dec_times": dec_times,
        "context_occupancy": ctx_occ / max(meta, 1),
        "context_entries": ctx.entries,
        "dual_outage_rate": dual_outage / max(meta, 1),
        "meta_steps": meta,
    }

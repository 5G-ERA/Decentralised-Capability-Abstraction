"""
DCA v3 synthetic controller stack — Monte Carlo simulator.

Implements the "Revised Joint Experiment, Data Management, and Reproducibility
Protocol" (14 July 2026), sections 3-14 verbatim. Pure Python: no ROS, no
Gazebo, no network. Synthetic path only (10 Hz observation / 2 Hz decision);
archived 5 Hz replay is a separate entry point.

Fairness (protocol s16): every method shares signals, estimates, uncertainty,
validity, tension arithmetic, transition cost, lock, safety, warm-up and reset.
Only the debt terms differ.
"""
import math
import statistics
from dataclasses import dataclass, field

# ----------------------------------------------------------------------------
# Development constants. Protocol s4/s5/s16 values, plus DEV_* assumptions that
# the protocol leaves open. Everything here is calibrated on the development
# bank and frozen before evaluation.
# ----------------------------------------------------------------------------

@dataclass
class Params:
    # s4.2 estimator
    alpha_E: float = 0.30
    alpha_sigma: float = 0.15
    kappa: float = 0.50
    # s5 tension
    nu: float = 0.10                 # discharge, QoE/s
    dt: float = 0.5                  # meta-decision interval, s
    # s7 transition cost
    E_lock: float = 0.25
    d_switch: float = 2.0
    lock_s: float = 2.0
    # --- proposed s7 repairs (see PROTOCOL_REVIEW_v3) -----------------------
    # subject of L: the protocol writes the TARGET's trusted QoE, but the
    # opportunity cost of a 2 s lock is the INCUMBENT's foregone experience.
    L_subject: str = "target"        # "target" (as written) | "incumbent"
    # eta: decouples the decision threshold from the full physical transition
    # loss. eta = 1.0 reproduces the protocol exactly.
    eta: float = 1.0
    # s8 debts (calibration ranges in s16)
    b_s: float = 0.30
    tau_s: float = 10.0
    b_c: float = 0.30
    # s12 coverage map
    map_a: float = 3.5
    map_b: float = 1.7
    map_scale: float = 0.35
    # --- DEV_* : not fixed by the protocol; chosen here, calibrated, flagged ---
    sigma_q: float = 0.20            # DEV: perceived-QoS disturbance sd, MB/s
    w_B: float = 0.45                # DEV: broad-boundary half-width, m
    x_B: float = 0.0                 # boundary centre (map is symmetric)
    fs: float = 10.0                 # observation rate, Hz
    warm_min_batches: int = 2        # DEV: batches before an estimate is "initialised"
    # ------------------------------------------------------------------------
    # V13 / Protocol v5 Regret-Risk substrate (Sec V, eq 41-78). Additive to the
    # v3 fields so the v4-additive engine is untouched; consumed only by dca_v5.
    # All TBD in Annex A -> calibrated on the dev bank, frozen before eval.
    # ------------------------------------------------------------------------
    WQ: int = 6           # eq 44 comparative-QoE-regret window (decision steps)
    WR: float = 4.0       # protocol s10 switch-recovery window, s
    tau_H: float = 12.0   # s12 historical-risk decay, s
    beta_H: float = 0.9   # s12 historical-risk gain
    rH_cap: float = 2.5   # s12 r^H upper bound (r-bar^H)
    theta_S: float = 0.0  # eq 53 strict threshold (worked example uses 0)
    theta_R: float = 0.0  # eq 63 conditional threshold
    c_opp_scale: float = 0.5   # eq 46 maps trusted_QoE(incumbent) x lock -> QoE scale
    c_acq: float = 0.05        # eq 47 acquisition cost (activation/warm-up)
    c_min: float = 0.0         # eq 48 characterised minimum acquisition burden
    rC_risky: float = 1.4      # eq 75 risky context factor (>1, suppresses)
    rC_supp: float = 0.7       # eq 75 supportive context factor (<1, bounded relax)
    rHC_lo: float = 0.5        # eq 60 composite lower clip
    rHC_hi: float = 3.0        # eq 60 composite upper clip
    supp_dwell: float = 4.0    # supportive-context dwell requirement, s
    h_hyst: float = 0.06       # QoE-hysteresis baseline margin (QoE units)
    su_abstain: float = 0.55   # SU-A utility abstention threshold (q/5 scale)
    eps_C: float = 1e-3        # s10 severity denominator guard


SAFE_MIN = 2.0
SAFE_PREF = 2.2
RECOVER = 2.4
CLOUD, EDGE, LOCAL = 0, 1, 2
NAMES = {CLOUD: "Cloud", EDGE: "Edge", LOCAL: "Local"}


# ----------------------------------------------------------------------------
# s3 continuous QoE, s12 complementary coverage map
# ----------------------------------------------------------------------------

def qoe(q):
    """E(q): 0 below 2; 0.5+(q-2)/6 on [2,5); 1 at or above 5."""
    if q < 2.0:
        return 0.0
    if q >= 5.0:
        return 1.0
    return 0.5 + (q - 2.0) / 6.0


def coverage(x, p: Params):
    """q_C(x) + q_E(x) = 7 by construction."""
    t = math.tanh((x - p.x_B) / p.map_scale)
    return p.map_a - p.map_b * t, p.map_a + p.map_b * t


# ----------------------------------------------------------------------------
# s4.2 provider-specific expectation and uncertainty (shared substrate)
# ----------------------------------------------------------------------------

class Estimator:
    def __init__(self, p: Params):
        self.p = p
        self.E_hat = None
        self.var = None
        self.batches = 0

    def update(self, samples):
        """5 raw QoS samples -> QoE-domain median/MAD -> recursive estimate."""
        p = self.p
        es = [qoe(q) for q in samples]              # s4.1: convert THEN aggregate
        med = statistics.median(es)
        mad = 1.4826 * statistics.median([abs(e - med) for e in es])
        if self.E_hat is None:
            self.E_hat, self.var = med, max(mad, 1e-3) ** 2
        else:
            innov = med - self.E_hat
            self.E_hat += p.alpha_E * innov
            self.var = (1 - p.alpha_sigma) * self.var + p.alpha_sigma * (innov ** 2 + mad ** 2)
        self.batches += 1
        return med

    @property
    def ready(self):
        return self.batches >= self.p.warm_min_batches

    @property
    def sigma(self):
        return math.sqrt(max(self.var, 0.0))

    def lcb(self):
        return self.E_hat - self.p.kappa * self.sigma

    def ucb(self):
        return self.E_hat + self.p.kappa * self.sigma


# ----------------------------------------------------------------------------
# s11 safety monitor — runs at the observation rate, shared by every method
# ----------------------------------------------------------------------------

class Safety:
    """Rolling raw-QoS history per provider; the veto/eligibility predicates."""

    def __init__(self):
        self.hist = {CLOUD: [], EDGE: []}

    def push(self, samples):
        for i in (CLOUD, EDGE):
            self.hist[i].extend(samples[i])
            self.hist[i] = self.hist[i][-10:]

    def unsafe(self, i):                       # s11.1: >=2 of latest 3 below 2.0
        h = self.hist[i][-3:]
        return len(h) == 3 and sum(1 for q in h if q < SAFE_MIN) >= 2

    def safe_minimum(self, i):                 # s11.2: >=4 of latest 5 at/above 2.0
        h = self.hist[i][-5:]
        return len(h) == 5 and sum(1 for q in h if q >= SAFE_MIN) >= 4

    def safe_preferred(self, i):               # s11.2: >=4 of latest 5 at/above 2.2
        h = self.hist[i][-5:]
        return len(h) == 5 and sum(1 for q in h if q >= SAFE_PREF) >= 4

    def recovery_eligible(self, i):            # s11.4: >=8 of latest 10 at/above 2.4
        h = self.hist[i][-10:]
        return len(h) == 10 and sum(1 for q in h if q >= RECOVER) >= 8


# ----------------------------------------------------------------------------
# Policies. Ordinary rule: T_j > L_j^switch + B^switch + B^context, with the
# debt terms zeroed out per method (s8).
# ----------------------------------------------------------------------------

@dataclass
class Trace:
    delivered: list = field(default_factory=list)     # QoE per meta-step
    best_possible: list = field(default_factory=list)  # retrospective reference
    incumbent: list = field(default_factory=list)
    ordinary_switches: int = 0
    safety_transfers: int = 0
    local_fallbacks: int = 0
    local_recoveries: int = 0
    lock_steps: int = 0
    local_steps: int = 0
    steps: int = 0
    context_interventions: int = 0
    ordinary_switch_times: list = field(default_factory=list)
    ordinary_switch_targets: list = field(default_factory=list)
    local_while_safe: int = 0            # s11.3 invariant: must be exactly 0
    authority: list = field(default_factory=list)   # V13: per-step regime label
    local_exit_latency: list = field(default_factory=list)   # s, per fallback
    invalid_target_selected: int = 0     # a *selection* of an invalid target
    unsafe_residency: int = 0            # steps on a candidate below min-safe
    unsafe_exposure: int = 0
    first_ordinary_switch_t: float = None
    first_switch_kind: str = None        # "ordinary" | "safety" — H1 needs ordinary
    acquired_t: float = None


class Policy:
    """use_bs / use_bc select QoE (F,F), DCA-S (T,F), DCA-C (T,T)."""

    def __init__(self, name, p: Params, use_bs=False, use_bc=False, ordinary=True):
        self.name, self.p = name, p
        self.use_bs, self.use_bc, self.ordinary = use_bs, use_bc, ordinary
        self.a = None                    # incumbent
        self.T = {CLOUD: 0.0, EDGE: 0.0}  # s5: independent tension per target
        self.switch_times = []           # ordinary switches only (s8.2)
        self.lock_until = -1.0
        self._safe_since = None          # when a min-safe remote first existed while in Local
        self.tr = Trace()

    # --- debts -------------------------------------------------------------
    def B_switch(self, t):
        if not self.use_bs:
            return 0.0
        p = self.p
        return sum(p.b_s * math.exp(-(t - tk) / p.tau_s) for tk in self.switch_times)

    def B_context(self, R):
        return self.p.b_c * R if self.use_bc else 0.0

    def L_switch(self, lcb_j, lcb_a=None):
        p = self.p
        src = lcb_j if (p.L_subject == "target" or lcb_a is None) else lcb_a
        trusted = min(max(src, 0.0), 1.0)
        return p.eta * max(0.0, (trusted - p.E_lock) * p.d_switch)

    # --- one 2 Hz meta-step ------------------------------------------------
    def step(self, t, est, safe, valid, R, q_med, p: Params):
        tr = self.tr
        tr.steps += 1
        locked = t < self.lock_until

        # --- initial assignment: free, safe, no lock (s13) ---
        if self.a is None:
            cands = [i for i in (CLOUD, EDGE) if safe.safe_minimum(i)] or [CLOUD, EDGE]
            self.a = max(cands, key=lambda i: q_med[i])

        # --- 1. safety assurance, ahead of everything else (s2, s11) --------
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
                    self.T[CLOUD] = self.T[EDGE] = 0.0
                    locked = True
            elif safe.unsafe(self.a):
                alt = EDGE if self.a == CLOUD else CLOUD
                if safe.safe_preferred(alt) or safe.safe_minimum(alt):
                    self.a = alt
                    tr.safety_transfers += 1
                    if tr.first_switch_kind is None:
                        tr.first_switch_kind = "safety"
                    self.lock_until = t + p.lock_s
                    self.T[CLOUD] = self.T[EDGE] = 0.0
                    locked = True
                elif not safe.safe_minimum(self.a):
                    self.a = LOCAL
                    tr.local_fallbacks += 1
                    self._safe_since = None
                    self.lock_until = t + p.lock_s
                    self.T[CLOUD] = self.T[EDGE] = 0.0
                    locked = True

        # s11.3 invariant: P(Local | a minimum-safe remote exists) must be 0.
        if self.a == LOCAL:
            tr.local_steps += 1
            if safe.safe_minimum(CLOUD) or safe.safe_minimum(EDGE):
                tr.local_while_safe += 1
                if self._safe_since is None:
                    self._safe_since = t

        # --- 2. tension: charge/discharge, frozen during lock (s5, s13) -----
        warm = est[CLOUD].ready and est[EDGE].ready
        if not locked and self.a in (CLOUD, EDGE) and warm:
            ucb_a = est[self.a].ucb()
            for j in (CLOUD, EDGE):
                if j == self.a:
                    self.T[j] = 0.0
                    continue
                g = est[j].lcb() - ucb_a
                if g > 0 and valid[j]:
                    self.T[j] += g * p.dt
                else:
                    self.T[j] = max(0.0, self.T[j] - p.nu * p.dt)

        # --- 3. ordinary optimisation (s8) ----------------------------------
        if self.ordinary and not locked and self.a in (CLOUD, EDGE) and warm:
            Bs = self.B_switch(t)
            Bc = self.B_context(R)
            for j in (CLOUD, EDGE):
                if j == self.a or not valid[j]:
                    continue
                L = self.L_switch(est[j].lcb(), est[self.a].lcb())
                # s9 counterfactual: would DCA-S switch where this method holds?
                if self.use_bc:
                    S_t = self.T[j] > L + Bs
                    C_t = self.T[j] > L + Bs + Bc
                    if S_t and not C_t:
                        tr.context_interventions += 1
                if self.T[j] > L + Bs + Bc:
                    self.a = j
                    tr.ordinary_switches += 1
                    self.switch_times.append(t)
                    tr.ordinary_switch_times.append(t)
                    tr.ordinary_switch_targets.append(j)
                    if tr.first_ordinary_switch_t is None:
                        tr.first_ordinary_switch_t = t
                    if tr.first_switch_kind is None:
                        tr.first_switch_kind = "ordinary"
                    self.lock_until = t + p.lock_s      # s13
                    self.T[CLOUD] = self.T[EDGE] = 0.0  # s13: reset after commit
                    locked = True
                    break

        # --- 4. delivered experience ---------------------------------------
        if locked:
            tr.lock_steps += 1
            delivered = p.E_lock
        elif self.a == LOCAL:
            delivered = p.E_lock
        else:
            delivered = qoe(q_med[self.a])
            if q_med[self.a] < SAFE_MIN:
                tr.unsafe_exposure += 1
        tr.delivered.append(delivered)
        tr.best_possible.append(max(qoe(q_med[CLOUD]), qoe(q_med[EDGE])))
        tr.incumbent.append(self.a)
        # Residency on a candidate that has dropped below min-safe but has not
        # yet been vetoed: this is the veto detection latency, not a selection
        # of an invalid target (the rules above can never select one).
        if self.a in (CLOUD, EDGE) and not valid[self.a] and not locked:
            tr.unsafe_residency += 1


class UtilityPolicy(Policy):
    """s10 baselines. Unsaturated QoS/5 with a 0.05 switch cost; the +Risk
    variant adds 0.20 to a switching alternative while context is active."""

    def __init__(self, name, p, risk=False):
        super().__init__(name, p, ordinary=False)
        self.risk = risk

    def step(self, t, est, safe, valid, R, q_med, p):
        tr = self.tr
        tr.steps += 1
        locked = t < self.lock_until
        if self.a is None:
            cands = [i for i in (CLOUD, EDGE) if safe.safe_minimum(i)] or [CLOUD, EDGE]
            self.a = max(cands, key=lambda i: q_med[i])

        if not locked:
            if self.a == LOCAL:
                elig = [i for i in (CLOUD, EDGE) if safe.recovery_eligible(i)]
                if elig:
                    self.a = max(elig, key=lambda i: q_med[i])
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

        if not locked and self.a in (CLOUD, EDGE):
            pen = 0.05 + (0.20 * R if self.risk else 0.0)
            best, bu = self.a, q_med[self.a] / 5.0
            for j in (CLOUD, EDGE):
                if j == self.a or not valid[j]:
                    continue
                u = q_med[j] / 5.0 - pen
                if u > bu:
                    best, bu = j, u
            if best != self.a:
                self.a = best
                tr.ordinary_switches += 1
                tr.ordinary_switch_times.append(t)
                tr.ordinary_switch_targets.append(best)
                if tr.first_ordinary_switch_t is None:
                    tr.first_ordinary_switch_t = t
                self.lock_until = t + p.lock_s
                locked = True

        if locked:
            tr.lock_steps += 1
            delivered = p.E_lock
        elif self.a == LOCAL:
            delivered = p.E_lock
        else:
            delivered = qoe(q_med[self.a])
            if q_med[self.a] < SAFE_MIN:
                tr.unsafe_exposure += 1
        tr.delivered.append(delivered)
        tr.best_possible.append(max(qoe(q_med[CLOUD]), qoe(q_med[EDGE])))
        tr.incumbent.append(self.a)


def make_policies(p: Params):
    return [
        Policy("QoE", p, use_bs=False, use_bc=False),
        Policy("DCA-S", p, use_bs=True, use_bc=False),
        Policy("DCA-C", p, use_bs=True, use_bc=True),
        UtilityPolicy("Utility", p, risk=False),
        UtilityPolicy("Utility+Risk", p, risk=True),
        Policy("RTA-Veto", p, ordinary=False),   # safety only (s11)
    ]


# ----------------------------------------------------------------------------
# s9 risk context — geometry + observed motion. Policy-independent, so it is
# computed once per trajectory and shared (fairness).
# ----------------------------------------------------------------------------

class Context:
    def __init__(self, p: Params):
        self.p = p
        self.active = False
        self.dir_rev = []
        self.cross = []
        self.pref_rev = []
        self.last_dir = 0
        self.last_side = None
        self.last_pref = None
        self.last_event_t = -1e9
        self.outside_since = None
        self.entries = 0

    def update(self, t, x, v, pref):
        p = self.p
        inside = abs(x - p.x_B) <= p.w_B

        d = 0 if abs(v) < 1e-3 else (1 if v > 0 else -1)
        if d != 0:
            if self.last_dir != 0 and d != self.last_dir:
                self.dir_rev.append(t)
                self.last_event_t = t
            self.last_dir = d

        side = 1 if x >= p.x_B else -1
        if self.last_side is not None and side != self.last_side:
            self.cross.append(t)
            self.last_event_t = t
        self.last_side = side

        if pref is not None:
            if self.last_pref is not None and pref != self.last_pref:
                self.pref_rev.append(t)
                self.last_event_t = t
            self.last_pref = pref

        for lst in (self.dir_rev, self.cross, self.pref_rev):
            while lst and t - lst[0] > 10.0:
                lst.pop(0)

        self.outside_since = None if inside else (self.outside_since or t)

        if not self.active:
            trig = len(self.dir_rev) >= 2 or len(self.cross) >= 2 or len(self.pref_rev) >= 2
            if inside and trig:
                self.active = True
                self.entries += 1
        else:
            quiet = (t - self.last_event_t) >= 10.0
            gone = self.outside_since is not None and (t - self.outside_since) >= 3.0
            if quiet or gone:
                self.active = False
        return 1.0 if self.active else 0.0


# ----------------------------------------------------------------------------
# Episode driver
# ----------------------------------------------------------------------------

def run_episode(traj, p: Params, policies=None):
    """traj: dict with 't' (10 Hz), 'x', 'v', 'qC', 'qE' (perceived), and
    optional 'depart_side'. Returns {policy_name: Trace} plus shared diagnostics."""
    policies = policies or make_policies(p)
    est = {CLOUD: Estimator(p), EDGE: Estimator(p)}
    safe = Safety()
    ctx = Context(p)

    n = len(traj["t"])
    spb = int(round(p.fs * p.dt))          # 5 samples per 2 Hz decision
    ctx_occ = 0
    meta = 0
    dual_outage = 0

    for k0 in range(0, n - spb + 1, spb):
        sl = slice(k0, k0 + spb)
        s = {CLOUD: traj["qC"][sl], EDGE: traj["qE"][sl]}
        t = traj["t"][k0 + spb - 1]

        safe.push(s)
        med = {i: statistics.median(s[i]) for i in (CLOUD, EDGE)}
        for i in (CLOUD, EDGE):
            est[i].update(s[i])

        # s6 candidate validity. Synthetic path: the non-signal gates (latency,
        # loss, freshness, actuation) are held true; archived replay supplies
        # the real measured ones.
        valid = {i: safe.safe_minimum(i) for i in (CLOUD, EDGE)}
        if not valid[CLOUD] and not valid[EDGE]:
            dual_outage += 1

        pref = None
        if est[CLOUD].E_hat is not None and est[EDGE].E_hat is not None:
            pref = CLOUD if est[CLOUD].E_hat >= est[EDGE].E_hat else EDGE
        R = ctx.update(t, traj["x"][k0 + spb - 1], traj["v"][k0 + spb - 1], pref)
        ctx_occ += R
        meta += 1

        for pol in policies:
            pol.step(t, est, safe, valid, R, med, p)

    # s14.3 acquisition: did the method end on the departure side's provider?
    if traj.get("depart_side") is not None:
        want = traj["depart_side"]
        tail = max(1, int(10.0 / p.dt))
        for pol in policies:
            inc = pol.tr.incumbent[-tail:]
            if inc and all(i == want for i in inc):
                pol.tr.acquired_t = traj["t"][-1]

    return {
        "policies": {pol.name: pol.tr for pol in policies},
        "context_occupancy": ctx_occ / max(meta, 1),
        "context_entries": ctx.entries,
        "dual_outage_rate": dual_outage / max(meta, 1),
        "meta_steps": meta,
    }


# ----------------------------------------------------------------------------
# Metrics (s15)
# ----------------------------------------------------------------------------

def rapid_reversals(tr, window=5.0):
    """Ordinary switches that undo the previous ordinary switch within `window`."""
    n = 0
    for i in range(1, len(tr.ordinary_switch_times)):
        dt = tr.ordinary_switch_times[i] - tr.ordinary_switch_times[i - 1]
        if dt <= window and tr.ordinary_switch_targets[i] != tr.ordinary_switch_targets[i - 1]:
            n += 1
    return n


def metrics(tr, p: Params):
    d = sorted(tr.delivered)
    n = len(d) or 1
    worst = d[: max(1, n // 10)]
    regret = sum(b - a for a, b in zip(tr.delivered, tr.best_possible)) * p.dt
    return {
        "mean_qoe": sum(tr.delivered) / n,
        "p10": d[int(0.10 * (n - 1))],
        "p90": d[int(0.90 * (n - 1))],
        "worst_decile_qoe": sum(worst) / len(worst),
        "cumulative_regret": regret,
        "ordinary_switches": tr.ordinary_switches,
        "rapid_reversals": rapid_reversals(tr),
        "lock_occupancy": tr.lock_steps / max(tr.steps, 1),
        "safety_transfers": tr.safety_transfers,
        "local_fallbacks": tr.local_fallbacks,
        "local_recoveries": tr.local_recoveries,
        "local_occupancy": tr.local_steps / max(tr.steps, 1),
        "unsafe_exposure": tr.unsafe_exposure / max(tr.steps, 1),
        "context_interventions": tr.context_interventions,
        "local_while_safe": tr.local_while_safe,
        "local_exit_latency": (max(tr.local_exit_latency) if tr.local_exit_latency else 0.0),
        "invalid_target_selected": tr.invalid_target_selected,
        "unsafe_residency": tr.unsafe_residency / max(tr.steps, 1),
        "first_switch_t": tr.first_ordinary_switch_t,
        "first_switch_kind": tr.first_switch_kind,
        "acquired": tr.acquired_t is not None,
    }

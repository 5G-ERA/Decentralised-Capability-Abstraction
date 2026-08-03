"""
E-DCA v4 core engine — paper V4 (Sec VI) + E-DCA Experimental Protocol v4 (28-jul-2026).

Implements the three-capability (Local, Edge1, Edge2) governed system:

  QoE        q(o,t) = min{q_net, q_comp};  q_net = clip((b-2)/6, 0, 1); Local q = 0.25   (eq 44-45)
  Window     q_bar(o,t) = mean of last W_R q_obs (primary W_R = 6)                        (eq 49)
  Regret     R_Q(o,t)  = alpha_X * (X(o,t-1) - q_bar(o,t))                                (eq 50)
  SRE        X_real    = clip[(1-alpha_X) X(o,t-1) + alpha_X q_bar(o,t)]                  (eq 51)
  Base Risk  K_base(a->o) = (dT_lock/T_K) [X_ref(o) - q_sw]_+   (candidate-relative)      (eq 53)
  Broader    B(t) = 1  iff |b1_map - b2_map| / max{b1,b2,eps_b} < 0.2                     (eq 54)
  Ctx Risk   K_ctx(a->o) = p_next * B(t) * K_base(a->o)                                   (eq 55)
  Decision   X_dec = clip[X_real - K_base - K_ctx]                                        (eq 56)

Method matrix (Table III):
  QoE-Max            V = q_bar
  Fixed utility      V = q_bar - K_base(q_bar)
  No-persistence     V = clip[q_bar - K_base(q_bar) - K_ctx(q_bar)]
  No-context         V = clip[X_real - K_base(X_real)]
  Full E-DCA         V = clip[X_real - K_base(X_real) - K_ctx(X_real)]
  Global state       central predicted value (declared frozen finite-horizon model, s10.3)

Common wrapper (protocol s9): hard support gate, retain-if-incumbent-wins, seeded
random tie draw among tied supported non-incumbents, E-DCA-only transfer margin
eps_sw, 2 s switching lock at q_sw = 0.25 with transition-realised observations.

Historical switching enters ONLY through Regret (realised lock obs in the target's
window); the proposed switch enters ONLY through base Risk; a possible further
regional switch enters ONLY through contextual Risk (protocol s6-s8, single accounting).

All development parameters here are CANDIDATES (protocol s13/s22) until frozen
before the held-out evaluation.  No wall-clock, no global RNG: every trial is
driven by an explicit seeded generator for exact replay (protocol s16).
"""
import hashlib
import json
import math
import random

LOCAL, EDGE1, EDGE2 = "local", "edge1", "edge2"
CAPS = (LOCAL, EDGE1, EDGE2)

# Versioned contract / mapping identities (protocol s2, s17).  A replayed
# record must carry exactly these identifiers.
CONTRACT_VERSION = "edca-protocol-v4-2026-07-28"
QOE_VERSION = "qoe-map-v4"          # eq 44-45 mappings
MAP_VERSION = "corridor-linear-v1"  # published pre-noise bandwidth maps
TIE_GENERATOR = "python-random-Random(derive_seed(seed,'tie'))"

Q_HARD = 0.2          # non-compensable support threshold          (eq 47)
Q_SOFT = 0.5          # desirability reference / primary X0        (eq 47, s3)
Q_LOCAL = 0.25        # Local overall QoE                          (eq 44)
Q_SW = 0.25           # switching-state QoE                        (eq 48)
DT_LOCK = 2.0         # switching lock, seconds                    (eq 48)
P_NEXT = 0.3          # further-switch reference prob in broader region (s7)
B_REL = 0.2           # broader-region relative-difference bound   (eq 54)
EPS_B = 0.1           # broader-region denominator floor, Mbps     (eq 54)
DT = 1.0              # governance interval, seconds


def q_net_edge(b):
    """Network-Service QoE of an edge capability from bandwidth in Mbps (eq 45)."""
    if b <= 2.0:
        return 0.0
    if b >= 8.0:
        return 1.0
    return (b - 2.0) / 6.0


# ---------------------------------------------------------------------------
# World: 1-D corridor with an antenna per edge; published pre-noise bandwidth
# maps are linear in distance.  Geometry values are development candidates.
# ---------------------------------------------------------------------------
class World:
    """b_map(edge1) = b0 - k*x ; b_map(edge2) = b0 - k*(L - x).

    With b0=12, k=0.8, L=20 the corridor gives: equality at x=10 (4 Mbps,
    q=0.333), Local-equivalent 3.5 Mbps at |x-10|=0.625, hard support 3.2 Mbps
    at |x-10|=1.0 on the falling side, soft 5 Mbps at |x-10|=1.25 on the rising
    side, optimum 8 Mbps at |x-10|=5.  Broader region: |x-10| < ~0.5.
    """

    def __init__(self, b0=12.0, k=0.8, length=20.0):
        self.b0, self.k, self.length = b0, k, length

    def b_map(self, cap, x):
        if cap == EDGE1:
            return max(0.0, self.b0 - self.k * x)
        if cap == EDGE2:
            return max(0.0, self.b0 - self.k * (self.length - x))
        raise ValueError(cap)

    def q_map(self, cap, x):
        if cap == LOCAL:
            return Q_LOCAL
        return q_net_edge(self.b_map(cap, x))

    def broader(self, x):
        b1, b2 = self.b_map(EDGE1, x), self.b_map(EDGE2, x)
        return 1 if abs(b1 - b2) / max(b1, b2, EPS_B) < B_REL else 0


# ---------------------------------------------------------------------------
# Trajectory bank (protocol s14).  200 s trials, phases: stable, hovering,
# sustained-change, recovery.  Families differ in hovering crossing frequency.
# Phase durations / speeds / amplitudes are development candidates; the
# per-trial variation is drawn from the trial's own seeded RNG.
# ---------------------------------------------------------------------------
FAMILIES = ("normal", "high_freq", "low_freq")

# Hovering oscillation period candidates (s), labelled T_half in protocol v7.
# NAMING (v7 feasibility note s3, 30-jul): the labelled value is the FULL sine
# period P of x(t); the measured boundary-crossing interval is T_half/2 and the
# per-side dwell is T_half/2.  At the 4 s cell the 2 s lock therefore equals
# the per-side dwell (lock/dwell = 1.0).  All v7 sweep/calibration results use
# this labelling; the paper/protocol wording must adopt one of the two
# conventions of s3 — the numbers here do not change either way.
# High freq stresses reversal, low freq lets changed conditions persist
# between crossings.  Families per v7 T1 (30-jul, Option A): low 40 / normal
# 20 / high 4 s; extreme 3 s is a simulation-only supplementary diagnostic.
HOVER_PERIOD = {"normal": 20.0, "high_freq": 4.0, "low_freq": 40.0}


class Trajectory:
    """Deterministic position profile x(t) plus ground truth for the evaluator.

    Ground truth (phase boundaries, preferred capability) is retained for the
    analysis only and is never exposed to any governance method (s14).
    """

    def __init__(self, family, seed, world, horizon=200, period_override=None,
                 amp_override=None):
        """period_override: labelled hovering period T_half in seconds (full
        sine period; crossings every T_half/2 — see HOVER_PERIOD note).  Same
        seed + different override = matched latent trajectories differing only
        in oscillation frequency.

        amp_override: fixed hovering amplitude in metres (v7 Option A, 30-jul:
        0.6 m for all families so the high-frequency cell is drivable on the
        real platform).  The legacy 1.0-2.0 m draw is still consumed from the
        trial RNG so every other latent quantity (period jitter, phase, speed)
        is bit-identical to the pre-Option-A trajectories."""
        self.family, self.seed, self.horizon = family, seed, horizon
        rng = random.Random(seed)
        self.world = world
        L = world.length
        # phase durations (candidates): stable 40-60, hovering 50-70,
        # sustained-change 40-60, recovery = remainder.
        d_stable = rng.uniform(40, 60)
        d_hover = rng.uniform(50, 70)
        d_change = rng.uniform(40, 60)
        self.t_hover = d_stable
        self.t_change = d_stable + d_hover
        self.t_recover = min(d_stable + d_hover + d_change, horizon - 20)
        self.x_start = rng.uniform(4.0, 6.0)            # Edge1 side, q ~0.87-1.0
        self.x_end = L - rng.uniform(4.0, 6.0)          # Edge2 side
        amp_drawn = rng.uniform(1.0, 2.0)               # legacy draw, kept for RNG-stream stability
        self.amp = amp_drawn if amp_override is None else amp_override
        t_half = period_override if period_override is not None else HOVER_PERIOD[family]
        self.t_half = t_half
        self.period = t_half * rng.uniform(0.85, 1.15)
        self.phase0 = rng.uniform(0, 2 * math.pi)
        self.mid = L / 2.0
        self.speed = rng.uniform(0.4, 0.6)              # m/s, candidate

    def x(self, t):
        if t < self.t_hover:                             # stable
            # drift from start toward the midline approach point
            frac = t / self.t_hover
            return self.x_start + (self.mid - self.amp - self.x_start) * min(1.0, frac * 1.5)
        if t < self.t_change:                            # hovering across the boundary
            u = t - self.t_hover
            return self.mid + self.amp * math.sin(self.phase0 + 2 * math.pi * u / self.period)
        if t < self.t_recover:                           # sustained change toward Edge2 side
            u = t - self.t_change
            x0 = self.mid + self.amp * math.sin(self.phase0 + 2 * math.pi *
                                                (self.t_change - self.t_hover) / self.period)
            return min(self.x_end, x0 + self.speed * u * 2.0)
        return self.x_end                                # recovery

    def phase(self, t):
        if t < self.t_hover:
            return "stable"
        if t < self.t_change:
            return "hovering"
        if t < self.t_recover:
            return "sustained_change"
        return "recovery"

    def preferred(self, t):
        """Ground-truth map-preferred capability (pre-noise, evaluator only)."""
        x = self.x(t)
        qs = {c: self.world.q_map(c, x) for c in CAPS}
        return max(CAPS, key=lambda c: qs[c])


# ---------------------------------------------------------------------------
# Per-boundary atomic snapshot (protocol s2, s17): one record per capability.
# ---------------------------------------------------------------------------
def make_snapshot(world, traj, t, noise_rng, noise_level=0.05):
    """Atomic snapshot at boundary t.  ±noise_level independent uniform map
    noise per edge (eq 46); protocol v7 s8 sweeps noise_level over
    {0, 0.025, 0.05, 0.075, 0.10} with 5% primary.  The rng is consumed
    identically at every level, so equal seeds give MATCHED noise replicates
    across levels and across T_half (s6/s8)."""
    x = traj.x(t)
    snap = {"t": t, "x": x, "caps": {}}
    for c in CAPS:
        if c == LOCAL:
            snap["caps"][c] = {
                "b_map": None, "eps": None, "b_obs": None,
                "q_net": 1.0, "q_comp": Q_LOCAL, "q_obs": Q_LOCAL,
                "mode": "executed_or_shadow", "valid": True,
            }
        else:
            b_map = world.b_map(c, x)
            eps = noise_rng.uniform(-noise_level, noise_level)
            b_obs = b_map * (1.0 + eps)
            qn = q_net_edge(b_obs)
            snap["caps"][c] = {
                "b_map": b_map, "eps": eps, "b_obs": b_obs,
                "q_net": qn, "q_comp": 1.0, "q_obs": min(qn, 1.0),
                "mode": "shadow", "valid": True,
            }
    b1 = snap["caps"][EDGE1]["b_map"]
    b2 = snap["caps"][EDGE2]["b_map"]
    snap["B"] = 1 if abs(b1 - b2) / max(b1, b2, EPS_B) < B_REL else 0
    return snap


# ---------------------------------------------------------------------------
# Risk terms (eq 52-55).  X_ref is the candidate-relative experience reference:
# X_real for experience-bearing methods, q_bar for the no-persistence variants.
# ---------------------------------------------------------------------------
def k_base(x_ref, t_k):
    return (DT_LOCK / t_k) * max(0.0, x_ref - Q_SW)


def clip01(z):
    return min(1.0, max(0.0, z))


def derive_seed(trial_seed, stream):
    """Process-independent sub-stream seed (NEVER seed Random with a tuple:
    string hashing is per-process randomised and breaks exact replay, s16)."""
    h = hashlib.sha256(f"{trial_seed}:{stream}".encode()).hexdigest()
    return int(h[:16], 16)


def config_hash(params):
    """Configuration hash covering the frozen contract constants and the
    development-frozen parameters (protocol s17)."""
    blob = json.dumps({"params": {k: params[k] for k in sorted(params)},
                       "contract": CONTRACT_VERSION, "qoe": QOE_VERSION,
                       "map": MAP_VERSION, "q_hard": Q_HARD, "q_soft": Q_SOFT,
                       "q_sw": Q_SW, "lock": DT_LOCK, "p_next": P_NEXT,
                       "b_rel": B_REL, "eps_b": EPS_B}, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Governance methods.  Each supplies V(a->o, t) per candidate; the shared
# wrapper (support gate, retain/tie/margin/lock) lives in the simulator.
# ---------------------------------------------------------------------------
class MethodBase:
    name = "base"
    uses_margin = False          # eps_sw applies to E-DCA variants only (s9)

    def __init__(self, params):
        self.p = params
        self.X = {c: params["X0"] for c in CAPS}     # persisted subjective experience

    def start(self):
        pass

    def values(self, incumbent, qbar, snap):
        raise NotImplementedError

    def update_state(self, qbar):
        """SRE revision, in parallel for all capabilities (eq 50-51)."""
        pass

    def state_fields(self, qbar):
        return {}


class QoEMax(MethodBase):
    name = "qoe_max"

    def values(self, a, qbar, snap):
        return {o: qbar[o] for o in CAPS}


class FixedUtility(MethodBase):
    name = "fixed_utility"

    def values(self, a, qbar, snap):
        tk = self.p["T_K"]
        return {o: qbar[o] - (0.0 if o == a else k_base(qbar[o], tk)) for o in CAPS}


class NoPersistence(MethodBase):
    name = "edca_no_persistence"
    uses_margin = True

    def values(self, a, qbar, snap):
        tk, out = self.p["T_K"], {}
        for o in CAPS:
            if o == a:
                out[o] = clip01(qbar[o])
            else:
                kb = k_base(qbar[o], tk)
                out[o] = clip01(qbar[o] - kb - P_NEXT * snap["B"] * kb)
        return out


class NoContext(MethodBase):
    name = "edca_no_context"
    uses_margin = True

    def values(self, a, qbar, snap):
        tk = self.p["T_K"]
        return {o: clip01(self.X[o] - (0.0 if o == a else k_base(self.X[o], tk)))
                for o in CAPS}

    def update_state(self, qbar):
        aX = self.p["alpha_X"]
        self.X = {o: clip01((1 - aX) * self.X[o] + aX * qbar[o]) for o in CAPS}

    def state_fields(self, qbar):
        aX = self.p["alpha_X"]
        return {"X_prev": dict(self.X),
                "R_Q": {o: aX * (self.X[o] - qbar[o]) for o in CAPS}}


class FullEDCA(NoContext):
    name = "edca_full"

    def values(self, a, qbar, snap):
        tk, out = self.p["T_K"], {}
        for o in CAPS:
            if o == a:
                out[o] = clip01(self.X[o])
            else:
                kb = k_base(self.X[o], tk)
                out[o] = clip01(self.X[o] - kb - P_NEXT * snap["B"] * kb)
        return out


class GlobalState(MethodBase):
    """Shared global-state method (s10.3) — DECLARED reference realisation.

    Central state: last `slope_w` windowed QoE values of the three capabilities,
    incumbent, lock status, broader-region flag.  Transition model: frozen
    linear drift (least-squares slope over the slope window, calibrated on the
    development bank).  Reward: predicted overall QoE.  Horizon: H_gs boundaries.
    Value: mean predicted QoE over the horizon under each candidate authority,
    with the switching lock realised inside the horizon for a non-incumbent and
    an expected further lock added inside the broader region (uncertainty enters
    only through the frozen p_next).  No trajectory phase, future map values or
    future noise are received.  Per protocol s10.3 this is NOT called an MDP.
    """
    name = "global_state"

    def __init__(self, params):
        super().__init__(params)
        self.hist = {c: [] for c in CAPS}

    def start(self):
        self.hist = {c: [] for c in CAPS}

    def observe(self, q_obs):
        w = self.p["gs_slope_w"]
        for c in CAPS:
            self.hist[c].append(q_obs[c])
            if len(self.hist[c]) > w:
                self.hist[c].pop(0)

    def _predict_mean(self, c, horizon):
        h = self.hist[c]
        if len(h) < 2:
            return h[-1] if h else Q_SOFT
        n = len(h)
        xs = list(range(n))
        mx = (n - 1) / 2.0
        my = sum(h) / n
        denom = sum((i - mx) ** 2 for i in xs)
        slope = sum((i - mx) * (h[i] - my) for i in xs) / denom if denom else 0.0
        return sum(clip01(h[-1] + slope * (k + 1)) for k in range(horizon)) / horizon

    def values(self, a, qbar, snap):
        H = self.p["gs_horizon"]
        out = {}
        for o in CAPS:
            v = self._predict_mean(o, H)
            if o != a:
                lock_pen = (DT_LOCK / H) * max(0.0, v - Q_SW)
                v -= lock_pen * (1.0 + P_NEXT * snap["B"])
            out[o] = v
        return out


METHODS = (QoEMax, FixedUtility, NoPersistence, NoContext, FullEDCA, GlobalState)


# ---------------------------------------------------------------------------
# Simulator: shared arbitration wrapper + lock + trace (protocol s9, s15, s17).
# ---------------------------------------------------------------------------
DEFAULT_PARAMS = {
    "alpha_X": 0.3,        # dev candidate
    "eps_sw": 0.05,        # dev candidate (E-DCA transfer margin)
    "T_K": 6.0,            # dev candidate Risk horizon, s
    "W_R": 6,              # primary Regret window, boundaries (frozen; sens 3/12)
    "X0": 0.5,             # primary initialisation (sensitivity 1.0)
    "gs_slope_w": 4,       # global-state slope window, dev candidate
    "gs_horizon": 6,       # global-state prediction horizon, dev candidate
    "tie_tol": 1e-9,
    "noise_level": 0.05,   # edge observation noise magnitude (v7 s8; 5% primary)
    "hover_amp": 0.6,      # hovering amplitude, m (v7 Option A 30-jul; None = legacy 1-2 m draw)
}


def run_trial(method_cls, traj, params=None, trace=False):
    """Run one 200 s trial for one method.  Deterministic given (traj.seed,
    method): noise stream and tie stream are derived from the trial seed so
    that every method sees the same trajectory, map noise, initial incumbent
    and random seeds (protocol s14)."""
    p = dict(DEFAULT_PARAMS, **(params or {}))
    world = traj.world
    m = method_cls(p)
    m.start()

    noise_rng = random.Random(derive_seed(traj.seed, "noise"))
    tie_rng = random.Random(derive_seed(traj.seed, "tie"))

    # matched initial incumbent: best pre-noise map capability at t=0
    incumbent = traj.preferred(0)
    lock_until = -1.0             # decision freeze: boundaries t < lock_until
    lock_obs_until = -1.0         # realised-obs span: boundaries t <= lock_obs_until
    last_transfer = None          # (t, from, to)
    prev_authority_before = None  # capability holding authority before last transfer

    horizon = traj.horizon
    windows = {c: [] for c in CAPS}
    records = []
    exec_q = []                   # realised executed QoE per second
    transfers = []                # (t, from, to, tied, B, phase)

    for t in range(horizon):
        snap = make_snapshot(world, traj, t, noise_rng, p["noise_level"])
        locked = t < lock_until

        # observed QoE entering the windows: transition-realised q_sw for the
        # lock target (the two boundaries covering the 2 s lock, s6/s15),
        # shadow/map obs for everyone else
        q_in = {}
        for c in CAPS:
            if t <= lock_obs_until and c == incumbent:
                q_in[c] = Q_SW
                snap["caps"][c]["mode"] = "transition_realised"
            else:
                q_in[c] = snap["caps"][c]["q_obs"]
                if c == incumbent:
                    snap["caps"][c]["mode"] = "executed"
        for c in CAPS:
            windows[c].append(q_in[c])
            if len(windows[c]) > p["W_R"]:
                windows[c].pop(0)
        qbar = {c: sum(windows[c]) / len(windows[c]) for c in CAPS}

        if isinstance(m, GlobalState):
            m.observe(qbar)       # central temporal state over windowed QoE

        # ---- state fields BEFORE revision (decision uses X(t-1) via update
        # order: values() reads m.X which still holds X(o,t-1) until
        # update_state below; but eq 56 compares X_real(o,t).  Revise first.
        state_pre = m.state_fields(qbar)
        m.update_state(qbar)      # X now holds X_real(o,t) (eq 51)

        # ---- support gate (hard, on current snapshot QoE; uncertainty
        # treatment is a dev candidate, s13)
        supported = [c for c in CAPS
                     if (Q_SW if (t <= lock_obs_until and c == incumbent)
                         else snap["caps"][c]["q_obs"]) >= Q_HARD]
        # (the switching state remains supported, 0.05 above hard limit — s4;
        #  gate consumes the realised observation for the lock target)
        # Local is constitutionally supported (0.25 >= 0.2)

        # ---- warm-up: no ordinary positive transfer until a full window
        # exists, unless the incumbent fails hard support (s15)
        warm = len(windows[incumbent]) < p["W_R"]

        decision = {"t": t, "incumbent": incumbent, "locked": locked}
        transferred = False
        ground = "locked"
        lock_created = None

        if not locked:
            V = m.values(incumbent, qbar, snap)
            Vs = {o: V[o] for o in supported}
            vmax = max(Vs.values())
            winners = [o for o in supported if Vs[o] >= vmax - p["tie_tol"]]

            target = None
            tied_draw = None
            tied_set = None
            if incumbent not in supported:
                # forced ordinary re-selection among supported
                cands = winners
                ground = "forced_reselection"
                if len(cands) > 1:
                    tied_set = list(cands)
                    tied_draw = tie_rng.random()
                    target = cands[int(tied_draw * len(cands))]
                else:
                    target = cands[0]
            elif incumbent in winners:
                target = incumbent
                ground = "retain_incumbent_winner"
            elif warm:
                target = incumbent
                ground = "warmup_retention"
            else:
                alts = [o for o in winners if o != incumbent]
                if m.uses_margin and vmax <= Vs[incumbent] + p["eps_sw"]:
                    target = incumbent                 # margin retention (eq 39)
                    ground = "margin_retention"
                elif len(alts) > 1:
                    tied_set = list(alts)
                    tied_draw = tie_rng.random()
                    target = alts[int(tied_draw * len(alts))]
                    ground = "transfer"
                else:
                    target = alts[0]
                    ground = "transfer"

            if target != incumbent:
                transfers.append((t, incumbent, target, tied_draw is not None,
                                  snap["B"], traj.phase(t)))
                prev_authority_before = incumbent
                incumbent = target
                lock_until = t + DT_LOCK          # decisions frozen at t+1
                lock_obs_until = t + DT_LOCK      # realised q_sw obs at t+1, t+2
                lock_created = {"start": t, "end": t + DT_LOCK, "target": target}
                last_transfer = (t, prev_authority_before, target)
                transferred = True
                ground = "transfer" if ground not in ("forced_reselection",) else ground

            decision.update({"V": V, "supported": supported, "winners": winners,
                             "target": target, "tied_draw": tied_draw,
                             "tied_set": tied_set, "transferred": transferred})

        decision["ground"] = ground

        # realised executed QoE this second
        in_lock_now = t < lock_until
        exec_q.append(Q_SW if in_lock_now else snap["caps"][incumbent]["q_obs"])

        if trace:
            # Complete meta-decision record, protocol s17.  Everything the MDR
            # replayer consumes must be in here (plus the frozen mappings).
            X_now = dict(getattr(m, "X", {}))
            tk = p["T_K"]
            risk = None
            if X_now:            # experience-bearing E-DCA variants
                risk = {}
                for o in CAPS:
                    kb = 0.0 if o == decision["incumbent"] else k_base(X_now[o], tk)
                    kc = 0.0 if o == decision["incumbent"] else P_NEXT * snap["B"] * kb
                    risk[o] = {"K_base": kb, "K_ctx": kc,
                               "X_dec": clip01(X_now[o] - kb - kc)}
            rec = {
                "trial_seed": traj.seed, "family": traj.family, "t": t,
                "method": m.name, "config_hash": config_hash(p),
                "versions": {"contract": CONTRACT_VERSION, "qoe": QOE_VERSION,
                             "map": MAP_VERSION, "tie_generator": TIE_GENERATOR},
                "snap": snap, "q_in": dict(q_in),
                "windows": {c: list(windows[c]) for c in CAPS},
                "qbar": dict(qbar),
                "alpha_X": p["alpha_X"], "W_R": p["W_R"], "eps_sw": p["eps_sw"],
                "q_switch": Q_SW, "lock_s": DT_LOCK, "T_K": tk,
                "B": snap["B"], "p_next": P_NEXT,
                "X_real": X_now, "risk": risk,
                "decision": decision, "lock_created": lock_created,
                "persisted_X": dict(X_now),    # invariant: X_real, never X_dec
                "phase": traj.phase(t), "warm": warm,
                "next_state_id": {"trial": traj.seed, "t": t + 1},
                **state_pre,
            }
            records.append(rec)

    return {
        "method": m.name, "family": traj.family, "seed": traj.seed,
        "transfers": transfers, "exec_q": exec_q,
        "records": records if trace else None,
        "params": p,
    }


# ---------------------------------------------------------------------------
# Evaluator outcomes (protocol s20).  Ground truth (map preference, phases)
# comes from the trajectory and is used only here, never by the methods.
# Definitions below are declared evaluator conventions (to freeze after
# development review).
# ---------------------------------------------------------------------------
REVERSAL_WIN = 10.0    # s: window for reversal / third-capability migration
INFERIOR_MARGIN = 0.1  # map-QoE gap defining inferior placement


def outcomes(result, traj):
    tr = result["transfers"]
    n_sw = len(tr)
    horizon = traj.horizon

    fp = mis = rev = mig = 0
    for i, (t, a, o, tied, B, phase) in enumerate(tr):
        pref = traj.preferred(t)
        if pref == a:
            fp += 1
        elif o != pref:
            mis += 1
        if i > 0:
            t0, a0, o0 = tr[i - 1][0], tr[i - 1][1], tr[i - 1][2]
            if t - t0 <= REVERSAL_WIN:
                if o == a0:
                    rev += 1
                elif o not in (a0, o0):
                    mig += 1

    # sustained-change response delay: first boundary >= t_change at which the
    # executing authority equals the persistent preferred capability
    t_c = traj.t_change
    pref_end = traj.preferred(traj.horizon - 1)
    delay = None
    auth = _authority_series(result, traj)
    for t in range(int(t_c), horizon):
        if auth[t] == pref_end:
            delay = t - t_c
            break
    censored = delay is None

    inferior = 0
    for t in range(horizon):
        x = traj.x(t)
        best = max(traj.world.q_map(c, x) for c in CAPS)
        if traj.world.q_map(auth[t], x) < best - INFERIOR_MARGIN:
            inferior += 1

    q = result["exec_q"]
    q_sorted = sorted(q)
    return {
        "n_switch": n_sw,
        "fp_rate": fp, "misdirected": mis, "reversals": rev, "migrations": mig,
        "lock_occupancy": 2.0 * n_sw / horizon,
        "response_delay": delay if delay is not None else horizon - t_c,
        "delay_censored": censored,
        "inferior_exposure": inferior / horizon,
        "mean_qoe": sum(q) / len(q),
        "p10_qoe": q_sorted[len(q) // 10],
        "p5_qoe": q_sorted[len(q) // 20],
        "sub_soft": sum(1 for v in q if v < Q_SOFT) / len(q),
    }


def _authority_series(result, traj):
    auth = []
    cur = traj.preferred(0)
    tr_iter = iter(result["transfers"])
    nxt = next(tr_iter, None)
    for t in range(traj.horizon):
        while nxt is not None and nxt[0] == t:
            cur = nxt[2]
            nxt = next(tr_iter, None)
        auth.append(cur)
    return auth


def load_params(path):
    with open(path) as f:
        return json.load(f)["params"]

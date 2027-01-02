"""Section VI v2 engine — Renxi's Joint Experiment/Data-Management/Reproducibility
Protocol (13-Jul-2026) applied to the ARCHIVED 100-stream campaign.

Nothing here re-runs Gazebo.  The archived streams already carry (t, x, y) at
5 Hz plus the real measured network evidence, and the recorder's signal channel
IS a deterministic noise-free map lookup (two-antenna radial model evaluated at
the /odom pose).  Every field the new protocol asks for is therefore
re-derivable offline from pose + frozen maps + archived per-tick noise.

Layers
  1. map        signal s_i(p) -> QoS_i in MB/s  (frozen affine link-budget)
  2. evidence   per-tick: map QoS, epsilon, perceived QoS, QoE, region flags
  3. methods    9 comparators + the retrospective strict reference
  4. metrics    PHR MOS SCR RR LocalRate MeanQoE_exp LockRate FAR CER CVR UC WRR
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

REMOTES = ("C_edge_A", "C_edge_B")
LOCAL = "C_local"
ALL_CANDS = ("C_edge_A", "C_edge_B", "C_local")
TIE_ORDER = {"C_edge_A": 0, "C_edge_B": 1, "C_local": 2}

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT / "config" / "frozen_config.json").read_text())


# ---------------------------------------------------------------- 1. map ---
class SignalMap:
    """Deterministic, noise-free two-antenna QoS map (protocol section 3)."""

    def __init__(self, variant: Optional[str] = None):
        sm = CFG["signal_map"]
        self.full_r = sm["full_radius_m"]
        self.zero_r = sm["zero_radius_m"]
        self.ant = {k: tuple(v) for k, v in sm["antennas"].items()}
        cal = sm["qos_calibration"]
        v = variant or cal["primary"]
        self.variant = v
        self.a = cal["variants"][v]["a"]
        self.b = cal["variants"][v]["b"]
        self.cap = cal["variants"][v]["cap"]

    def signal(self, cand: str, x: float, y: float) -> float:
        ax, ay = self.ant[cand]
        d = math.hypot(x - ax, y - ay)
        s = 1.0 - (d - self.full_r) / max(1e-9, self.zero_r - self.full_r)
        return min(1.0, max(0.0, s))

    def qos(self, cand: str, x: float, y: float) -> float:
        """MB/s.  Affine link budget with a receiver-sensitivity floor."""
        return min(self.cap, max(0.0, self.a * self.signal(cand, x, y) - self.b))

    def qos_from_signal(self, s: float) -> float:
        return min(self.cap, max(0.0, self.a * s - self.b))


QOE_MODEL = "step"          # "step" (Renxi, verbatim) | "linear" (proposed)


def qoe_of(qos: float) -> float:
    """step   : Renxi, verbatim -- 0 if QoS < 2; 0.5 if 2 <= QoS < 5; 1 if QoS >= 5.
    linear : same anchors (2 -> 0.5, 5 -> 1.0) with the discontinuities smoothed,
             so the substrate's margin arithmetic has something to work on."""
    if QOE_MODEL == "linear":
        if qos < 2.0:
            return max(0.0, 0.25 * qos)
        if qos < 5.0:
            return 0.5 + (qos - 2.0) / 6.0
        return 1.0
    if qos < 2.0:
        return 0.0
    if qos < 5.0:
        return 0.5
    return 1.0


# ----------------------------------------------------------- 2. evidence ---
@dataclass
class Tick:
    t: float
    x: float
    y: float
    # deterministic map (noise-free)
    map_qos: Dict[str, float]
    map_qoe: Dict[str, float]
    d_t: float
    overlap: bool
    clear: bool
    stronger_map: Optional[str]
    remote_poor_map: bool
    # perceived (noisy) — what online methods see
    eps: Dict[str, float]
    perc_qos: Dict[str, float]
    perc_qoe: Dict[str, float]
    remote_poor_perc: bool
    # real measured network evidence (archived, from the physical 5G-ERA relay)
    available: Dict[str, float]
    hard_ok: Dict[str, bool]

    def selectable(self, c: str) -> bool:
        if c == LOCAL:
            return True
        return self.available.get(c, 1.0) >= 0.5 and self.hard_ok.get(c, True)


def _d_t(qa: float, qb: float) -> float:
    m = max(qa, qb)
    return 0.0 if m <= 0.0 else abs(qa - qb) / m


def build_evidence(rows: List[dict], u: float, smap: SignalMap, seed: int,
                   overlap_mode: str) -> List[Tick]:
    """Regenerate every protocol evidence field from the archived pose + the
    frozen map + freshly drawn (and archived) noise."""
    rnd = random.Random(seed)
    hard = CFG["hard_admissibility"]
    theta_ov = CFG["region"]["theta_overlap"]
    out: List[Tick] = []
    for r in rows:
        x, y = float(r["x"]), float(r["y"])
        mq = {c: smap.qos(c, x, y) for c in REMOTES}
        mqoe = {c: qoe_of(mq[c]) for c in REMOTES}
        d = _d_t(mq["C_edge_A"], mq["C_edge_B"])
        if overlap_mode == "protocol":          # d_t <= 2u  (ties overlap to noise)
            ov = d <= 2.0 * u
        else:                                   # d_t <= theta  (ties overlap to geometry)
            ov = d <= theta_ov
        eps = {c: rnd.uniform(-u, u) for c in REMOTES}
        pq = {c: max(0.0, mq[c] * (1.0 + eps[c])) for c in REMOTES}
        avail, hok = {}, {}
        for c in REMOTES:
            avail[c] = float(r.get(f"{c}_available", 1.0))
            hok[c] = (
                float(r.get(f"{c}_latency", 0.0)) <= hard["latency_ceiling"]
                and float(r.get(f"{c}_freshness", 0.0)) <= hard["freshness_ceiling"]
                and avail[c] >= hard["available_floor"]
            )
        stronger = ("C_edge_A" if mq["C_edge_A"] > mq["C_edge_B"] else "C_edge_B") \
            if mq["C_edge_A"] != mq["C_edge_B"] else None
        out.append(Tick(
            t=float(r["t"]), x=x, y=y,
            map_qos=mq, map_qoe=mqoe, d_t=d, overlap=ov, clear=not ov,
            stronger_map=stronger,
            remote_poor_map=all(mq[c] < 2.0 for c in REMOTES),
            eps=eps, perc_qos=pq, perc_qoe={c: qoe_of(pq[c]) for c in REMOTES},
            remote_poor_perc=all(pq[c] < 2.0 for c in REMOTES),
            available=avail, hard_ok=hok,
        ))
    return out


# ------------------------------------------------------------ 3. methods ---
@dataclass
class Decision:
    selected: str
    regime: str                 # strict | conditional | response | none
    ground: str
    switch: bool
    lock_active: bool
    experienced_qoe: float
    asserts_strict: bool
    asserts_conditional: bool
    expected: Dict[str, float] = field(default_factory=dict)


class Engine:
    """Shared expected-experienced-QoE arithmetic + switch lock (protocol 10.1)."""

    contract = "proposed"          # class-level; set by set_contract()
    cond_rule = "retain_only"      # retain_only (Renxi, verbatim) | acquire_or_retain

    def __init__(self, L: int, H: int, W: int, use_map: bool = False):
        self.L, self.H, self.W = L, H, W
        self.use_map = use_map
        self.current: Optional[str] = None
        self.lock = 0                                   # locked ticks INCLUDING this one
        self.hist: Dict[str, List[float]] = {c: [] for c in REMOTES}
        self.n = 0
        self.last_remote: Optional[str] = None   # incumbent, survives a response

    def admissible_value(self, tk: Tick, c: str) -> float:
        """Value a THRESHOLD is applied to (strict eligibility, SU-A acceptance).

        protocol : the switch-penalised expected QoE -- provably unsatisfiable at
                   0.5 for a QoE-0.5 candidate that requires a switch.
        proposed : the candidate's own QoE (= its retention value).  The switch
                   penalty stays where it belongs, in the ranking.
        """
        if self.contract == "protocol":
            return self.expected(tk, c)
        return self.qoe(tk, c)

    # -- evidence view (online methods see perceived; the reference sees the map)
    def qoe(self, tk: Tick, c: str) -> float:
        if c == LOCAL:
            return CFG["qoe"]["qoe_local_experienced"]
        return (tk.map_qoe if self.use_map else tk.perc_qoe)[c]

    def qos(self, tk: Tick, c: str) -> float:
        if c == LOCAL:
            return float("inf")
        return (tk.map_qos if self.use_map else tk.perc_qos)[c]

    def expected(self, tk: Tick, c: str) -> float:
        """Expected experienced QoE over the 5 s horizon after the switch penalty."""
        q = self.qoe(tk, c)
        H, L = self.H, self.L
        if self.current is None:                        # tick 0: free assignment
            return q
        if c != self.current:                           # switch -> lock resets to L
            return (L * 0.25 + (H - L) * q) / H
        r = self.lock                                   # retain -> only the residual lock bites
        return (r * 0.25 + (H - r) * q) / H

    def blocked_fraction(self, c: str) -> float:
        w = self.hist[c][-self.W:]
        return 0.0 if not w else sum(1 for q in w if q < 0.5) / len(w)

    def window_full(self) -> bool:
        return self.n >= self.W

    def cands(self, tk: Tick, domain=ALL_CANDS) -> List[str]:
        return [c for c in domain if tk.selectable(c)]

    def pick(self, tk: Tick, scores: Dict[str, float]) -> str:
        """argmax with the frozen tie-break: retain current, else A -> B -> local."""
        best = max(scores.values())
        tied = [c for c, v in scores.items() if v >= best - 1e-12]
        if self.current in tied:
            return self.current
        return min(tied, key=lambda c: TIE_ORDER[c])

    def commit(self, tk: Tick, sel: str, regime: str, ground: str,
               strict: bool, cond: bool, expected: Dict[str, float]) -> Decision:
        switch = self.current is not None and sel != self.current
        lock_before = self.lock
        if switch:
            self.lock = self.L
        lock_active = self.lock > 0
        exp_qoe = 0.25 if lock_active else self.qoe(tk, sel)
        self.lock = max(0, self.lock - 1)
        self.current = sel
        if sel in REMOTES:
            self.last_remote = sel
        for c in REMOTES:
            self.hist[c].append(self.qoe(tk, c))
        self.n += 1
        return Decision(sel, regime, ground, switch, lock_active, exp_qoe,
                        strict, cond, expected)

    # -- to be overridden
    def decide(self, tk: Tick) -> Decision:
        raise NotImplementedError

    def rta_trigger(self, tk: Tick) -> bool:
        c = self.current
        if c is None or c == LOCAL:
            return False
        return self.qos(tk, c) < 2.0


class GlobalUtility(Engine):
    name = "Global Utility"
    def decide(self, tk):
        cs = self.cands(tk)
        e = {c: self.expected(tk, c) for c in cs}
        sel = self.pick(tk, e)
        return self.commit(tk, sel, "none", "utility_max", sel in REMOTES, False, e)


class QoEHysteresis(Engine):
    name = "QoE Hysteresis"
    thr = 0.25
    def _threshold(self, tk): return self.thr
    def decide(self, tk):
        cs = self.cands(tk)
        e = {c: self.expected(tk, c) for c in cs}
        if self.current is None or self.current not in e:
            sel = self.pick(tk, e)
            g = "init"
        else:
            best = self.pick(tk, e)
            sel = best if e[best] - e[self.current] > self._threshold(tk) else self.current
            g = "hysteresis_switch" if sel != self.current else "hysteresis_hold"
        return self.commit(tk, sel, "none", g, sel in REMOTES, False, e)


class QoEHysteresisRisk(QoEHysteresis):
    name = "QoE-Hysteresis+Risk"
    def _threshold(self, tk):
        m = CFG["methods"]["qoe_hysteresis_risk"]
        return m["risky_region_threshold"] if tk.overlap else m["normal_threshold"]


class UtilityRisk(Engine):
    name = "Utility+Risk"
    def decide(self, tk):
        cost = CFG["methods"]["utility_risk"]["risky_region_switch_cost"]
        cs = self.cands(tk)
        e = {c: self.expected(tk, c) for c in cs}
        s = {c: e[c] - (cost if (tk.overlap and self.current is not None
                                 and c != self.current) else 0.0) for c in cs}
        sel = self.pick(tk, s)
        return self.commit(tk, sel, "none", "utility_risk_max", sel in REMOTES, False, e)


class RTA(Engine):
    name = "RTA"
    def decide(self, tk):
        cs = self.cands(tk)
        e = {c: self.expected(tk, c) for c in cs}
        if self.current is None:
            rem = {c: e[c] for c in cs if c in REMOTES}
            sel = self.pick(tk, rem) if rem else LOCAL
            g = "init"
        elif self.current == LOCAL:
            sel, g = LOCAL, "absorbed"           # protocol 20.1: no trigger from Local
        elif self.rta_trigger(tk) or not tk.selectable(self.current):
            sel, g = LOCAL, "protection_transfer"
        else:
            sel, g = self.current, "hold"
        return self.commit(tk, sel, "none", g, False, False, e)   # issues no authority


class SUA(Engine):
    name = "SU-A"
    def _retain_in_overlap(self, tk, e): return False
    def decide(self, tk):
        thr = CFG["methods"]["su_a"]["absolute_acceptance_threshold"]
        cs = self.cands(tk)
        e = {c: self.expected(tk, c) for c in cs}
        rem = {c: e[c] for c in cs if c in REMOTES}
        if not rem:
            return self.commit(tk, LOCAL, "response", "no_remote", False, False, e)
        best = self.pick(tk, rem)
        if self._retain_in_overlap(tk, e):
            return self.commit(tk, self.current, "strict", "su_a_risk_retain", True, False, e)
        if self.admissible_value(tk, best) >= thr:
            return self.commit(tk, best, "strict", "su_a_accept", True, False, e)
        return self.commit(tk, LOCAL, "response", "su_a_abstain", False, False, e)


class SUARisk(SUA):
    name = "SU-A+Risk"
    def _retain_in_overlap(self, tk, e):
        m = CFG["methods"]["su_a_risk"]["retain_current_if_best_minus_current_leq"]
        thr = CFG["methods"]["su_a"]["absolute_acceptance_threshold"]
        if not tk.overlap or self.current not in REMOTES or self.current not in e:
            return False
        rem = {c: e[c] for c in e if c in REMOTES}
        if not rem or self.admissible_value(tk, self.current) < thr:
            return False
        return max(rem.values()) - e[self.current] <= m


def set_contract(mode: str, cond_rule: str = "retain_only", qoe_model: str = "step") -> None:
    """'protocol' = Renxi's text, literally.  'proposed' = the corrections."""
    global QOE_MODEL
    Engine.contract = mode
    Engine.cond_rule = cond_rule
    QOE_MODEL = qoe_model


class DCAS(Engine):
    """Strict branch only (protocol 10.2 / paper Sec. VI-B)."""
    name = "DCA-S"
    conditional = False

    def strict_eligible(self, tk: Tick, e: Dict[str, float]) -> List[str]:
        ok = []
        for c in REMOTES:
            if not tk.selectable(c):
                continue
            if self.qos(tk, c) < 2.0:
                continue
            if self.admissible_value(tk, c) < 0.5:
                continue
            if not self.window_full():
                continue
            if self.blocked_fraction(c) > CFG["stability"]["max_blocked_fraction_for_strict"]:
                continue
            ok.append(c)
        return ok

    def decide(self, tk):
        cs = self.cands(tk)
        e = {c: self.expected(tk, c) for c in cs}

        # warm-up: the stability window is not full, so no strict authority (20.1)
        if not self.window_full():
            if self.contract == "proposed":
                rem = {c: e[c] for c in cs if c in REMOTES}
                sel = self.pick(tk, rem) if rem else LOCAL
                return self.commit(tk, sel, "warmup", "stability_window_filling",
                                   False, False, e)
            return self.commit(tk, LOCAL, "response", "warmup_unresolved",
                               False, False, e)

        elig = self.strict_eligible(tk, e)
        if elig:
            sel = self.pick(tk, {c: e[c] for c in elig})
            # delta_RS: an alternative must BEAT the authorised incumbent by more
            # than the regime-switch hysteresis to take strict authority from it.
            drs = CFG["methods"]["dca_s"].get("regime_switch_hysteresis", 0.0)
            cur = self.current
            if (self.use_map is False and drs > 0 and cur in elig and sel != cur
                    and e[sel] - e[cur] <= drs):
                sel = cur
            return self.commit(tk, sel, "strict", "strict_authority", True, False, e)
        if self.conditional:
            d = self._conditional(tk, e)
            if d is not None:
                return d
        return self.commit(tk, LOCAL, "response", "strict_unresolved", False, False, e)


class DCAC(DCAS):
    """Strict first; contextual authority when strict is unresolved."""
    name = "DCA-C"
    conditional = True

    def _conditional(self, tk, e) -> Optional[Decision]:
        if not tk.overlap:
            return None
        # candidates that satisfy the contextual bound
        ok = [c for c in REMOTES
              if tk.selectable(c) and c in e
              and self.admissible_value(tk, c) >= 0.5
              and self.qos(tk, c) >= 2.0]              # no RTA trigger on c
        if not ok and self.cond_rule != "relaxed":
            return None
        cur = self.current
        if self.cond_rule == "relaxed":
            # Paper Sec. V "Observable Relaxed Stability": the contextual branch is
            # a RELAXED envelope, not the strict bar re-applied to the incumbent.
            # Hold the incumbent through transient dips while its WINDOWED evidence
            # stays inside the relaxed envelope; the hard protection layer
            # (availability / latency / freshness) still applies.
            inc = cur if cur in REMOTES else self.last_remote
            th = CFG["stability"]["max_blocked_fraction_relaxed"]
            if inc is None or not tk.selectable(inc):
                return None
            if self.blocked_fraction(inc) > th:
                return None
            yield_th = CFG["methods"]["dca_c"]["conditional_yield_threshold_proposed"]
            rem_ok = [c for c in REMOTES if tk.selectable(c) and c in e]
            if rem_ok and max(e[c] for c in rem_ok) - e.get(inc, 0.0) > yield_th:
                return None
            sel = inc
        elif self.cond_rule == "defensive":
            # Conditional authority = retention OR RESTORATION of the incumbent
            # remote.  Acquiring a DIFFERENT candidate always requires strict
            # authority.  This breaks the Local trap without chasing.
            inc = cur if cur in REMOTES else self.last_remote
            if inc not in ok:
                return None
            if max(e[c] for c in ok) - e[inc] > 0.25:
                return None
            sel = inc
        elif self.cond_rule == "retain_only":
            # Renxi 10.2, verbatim: conditional authority may only RETAIN.
            if cur not in ok:
                return None
            if max(e[c] for c in ok) - e[cur] > 0.25:
                return None
            sel = cur
        else:
            # acquire-or-retain, with retention as the tie-break preference
            best = self.pick(tk, {c: e[c] for c in ok})
            sel = cur if (cur in ok and e[best] - e[cur] <= 0.25) else best
        return self.commit(tk, sel, "conditional", "overlap_conditional_authority",
                           False, True, e)


class StrictReference(DCAS):
    """Retrospective, non-operational: identical strict contract on the NOISE-FREE
    map QoS.  Its per-tick strict resolution is V_t^{S,ref} in FAR/CER."""
    name = "Strict ref."
    def __init__(self, L, H, W):
        super().__init__(L, H, W, use_map=True)


METHODS = [GlobalUtility, QoEHysteresis, RTA, SUA, UtilityRisk, QoEHysteresisRisk,
           SUARisk, DCAS, DCAC]
NATIVE = ("Global Utility", "QoE Hysteresis", "RTA", "SU-A")
RISK_AWARE = ("Utility+Risk", "QoE-Hysteresis+Risk", "SU-A+Risk")

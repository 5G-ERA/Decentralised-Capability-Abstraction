"""Grounding of Observable Relaxed Stability (Principle 3): contextual risk.

Paper Sec. V-E: when strict certification cannot be claimed, or QoE is no
longer certification-authoritative, relaxed admissibility is bounded by
observable contextual risk.  The relaxed-risk vector is

    chi^R_{i,t} = [tau~, u, |d tau~/dt|, |d u/dt|, Risk^{(W)}]^T

and conditional operation is admissible only while  chi^R <= chi_bar^R
component-wise (with the context gate G_i(e_t) = 1).

Risk^{(W)} measures observable experience-context strain: boundary-region
volatility, freshness degradation, activation/handover pressure.  Tutor-note
semantics: "Risk: I am in border, I am highly risky.  The semantic map of QoE
lets you understand the problematic zone.  The prior knowledge can actually
solve the unexpected."  We therefore include a *prior* channel: a semantic
signal-quality map (built offline by the signal-mapping network application)
marks problematic zones, and the current zone risk enters Risk^{(W)} directly.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import Deque, List, Optional, Tuple


@dataclass
class RiskConfig:
    window_s: float = 10.0        # W: strain window (seconds)
    w_volatility: float = 0.40    # weight: signal/QoE volatility in the window
    w_freshness: float = 0.20     # weight: freshness degradation pressure
    w_activation: float = 0.15    # weight: activation / handover pressure
    w_zone_prior: float = 0.25    # weight: semantic-map problematic-zone prior
    volatility_ref: float = 0.15  # volatility (std of QoE signal) mapped to 1.0


class RiskEvaluator:
    """Observable contextual strain Risk^{(W)}_{i,t} for one capability."""

    def __init__(self, cfg: RiskConfig):
        self.cfg = cfg
        self._sig_hist: Deque[Tuple[float, float]] = deque()
        self._risk: float = 0.0

    def step(
        self,
        t: float,
        signal: float,
        freshness_pressure: float,
        activation_pressure: float,
        zone_prior: float,
    ) -> float:
        """All pressure inputs are governance-facing values in [0, 1];
        ``signal`` is the raw QoE-bearing signal used for volatility.
        ``zone_prior`` in [0, 1] comes from the semantic signal map
        (0 = nominal coverage, 1 = known problematic/boundary zone)."""
        cfg = self.cfg
        self._sig_hist.append((t, signal))
        while self._sig_hist and self._sig_hist[0][0] < t - cfg.window_s:
            self._sig_hist.popleft()
        vol = self._volatility()
        vol_n = min(1.0, vol / cfg.volatility_ref)
        self._risk = min(
            1.0,
            cfg.w_volatility * vol_n
            + cfg.w_freshness * min(1.0, max(0.0, freshness_pressure))
            + cfg.w_activation * min(1.0, max(0.0, activation_pressure))
            + cfg.w_zone_prior * min(1.0, max(0.0, zone_prior)),
        )
        return self._risk

    def _volatility(self) -> float:
        vals = [v for _, v in self._sig_hist]
        n = len(vals)
        if n < 2:
            return 0.0
        mean = sum(vals) / n
        return math.sqrt(sum((v - mean) ** 2 for v in vals) / (n - 1))

    @property
    def risk(self) -> float:
        return self._risk


@dataclass
class RelaxedEnvelope:
    """chi_bar^R_i = [tau_bar, u_bar, beta_tau, beta_u, R_bar] (paper Sec. V-E).
    Calibrated from boundary/stress trials, not guessed at runtime.

    persist_s: a relaxed-stability VIOLATION (RSV) requires the envelope to
    be exceeded in a SUSTAINED way.  Transient excursions are exactly what
    the relaxed regime is meant to tolerate (paper Sec. VI-C: "a one-tick
    latency spike may perturb QoE without ... violating relaxed-risk
    bounds"); hard context admissibility G_i is never subject to this
    tolerance."""
    tau_bar: float = 0.85
    u_bar: float = 0.80
    beta_tau: float = 0.30    # bound on |d tau~ / dt|  (per second)
    beta_u: float = 0.30      # bound on |d u / dt|     (per second)
    r_bar: float = 0.85       # bound on Risk^{(W)}
    persist_s: float = 1.5    # sustained-exceedance time for RSV

    def as_list(self) -> List[float]:
        return [self.tau_bar, self.u_bar, self.beta_tau, self.beta_u, self.r_bar]

    def contains(self, chi: List[float]) -> bool:
        """Component-wise chi^R <= chi_bar^R."""
        return all(c <= b + 1e-12 for c, b in zip(chi, self.as_list()))


class Differentiator:
    """Backward-difference |d(.)/dt| with clamping, for nu_tau and nu_u."""

    def __init__(self) -> None:
        self._last_t: Optional[float] = None
        self._last_v: Optional[float] = None

    def step(self, t: float, v: float) -> float:
        if self._last_t is None or t <= self._last_t:
            self._last_t, self._last_v = t, v
            return 0.0
        dv = abs(v - self._last_v) / (t - self._last_t)
        self._last_t, self._last_v = t, v
        return dv

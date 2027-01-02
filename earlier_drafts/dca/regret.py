"""Grounding of Necessary Stability (Principle 2): historical governance regret.

Paper Sec. V-B:  over a local window W the evaluator computes Regret^{(W)}_{i,t}
capturing recent governance instability (repeated switch-over, margin collapse,
delayed recovery, fallback after overconfident claims).  The regret actuator

    zeta^G_{i,t} = F^G_i(Regret^{(W)}_{i,t}, zeta^G_{i,t-1}),
    0 <= zeta^G_{i,t} <= zeta_max,

must be temporally smoothing, monotonically non-decreasing under sustained
regret, and bounded.  It then corrects both the deployability tension and the
abstraction-quality budget:

    tau~_{i,t} = clip(tau0_{i,t} + zeta^G_{i,t}, 0, tau_max)
    eps_{i,t}  = eps_base_i + lambda_G * zeta^G_{i,t}

Tutor-note semantics: "Regret: if I switch a couple of times very fast I will
have regret."  Constant switching degrades QoE, and that information is
obtainable from the governance history itself.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Deque, Tuple


@dataclass
class RegretConfig:
    window_s: float = 12.0       # W: history window (seconds)
    w_switch: float = 0.5        # weight of switch-over events in the window
    w_margin_collapse: float = 0.3   # weight of margin-collapse (MC/SU) events
    w_fallback: float = 0.2      # weight of fallback/GovernanceResponse events
    sat_events: float = 3.0      # event mass at which Regret^{(W)} saturates to 1
    # zeta_max is calibrated BELOW the relaxed envelope headroom: regret must
    # make strict certification unavailable without pushing tau~ past the
    # relaxed-stability bound (RS is the lower-authority refuge, Sec. V-E).
    zeta_max: float = 0.35       # bound zeta_max
    gain: float = 0.10           # g: attack gain of the actuator
    decay: float = 0.97          # beta: smoothing/decay per tick (temporal smoothing)


class RegretEvaluator:
    """Per-capability regret window + bounded smoothing actuator F^G_i."""

    def __init__(self, cfg: RegretConfig):
        self.cfg = cfg
        # (timestamp, kind) with kind in {"switch", "margin_collapse", "fallback"}
        self._events: Deque[Tuple[float, str]] = deque()
        self._zeta: float = 0.0
        self._regret: float = 0.0

    # ---- governance history feed (called by the governor) -----------------
    def record_event(self, t: float, kind: str) -> None:
        self._events.append((t, kind))

    # ---- window feature Regret^{(W)} ---------------------------------------
    def regret_w(self, t: float) -> float:
        cfg = self.cfg
        while self._events and self._events[0][0] < t - cfg.window_s:
            self._events.popleft()
        mass = 0.0
        for _, kind in self._events:
            if kind == "switch":
                mass += cfg.w_switch
            elif kind == "margin_collapse":
                mass += cfg.w_margin_collapse
            elif kind == "fallback":
                mass += cfg.w_fallback
        self._regret = min(1.0, mass / cfg.sat_events)
        return self._regret

    # ---- actuator F^G: bounded, smoothing, monotone under sustained regret -
    def step(self, t: float) -> float:
        cfg = self.cfg
        r = self.regret_w(t)
        # decay-plus-attack: zeta decays toward 0 when regret vanishes, and
        # rises monotonically (never above zeta_max) while regret is sustained.
        attack = cfg.gain * r
        self._zeta = min(cfg.zeta_max, cfg.decay * self._zeta + attack)
        return self._zeta

    @property
    def zeta(self) -> float:
        return self._zeta

    @property
    def last_regret(self) -> float:
        return self._regret

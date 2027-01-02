"""Capability-local evaluator L_i (paper Sec. V-A to V-C).

The evaluator encapsulates capability-specific QoE semantics.  It maps the
shared experience e_t into:

  Delta_{i,t}   local interpretation, delta_ip = d_ip(m_pt, Q_i)
  tau0_{i,t}    nominal deployability tension  alpha_i^T Delta_{i,t}
  tau~_{i,t}    regret-corrected tension       clip(tau0 + zeta, 0, tau_max)
  eps_{i,t}     abstraction budget             eps_base + lambda_G * zeta
  rhoQ_{i,t}    local QoE reserve              min(theta_tau/tau~, gamma/theta_gamma,
                                                   theta_u/u, theta_eps/eps)
  b_{i,t}       strict gate                    1{rhoQ >= 1 and G_i(e_t) = 1}
  S_{i,t}       governance score               w_gamma*gamma - w_tau*tau~
                                               - w_u*u - w_eps*eps - w_l*cost

Only the standardised claim z_{i,t} crosses the interface to the arbitrator;
the diagnostic tuple rho^diag is logged for replay/calibration but never read
by the arbitrator (claim-interface factorisation, Prop. 2).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from .regret import RegretConfig, RegretEvaluator
from .risk import Differentiator, RelaxedEnvelope, RiskConfig, RiskEvaluator
from .types import Claim, Diagnostic, RelaxedState

EPS = 1e-9


@dataclass
class StrictBoundaries:
    """Calibrated strict QoE boundary of capability i (prior knowledge,
    nominal trials, deployment-envelope analysis — paper Sec. V-C)."""
    theta_tau: float = 0.60      # max acceptable corrected tension
    theta_gamma: float = 0.40    # min acceptable governance suitability
    theta_u: float = 0.60        # max acceptable task uncertainty
    theta_eps: float = 0.45      # max acceptable abstraction budget


@dataclass
class ScoreWeights:
    """Deterministic governance-score weights (paper Sec. V-D)."""
    w_gamma: float = 1.0
    w_tau: float = 0.8
    w_u: float = 0.4
    w_eps: float = 0.4
    w_cost: float = 0.1


@dataclass
class CapabilityConfig:
    """Full per-capability configuration of L_i."""
    name: str
    # meta-attention alpha_i over the shared-experience coordinates
    # [sig, lat, loss, fresh, act]; must be >= 0 and sum to 1.
    attention: List[float] = field(default_factory=lambda: [0.35, 0.25, 0.15, 0.15, 0.10])
    boundaries: StrictBoundaries = field(default_factory=StrictBoundaries)
    weights: ScoreWeights = field(default_factory=ScoreWeights)
    regret: RegretConfig = field(default_factory=RegretConfig)
    risk: RiskConfig = field(default_factory=RiskConfig)
    envelope: RelaxedEnvelope = field(default_factory=RelaxedEnvelope)
    eps_base: float = 0.08       # eps_i^base: nominal abstraction budget
    lambda_g: float = 0.35       # lambda_G: regret->budget coupling
    tau_max: float = 1.0
    deployment_cost: float = 0.0  # optional cost/resource penalty l_{i,t}
    # hard context-admissibility limits used by G_i(e_t).  PRE-SAFETY
    # semantics (paper Sec. III-B): these sit strictly INSIDE the downstream
    # protection envelope (signal 0.10 / latency 0.90 / freshness 0.90), so
    # DCA revokes admissibility BEFORE runtime assurance is forced to act.
    hard_signal_floor: float = 0.12   # below this raw signal, not admissible
    hard_latency_ceiling: float = 0.85  # latency pressure above this, not admissible
    hard_freshness_ceiling: float = 0.85

    def __post_init__(self) -> None:
        s = sum(self.attention)
        if s <= 0:
            raise ValueError(f"{self.name}: attention weights must be positive")
        if any(a < 0 for a in self.attention):
            raise ValueError(f"{self.name}: attention weights must be >= 0")
        self.attention = [a / s for a in self.attention]
        # freeze-file support: sub-configs may arrive as plain dicts from
        # dca_params.json (make_dca passes **params); coerce to dataclasses
        for fname, ftype in (("boundaries", StrictBoundaries),
                             ("weights", ScoreWeights),
                             ("regret", RegretConfig),
                             ("risk", RiskConfig),
                             ("envelope", RelaxedEnvelope)):
            val = getattr(self, fname)
            if isinstance(val, dict):
                setattr(self, fname, ftype(**val))


class LocalEvaluator:
    """Runtime instance of L_i for one capability."""

    def __init__(self, cfg: CapabilityConfig):
        self.cfg = cfg
        self.regret = RegretEvaluator(cfg.regret)
        self.risk = RiskEvaluator(cfg.risk)
        self._dtau = Differentiator()
        self._du = Differentiator()
        self._breach_since: Optional[float] = None

    # ------------------------------------------------------------------ #
    # local interpretation Delta_i of the per-capability experience view  #
    # ------------------------------------------------------------------ #
    @staticmethod
    def _pressures(view: Dict[str, float]) -> List[float]:
        """delta_ip = d_ip(m_pt, Q_i): each coordinate is a validity *strain*
        in [0, 1] (0 = no strain on this capability's assumptions).

        The capability view carries:
          signal    raw signal quality in [0,1] (1 = perfect)  -> strain 1-signal
          latency   latency pressure in [0,1]                  -> strain as-is
          loss      packet-loss pressure in [0,1]              -> strain as-is
          freshness freshness degradation in [0,1]             -> strain as-is
          activation activation/handover pressure in [0,1]     -> strain as-is
        """
        return [
            min(1.0, max(0.0, 1.0 - view.get("signal", 1.0))),
            min(1.0, max(0.0, view.get("latency", 0.0))),
            min(1.0, max(0.0, view.get("loss", 0.0))),
            min(1.0, max(0.0, view.get("freshness", 0.0))),
            min(1.0, max(0.0, view.get("activation", 0.0))),
        ]

    def context_gate(self, view: Dict[str, float]) -> bool:
        """G_i(e_t): hard context-admissibility predicates (paper Sec. V-C)."""
        cfg = self.cfg
        if view.get("available", 1.0) < 0.5:
            return False
        if view.get("signal", 1.0) < cfg.hard_signal_floor:
            return False
        if view.get("latency", 0.0) > cfg.hard_latency_ceiling:
            return False
        if view.get("freshness", 0.0) > cfg.hard_freshness_ceiling:
            return False
        return True

    # ------------------------------------------------------------------ #
    # one evaluation tick                                                 #
    # ------------------------------------------------------------------ #
    def evaluate(
        self,
        t: float,
        view: Dict[str, float],
        u: float,
        zone_prior: float,
    ) -> tuple[Claim, Diagnostic, RelaxedState]:
        cfg = self.cfg
        delta = self._pressures(view)
        tau0 = sum(a * d for a, d in zip(cfg.attention, delta))

        # --- Principle 2 grounding: regret-corrected claim (Sec. V-B) ----
        zeta = self.regret.step(t)
        tau = min(cfg.tau_max, max(0.0, tau0 + zeta))
        eps = cfg.eps_base + cfg.lambda_g * zeta

        # governance suitability gamma: fulfilment headroom of the capability
        gamma = min(1.0, max(0.0, 1.0 - tau0))

        # --- local QoE reserve rhoQ (Sec. V-C), conservative min-ratio ---
        b = cfg.boundaries
        rho_q = min(
            b.theta_tau / max(tau, EPS),
            gamma / max(b.theta_gamma, EPS),
            b.theta_u / max(u, EPS),
            b.theta_eps / max(eps, EPS),
        )

        gate = bool(rho_q >= 1.0 and self.context_gate(view))

        # --- deterministic governance score S (Sec. V-D) -----------------
        w = cfg.weights
        score = (
            w.w_gamma * gamma
            - w.w_tau * tau
            - w.w_u * u
            - w.w_eps * eps
            - w.w_cost * cfg.deployment_cost
        )

        # --- Principle 3 grounding: relaxed-risk vector chi^R (Sec. V-E) -
        risk_w = self.risk.step(
            t,
            signal=view.get("signal", 1.0),
            freshness_pressure=view.get("freshness", 0.0),
            activation_pressure=view.get("activation", 0.0),
            zone_prior=zone_prior,
        )
        nu_tau = self._dtau.step(t, tau)
        nu_u = self._du.step(t, u)
        chi = [tau, u, nu_tau, nu_u, risk_w]
        # RSV requires SUSTAINED envelope exceedance (see RelaxedEnvelope);
        # hard context admissibility fails immediately, with no tolerance.
        inside = cfg.envelope.contains(chi)
        if inside:
            self._breach_since = None
        elif self._breach_since is None:
            self._breach_since = t
        sustained_breach = (
            self._breach_since is not None
            and t - self._breach_since >= cfg.envelope.persist_s
        )
        ctx_ok = self.context_gate(view)
        rel_gate = bool(ctx_ok and not sustained_breach)
        rel_gate_inst = bool(ctx_ok and inside)   # paper-literal indicator

        claim = Claim(
            capability=cfg.name,
            region="nominal" if rho_q >= 1.0 else "strained",
            tau=tau,
            gamma=gamma,
            u=u,
            eps=eps,
            rho_q=rho_q,
            gate=gate,
            score=score,
        )
        diag = Diagnostic(tau0=tau0, zeta=zeta, regret_w=self.regret.last_regret, risk_w=risk_w)
        relaxed = RelaxedState(chi=chi, envelope=cfg.envelope.as_list(),
                               gate=rel_gate, gate_inst=rel_gate_inst)
        return claim, diag, relaxed

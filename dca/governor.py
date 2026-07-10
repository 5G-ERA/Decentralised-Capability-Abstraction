"""Top-level DCA runtime: the observation-to-decision governance schema

    e_t -> Q_t -> Z_t -> B_t -> kappa_t -> d_t -> Log_t          (paper Sec. IV-F)

Two variants are exposed (paper Sec. VI-D):

  DCA-NS  Necessary-Stability branch only (Principle 2): local QoE reserve,
          regret-corrected uncertainty, margin certification.  When strict
          certification is unavailable it revokes authority and moves to
          GovernanceResponse.

  DCA-RR  Full Regret--Risk contract (Principles 2 + 3): all of DCA-NS, plus
          risk-bounded relaxed stability when strict certification is
          unavailable or QoE is no longer certification-authoritative.

Both variants share the same evaluators, so they coincide whenever local
reserve and strict margin certification hold.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .arbitrator import Arbitrator, ArbitratorConfig
from .evaluator import CapabilityConfig, LocalEvaluator
from .types import (
    Action,
    Claim,
    Decision,
    Kappa,
    LogRecord,
    ReasonCode,
    Regime,
    RelaxedState,
)


@dataclass
class GovernorConfig:
    capabilities: List[CapabilityConfig]
    arbitrator: ArbitratorConfig = field(default_factory=ArbitratorConfig)
    variant: str = "RR"          # "NS" or "RR"
    # capabilities exempt from strict scoring but usable as fallback target
    fallback_capability: Optional[str] = "C_local"

    def __post_init__(self) -> None:
        if self.variant not in ("NS", "RR"):
            raise ValueError("variant must be 'NS' or 'RR'")
        self.arbitrator.fallback_capability = self.fallback_capability
        # DCA-NS has no relaxed regime: the arbitrator skips the Principle 3
        # branch entirely (and never emits RS/RSV codes).
        self.arbitrator.relaxed_enabled = self.variant == "RR"


class DcaGovernor:
    """Executable DCA substrate instance."""

    def __init__(self, cfg: GovernorConfig):
        self.cfg = cfg
        self.evaluators: Dict[str, LocalEvaluator] = {
            c.name: LocalEvaluator(c) for c in cfg.capabilities
        }
        self.arbitrator = Arbitrator(cfg.arbitrator)
        self.active: Optional[str] = None
        self.logs: List[LogRecord] = []
        self._last_eta: Optional[ReasonCode] = None

    # ------------------------------------------------------------------ #
    def tick(
        self,
        t: float,
        views: Dict[str, Dict[str, float]],
        u: Dict[str, float],
        zone_prior: float,
    ) -> LogRecord:
        """One governance tick.

        views       per-capability experience view (signal, latency, loss,
                    freshness, activation, available), all in [0, 1]
        u           per-capability task-level uncertainty u_{i,t}
        zone_prior  semantic-map problematic-zone prior at the robot's
                    current position, in [0, 1]
        """
        claims: Dict[str, Claim] = {}
        relaxed: Dict[str, RelaxedState] = {}
        diags = {}
        for name, ev in self.evaluators.items():
            view = views.get(name)
            if view is None:
                continue
            claim, diag, rel = ev.evaluate(t, view, u.get(name, 0.1), zone_prior)
            claims[name] = claim
            relaxed[name] = rel
            diags[name] = diag

        decision, kappa = self.arbitrator.decide(claims, relaxed, self.active)

        # ---- feed governance history back into the regret evaluators ----
        self._record_history(t, decision, kappa, claims)

        # ---- apply the decision to the active deployment -----------------
        if decision.action in (Action.KEEP, Action.SWITCH) and decision.target:
            self.active = decision.target
        elif decision.action is Action.FALLBACK and decision.target:
            self.active = decision.target
        # help/defer/insufficient leave `active` unchanged; the executor
        # layer is responsible for actually pausing deployment.

        rec = LogRecord(
            t=t,
            experience={},   # filled by the caller if a shared e_t is logged
            qoe={k: dict(v) for k, v in views.items()},
            claims={
                k: {
                    **claims[k].to_dict(),
                    "diag": diags[k].to_dict(),
                    "relaxed": relaxed[k].to_dict(),
                }
                for k in claims
            },
            kappa=kappa.to_dict(),
            decision=decision.to_dict(),
        )
        self.logs.append(rec)
        self._last_eta = kappa.eta
        return rec

    # ------------------------------------------------------------------ #
    def _record_history(self, t: float, decision: Decision, kappa: Kappa,
                        claims: Dict[str, Claim]) -> None:
        """Governance events feed Regret^{(W)} (paper Sec. V-B): switch-over,
        margin collapse, fallback.  Switch/fallback events are charged to the
        capability that was ACTIVE when the event occurred (its claim proved
        overconfident); a margin collapse implicates ALL strict candidates of
        the collapsed arbitration symmetrically — charging only the active
        one would fabricate a score asymmetry out of a symmetric tie and let
        self-generated regret 'certify' the other candidate."""
        # margin collapse (eta=MC/SU in GR, or r_dca<=1 carried into RS):
        # charge every strict-gated candidate of this tick.
        if kappa.eta in (ReasonCode.MC, ReasonCode.SU) or (
            kappa.r_dca is not None and kappa.r_dca <= 1.0
        ):
            for name, claim in claims.items():
                if claim.gate:
                    ev_i = self.evaluators.get(name)
                    if ev_i is not None:
                        ev_i.regret.record_event(t, "margin_collapse")

        charged = self.active
        if charged is None:
            return
        ev = self.evaluators.get(charged)
        if ev is None:
            return
        if decision.action is Action.SWITCH:
            ev.regret.record_event(t, "switch")
            # the target also inherits mild instability pressure: entering a
            # capability during churn is part of the same oscillation.
            tgt = self.evaluators.get(decision.target or "")
            if tgt is not None:
                tgt.regret.record_event(t, "switch")
        if decision.action in (Action.FALLBACK, Action.HELP, Action.INSUFFICIENT):
            ev.regret.record_event(t, "fallback")

    # ------------------------------------------------------------------ #
    # governance-facing status used by the benchmark metrics               #
    # ------------------------------------------------------------------ #
    def asserts_certified(self) -> bool:
        """True while the mechanism claims STRICT certified deployability.
        Used by the False Certification Rate metric (paper Sec. VI-F)."""
        return self._last_eta in (ReasonCode.CM, ReasonCode.CS)

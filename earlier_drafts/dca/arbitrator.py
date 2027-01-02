"""Global arbitrator A over standardised deployability claims.

Implements the fixed runtime priority order (paper Sec. V-G):

  1. certified strict governance for multiple strict candidates
     (Principle 2 / Algorithm 1: margin certification, R_DCA > 1)
  2. calibrated acceptance for a single strict candidate
  3. relaxed admissibility when strict certification is unavailable
     (Principle 3 / Algorithm 2: risk-bounded relaxed stability)
  4. GovernanceResponse when no admissible capability remains

The arbitrator reads ONLY the standardised claims (and relaxed gates), never
the diagnostic tuples — claim-interface factorisation (Prop. 2).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional, Tuple

from .types import Action, Claim, Decision, Kappa, ReasonCode, Regime, RelaxedState


@dataclass
class ArbitratorConfig:
    l_g: float = 1.0             # L_G: calibrated score-sensitivity (Lipschitz) bound
    # theta_S: single-candidate score floor, calibrated from BOUNDARY stress
    # trials (paper Sec. V-D: single-candidate limits come from prior
    # knowledge, nominal trials and boundary-region stress trials).  It sits
    # ABOVE the boundary-region score range, so an oscillation extreme in the
    # hover zone cannot certify a single marginal candidate (CS), while
    # nominal operation (S ~ 0.6-0.7) and a healthy crossing handoff target
    # (S ~ 0.4-0.5) certify comfortably.
    theta_s: float = 0.30        # theta_S: single-candidate score floor
    # single-candidate budget ceiling theta_eps is per-capability
    # (taken from the claim's own calibrated boundary via the evaluator);
    # this global ceiling is a conservative fallback:
    theta_eps_single: float = 0.45
    # GovernanceResponse policy: preferred action when a local fallback
    # capability exists / does not exist.
    fallback_capability: Optional[str] = "C_local"
    # Principle 3 branch enabled (False for the DCA-NS variant, which has no
    # relaxed regime and therefore never emits RS/RSV).
    relaxed_enabled: bool = True
    # RS re-selection hysteresis delta_RS: under relaxed stability the
    # defensive selection is argmin tau~, re-applied per tick, but a handoff
    # from the active capability requires tension DOMINANCE by delta_RS.
    # CALIBRATION RULE (Phase 1, boundary stress trials): delta_RS must sit
    # ABOVE the observed boundary-oscillation tension swing, so that
    # anti-phase flicker can never justify a relaxed handoff; only a
    # sustained, dominant tension gap can.  For the synthetic set the swing
    # reaches ~0.31, hence 0.35.  delta_RS = 0 recovers the paper's literal
    # per-tick argmin.
    rs_hysteresis: float = 0.35


class Arbitrator:
    """Deterministic arbitrator: claims -> (Decision, Kappa)."""

    def __init__(self, cfg: ArbitratorConfig):
        self.cfg = cfg
        # Sticky GovernanceResponse: once governance has declared that no
        # capability is admissible (GR), it re-authorises deployment only
        # through STRICT certification (CM/CS), never through marginal
        # relaxed admissibility.  Relaxed stability is a continuity regime
        # for an already-deployed capability (paper Sec. V-E: "degraded
        # continuity ... while seeking a certified alternative"), not a
        # re-entry path from fallback.
        self._in_gr: bool = False

    # ------------------------------------------------------------------ #
    def decide(
        self,
        claims: Dict[str, Claim],
        relaxed: Dict[str, RelaxedState],
        active: Optional[str],
    ) -> Tuple[Decision, Kappa]:
        """One arbitration tick.

        ``active`` is the currently deployed capability (None at start-up).
        Returns the governance decision d_t and the certification summary
        kappa_t.  Switch/keep semantics: keep if i* == active, else switch.
        """
        cfg = self.cfg
        strict = {k: c for k, c in claims.items() if c.gate}
        # Sticky-GR exit condition: local strict admissibility recovered
        # (non-empty strict set = reserve + context gates hold again).  This
        # is claim-level evidence, not certification, so a margin-collapsed
        # pair of healthy candidates exits GR into the normal priority order
        # (avoiding the tied-margin fallback deadlock) while marginal
        # relaxed-only admissibility does NOT re-authorise deployment.
        if self._in_gr and strict:
            self._in_gr = False
        if self._in_gr:
            relaxed = {
                k: RelaxedState(chi=st.chi, envelope=st.envelope,
                                gate=False, gate_inst=st.gate_inst)
                for k, st in relaxed.items()
            }

        # ---------- 1. multi-candidate strict: margin certification ------
        if len(strict) >= 2:
            ranked = sorted(strict.values(), key=lambda c: c.score, reverse=True)
            best, second = ranked[0], ranked[1]
            mu = best.score - second.score
            denom = cfg.l_g * max(
                best.eps + c.eps for c in ranked[1:]
            )
            r_dca = mu / denom if denom > 0 else float("inf")
            if r_dca > 1.0:
                self._in_gr = False
                dec = self._keep_or_switch(best.capability, active)
                return dec, Kappa(best.capability, mu, r_dca, ReasonCode.CM, Regime.STRICT)
            # margin collapse: strict certification unavailable
            return self._relaxed_or_govresp(
                claims, relaxed, active, mu=mu, r_dca=r_dca, collapse=ReasonCode.MC
            )

        # ---------- 2. single strict candidate: calibrated limits --------
        if len(strict) == 1:
            (name, c) = next(iter(strict.items()))
            if c.score >= cfg.theta_s and c.eps <= cfg.theta_eps_single:
                self._in_gr = False
                dec = self._keep_or_switch(name, active)
                return dec, Kappa(name, None, None, ReasonCode.CS, Regime.STRICT)
            return self._relaxed_or_govresp(
                claims, relaxed, active, mu=None, r_dca=None, collapse=ReasonCode.SU
            )

        # ---------- 3./4. no strict candidate ----------------------------
        return self._relaxed_or_govresp(
            claims, relaxed, active, mu=None, r_dca=None, collapse=None
        )

    # ------------------------------------------------------------------ #
    def _relaxed_or_govresp(
        self,
        claims: Dict[str, Claim],
        relaxed: Dict[str, RelaxedState],
        active: Optional[str],
        mu: Optional[float],
        r_dca: Optional[float],
        collapse: Optional[ReasonCode],
    ) -> Tuple[Decision, Kappa]:
        """Principle 3 branch: relaxed admissibility, else GovernanceResponse.

        Under Observable Relaxed Stability margin-certified scoring is
        suspended; among relaxed-admissible candidates DCA adopts the
        DEFENSIVE rule  i* = argmin tau~  (paper Sec. V-E)."""
        rel = {}
        if self.cfg.relaxed_enabled:
            rel = {
                k: claims[k]
                for k, st in relaxed.items()
                if st.gate and k in claims
            }
        if rel:
            # Defensive rule (paper Sec. V-E): i* = argmin tau~ over the
            # relaxed set, re-evaluated per tick.  A handoff away from a
            # still-admissible ACTIVE capability additionally requires
            # tension dominance by delta_RS (rs_hysteresis) — argmin with a
            # calibrated stability band.  delta_RS = 0 is the paper's
            # literal rule; the band suppresses boundary micro-chattering
            # without abandoning the argmin selection.
            best = min(rel.values(), key=lambda c: c.tau)
            if (
                active in rel
                and best.capability != active
                and rel[active].tau - best.tau < self.cfg.rs_hysteresis
            ):
                best = rel[active]
            dec = self._keep_or_switch(best.capability, active)
            # the collapse code (MC/SU) is overridden by the operative
            # regime code RS in eta_t; the collapse is visible in the log
            # through mu/r_dca and the regime transition itself.
            return dec, Kappa(best.capability, mu, r_dca, ReasonCode.RS, Regime.RS)

        # ---------- GovernanceResponse (Sec. V-F) ------------------------
        # Reason-code precedence: a strict-arbitration collapse (MC/SU) is
        # the operative reason when present; otherwise a relaxed-stability
        # violation (RSV, only meaningful when the relaxed regime exists);
        # otherwise no admissible capability (NA).
        if collapse is not None:
            eta = collapse
        elif self.cfg.relaxed_enabled and self._any_envelope_violation(relaxed):
            eta = ReasonCode.RSV
        else:
            eta = ReasonCode.NA
        self._in_gr = True
        fb = self.cfg.fallback_capability
        if fb is not None:
            # fallback is a GovernanceResponse target (D_govresp), not a
            # scored candidate: it needs no claim to be invoked.
            return Decision(Action.FALLBACK, fb), Kappa(None, mu, r_dca, eta, Regime.GR)
        return Decision(Action.HELP), Kappa(None, mu, r_dca, eta, Regime.GR)

    @staticmethod
    def _any_envelope_violation(relaxed: Dict[str, RelaxedState]) -> bool:
        """True if some capability was context-admissible but violated its
        relaxed-risk envelope (RSV), as opposed to nothing being admissible
        at all (NA)."""
        for st in relaxed.values():
            if not st.gate and any(
                c > b + 1e-12 for c, b in zip(st.chi, st.envelope)
            ):
                return True
        return False

    @staticmethod
    def _keep_or_switch(target: str, active: Optional[str]) -> Decision:
        if active is not None and target == active:
            return Decision(Action.KEEP, target)
        return Decision(Action.SWITCH, target)

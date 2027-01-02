"""Core data types of the DCA runtime contract.

Every structure here maps one-to-one to an object defined in the paper
"Decentralised Capability Abstraction: A Computational Governance Substrate
for Validity-Aware Connected Intelligence", Section V (runtime contract):

  - Claim          <-> z_{i,t} = <r, tau~, gamma, u, eps, rhoQ, b, S>   (Sec. V-A)
  - Diagnostic     <-> rho^diag_{i,t} = <tau0, zeta, Regret^W, Risk^W>  (Sec. V-A)
  - Kappa          <-> kappa_t = <i*, mu, R_DCA, eta, q>               (Sec. V-F)
  - LogRecord      <-> Log_t = <t, e_t, Q_t, C_t, kappa_t, d_t>        (Sec. V-F)
  - ReasonCode     <-> eta_t in {CM, CS, MC, SU, RS, RSV, NA}          (Sec. V-F)
  - Decision       <-> D_gov = {keep, switch(i), fallback, help,
                                defer, insufficient} + GovernanceResponse
                       extras {evidence, refine}                       (Sec. III-C, V-F)
  - Regime         <-> q_t in {strict, RS, GR}                         (Sec. V-F)
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Dict, List, Optional


class Regime(str, Enum):
    """Runtime governance regime q_t (paper Sec. V-F)."""
    STRICT = "strict"   # margin-certified strict governance (Principle 2)
    RS = "RS"           # observable relaxed stability (Principle 3)
    GR = "GR"           # GovernanceResponse branch


class ReasonCode(str, Enum):
    """Deterministic reason codes eta_t (paper Sec. V-F)."""
    CM = "CM"     # certified margin (multi-candidate strict, R_DCA > 1)
    CS = "CS"     # certified single candidate (calibrated single-candidate limits)
    MC = "MC"     # margin collapse (multi-candidate strict, R_DCA <= 1)
    SU = "SU"     # single candidate uncertified (limits violated)
    RS = "RS"     # relaxed stability (conditional operation inside risk envelope)
    RSV = "RSV"   # relaxed-stability violation (envelope exceeded)
    NA = "NA"     # no admissible capability


class Action(str, Enum):
    """Governance actions in D_gov (paper Sec. III-C) plus the
    GovernanceResponse-only extensions (paper Sec. V-F)."""
    KEEP = "keep"
    SWITCH = "switch"
    FALLBACK = "fallback"
    HELP = "help"
    DEFER = "defer"
    INSUFFICIENT = "insufficient"
    # GovernanceResponse-only extras (D_govresp):
    EVIDENCE = "evidence"
    REFINE = "refine"


@dataclass
class Decision:
    """Governance decision d_t.  ``target`` identifies switch(i) targets and,
    for keep, the retained capability."""
    action: Action
    target: Optional[str] = None

    def to_dict(self) -> dict:
        return {"action": self.action.value, "target": self.target}


@dataclass
class Claim:
    """Standard deployability claim z_{i,t} exposed by local evaluator L_i.

    Fields (paper Sec. V-A):
      region   r_{i,t}      local semantic region label
      tau      tau~_{i,t}   runtime (regret-corrected) deployability tension
      gamma    gamma_{i,t}  governance suitability
      u        u_{i,t}      task-level uncertainty
      eps      eps_{i,t}    runtime abstraction-quality budget
      rho_q    rhoQ_{i,t}   local QoE reserve ratio
      gate     b_{i,t}      strict gate (local reserve AND context admissibility)
      score    S_{i,t}      deterministic governance score
    """
    capability: str
    region: str
    tau: float
    gamma: float
    u: float
    eps: float
    rho_q: float
    gate: bool
    score: float

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Diagnostic:
    """Diagnostic tuple rho^diag_{i,t} (logged, never read by the arbitrator)."""
    tau0: float                  # nominal QoE-derived tension alpha_i^T Delta_i
    zeta: float                  # regret actuator zeta^G_{i,t}
    regret_w: float              # Regret^{(W)}_{i,t}
    risk_w: float                # Risk^{(W)}_{i,t}

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class RelaxedState:
    """Relaxed-stability bookkeeping for capability i (paper Sec. V-E):
    chi^R vector, envelope comparison, and the relaxed gate b^rel.

    ``gate`` is the OPERATIVE gate (with the calibrated sustained-exceedance
    filter T_RSV applied to envelope breaches); ``gate_inst`` is the paper's
    instantaneous indicator 1{G_i(e)=1 and chi <= envelope}, logged so replay
    audits can compare both."""
    chi: List[float]             # [tau~, u, |dtau~/dt|, |du/dt|, Risk^W]
    envelope: List[float]        # chi_bar^R_i
    gate: bool                   # operative gate (sustained-exceedance filtered)
    gate_inst: bool = True       # instantaneous paper-literal indicator

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Kappa:
    """Governance-certification summary kappa_t (paper Sec. V-F)."""
    selected: Optional[str]      # i*
    mu: Optional[float]          # arbitration margin mu_t (None if undefined)
    r_dca: Optional[float]       # robustness ratio R_DCA (None if undefined)
    eta: ReasonCode              # reason code
    regime: Regime               # q_t

    def to_dict(self) -> dict:
        return {
            "selected": self.selected,
            "mu": self.mu,
            "r_dca": self.r_dca,
            "eta": self.eta.value,
            "regime": self.regime.value,
        }


@dataclass
class LogRecord:
    """Replayable record Log_t = <t, e_t, Q_t, C_t, kappa_t, d_t>."""
    t: float
    experience: Dict[str, float]                 # e_t (governance-facing coordinates)
    qoe: Dict[str, Dict[str, float]]             # Q_t: per-capability fulfilment evidence
    claims: Dict[str, dict]                      # C_t: z_{i,t} (+ diagnostics + relaxed state)
    kappa: dict                                  # kappa_t
    decision: dict                               # d_t
    extras: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)

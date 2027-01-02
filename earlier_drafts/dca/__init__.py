"""Decentralised Capability Abstraction (DCA) — runtime governance substrate.

Executable grounding of the paper "Decentralised Capability Abstraction: A
Computational Governance Substrate for Validity-Aware Connected Intelligence"
(Section V runtime contract, Section VI boundary-region benchmark).

Modules:
  types       claim / kappa / decision / reason-code / log structures
  regret      Principle 2 grounding: Regret^{(W)} + bounded actuator zeta^G
  risk        Principle 3 grounding: Risk^{(W)}, chi^R, relaxed envelopes
  evaluator   capability-local evaluator L_i (claims, reserve, gates, scores)
  arbitrator  global arbitrator A (strict -> single -> relaxed -> GovResponse)
  governor    the e->Q->Z->B->kappa->d->Log schema; DCA-NS and DCA-RR variants
  baselines   GlobalUtility, QoSHysteresis, RuntimeAssurance
  metrics     PHR / MOS / FCR exactly as defined in Sec. VI-F
  replay      stream schema (sim <-> benchmark contract) + JSONL logs
"""
from .arbitrator import Arbitrator, ArbitratorConfig
from .evaluator import CapabilityConfig, LocalEvaluator, ScoreWeights, StrictBoundaries
from .governor import DcaGovernor, GovernorConfig
from .regret import RegretConfig, RegretEvaluator
from .risk import RelaxedEnvelope, RiskConfig, RiskEvaluator
from .types import Action, Claim, Decision, Kappa, LogRecord, ReasonCode, Regime

__version__ = "0.1.0"
__all__ = [
    "Arbitrator", "ArbitratorConfig", "CapabilityConfig", "LocalEvaluator",
    "ScoreWeights", "StrictBoundaries", "DcaGovernor", "GovernorConfig",
    "RegretConfig", "RegretEvaluator", "RelaxedEnvelope", "RiskConfig",
    "RiskEvaluator", "Action", "Claim", "Decision", "Kappa", "LogRecord",
    "ReasonCode", "Regime",
]

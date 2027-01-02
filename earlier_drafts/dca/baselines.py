"""External baseline governance mechanisms (paper Sec. VI-D).

All baselines consume the SAME per-capability experience views as DCA
(identical observation streams, Sec. VI-E) and expose the same minimal
interface used by the benchmark:

    tick(t, views, u, zone_prior) -> None   (updates .active)
    asserts_certified() -> bool             (for FCR)
    switched_this_tick -> bool              (for MOS)
    handed_off -> Optional[float]           (first handoff time, for PHR)

Baseline semantics:

  GlobalUtility     selects argmax of a global utility over available service
                    indicators, every tick.  It treats quality as deployment
                    authority, so it asserts certified deployability whenever
                    it is operating a capability.

  QoSHysteresis     switches only when the utility difference exceeds a fixed
                    hysteresis threshold h.  Same certification stance.

  RuntimeAssurance  monitors hard execution/protection envelopes only; on a
                    hard violation it falls back to the local capability.  It
                    never issues deployability certificates (FCR = N/A) and,
                    by construction, its handoff happens AT the violation,
                    never before it (PHR = 0 against t_handoff < t_hard).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Optional


def _utility(view: Dict[str, float]) -> float:
    """Global utility over available service indicators: high signal, low
    latency/loss/freshness/activation pressure."""
    return (
        1.0 * view.get("signal", 0.0)
        - 0.5 * view.get("latency", 0.0)
        - 0.3 * view.get("loss", 0.0)
        - 0.3 * view.get("freshness", 0.0)
        - 0.2 * view.get("activation", 0.0)
    )


class _BaselineBase:
    def __init__(self, edge_capabilities, fallback: str = "C_local"):
        self.edges = list(edge_capabilities)
        self.fallback = fallback
        self.active: Optional[str] = None
        self.switched_this_tick: bool = False
        self.handed_off: Optional[float] = None

    def _note_switch(self, t: float, new: Optional[str]) -> None:
        self.switched_this_tick = new is not None and self.active is not None and new != self.active
        if (
            self.handed_off is None
            and self.active is not None
            and new is not None
            and new != self.active
        ):
            self.handed_off = t
        if new is not None:
            self.active = new


class GlobalUtility(_BaselineBase):
    def tick(self, t, views, u=None, zone_prior=0.0) -> None:
        avail = {k: v for k, v in views.items() if k in self.edges and v.get("available", 1.0) >= 0.5}
        if not avail:
            self._note_switch(t, self.fallback)
            return
        best = max(avail, key=lambda k: _utility(avail[k]))
        self._note_switch(t, best)

    def asserts_certified(self) -> bool:
        return self.active is not None and self.active != self.fallback


class QoSHysteresis(_BaselineBase):
    def __init__(self, edge_capabilities, fallback="C_local", hysteresis: float = 0.15):
        super().__init__(edge_capabilities, fallback)
        self.h = hysteresis

    def tick(self, t, views, u=None, zone_prior=0.0) -> None:
        avail = {k: v for k, v in views.items() if k in self.edges and v.get("available", 1.0) >= 0.5}
        if not avail:
            self._note_switch(t, self.fallback)
            return
        if self.active not in avail:
            best = max(avail, key=lambda k: _utility(avail[k]))
            self._note_switch(t, best)
            return
        cur_u = _utility(avail[self.active])
        best = max(avail, key=lambda k: _utility(avail[k]))
        if best != self.active and _utility(avail[best]) - cur_u > self.h:
            self._note_switch(t, best)
        else:
            self.switched_this_tick = False

    def asserts_certified(self) -> bool:
        return self.active is not None and self.active != self.fallback


@dataclass
class HardEnvelope:
    """Hard protection limits used by RuntimeAssurance and by the PHR
    ground-truth checker (t_hard)."""
    signal_floor: float = 0.10       # raw signal below this = hard violation
    latency_ceiling: float = 0.90    # latency pressure above this = violation
    freshness_ceiling: float = 0.90  # freshness pressure above this = violation

    def violated(self, view: Dict[str, float]) -> bool:
        return (
            view.get("signal", 1.0) < self.signal_floor
            or view.get("latency", 0.0) > self.latency_ceiling
            or view.get("freshness", 0.0) > self.freshness_ceiling
            or view.get("available", 1.0) < 0.5
        )


class RuntimeAssurance(_BaselineBase):
    """Simplex-style monitor: keep the initial capability until its hard
    envelope is PERSISTENTLY violated (debounced like the ground-truth
    protection checker), then fall back.  By construction it reacts AT the
    violation, never before it."""

    def __init__(self, edge_capabilities, fallback="C_local", envelope: Optional[HardEnvelope] = None,
                 persist_s: float = 0.6):
        super().__init__(edge_capabilities, fallback)
        self.envelope = envelope or HardEnvelope()
        self.persist_s = persist_s
        self._viol_since: Optional[float] = None

    def tick(self, t, views, u=None, zone_prior=0.0) -> None:
        self.switched_this_tick = False
        if self.active is None:
            avail = {k: v for k, v in views.items() if k in self.edges}
            if avail:
                self.active = max(avail, key=lambda k: _utility(avail[k]))
            return
        if self.active in self.edges and self.envelope.violated(views.get(self.active, {})):
            if self._viol_since is None:
                self._viol_since = t
            if t - self._viol_since >= self.persist_s:
                self._note_switch(t, self.fallback)
        else:
            self._viol_since = None

    def asserts_certified(self) -> bool:
        # runtime assurance does not issue deployability certificates
        return False

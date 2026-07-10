"""Contract invariants of the DCA runtime (paper Sec. IV-V).

Run:  python3 tests/test_contract.py      (stdlib only, no pytest needed)
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dca import CapabilityConfig, DcaGovernor, GovernorConfig, ReasonCode, Regime  # noqa: E402

EDGES = ("C_edge_A", "C_edge_B")


def make(variant="RR"):
    return DcaGovernor(GovernorConfig(
        capabilities=[CapabilityConfig(name=e) for e in EDGES],
        variant=variant,
    ))


def view(sig, lat=0.05, loss=0.02, fresh=0.05, act=0.05, avail=1.0):
    return {"signal": sig, "latency": lat, "loss": loss,
            "freshness": fresh, "activation": act, "available": avail}


def run_ticks(gov, specs, u_val=0.2):
    """specs: list of (view_A, view_B, zone_prior); returns records."""
    recs = []
    for k, (va, vb, zp) in enumerate(specs):
        views = {"C_edge_A": va, "C_edge_B": vb}
        u = {c: u_val for c in views}
        recs.append(gov.tick(k * 0.2, views, u, zp))
    return recs


def test_certified_margin_when_clearly_dominant():
    """A clearly dominant healthy candidate must be certified (CM), and the
    certification must satisfy R_DCA > 1 (Prop. 4)."""
    gov = make()
    recs = run_ticks(gov, [(view(0.95), view(0.45, lat=0.5, fresh=0.4), 0.0)] * 10)
    last = recs[-1].kappa
    assert last["eta"] == "CM", last
    assert last["r_dca"] is not None and last["r_dca"] > 1.0, last
    assert recs[-1].decision["target"] == "C_edge_A"
    print("ok  certified margin (CM) with R_DCA > 1")


def test_margin_collapse_never_asserts_strict():
    """Two nearly identical candidates -> margin ~ 0 -> no strict assertion
    (Necessary Stability rejects uncertifiable arbitration); the collapse
    must be OBSERVABLE (eta=MC in GR, or r_dca<=1 carried into RS)."""
    gov = make()
    recs = run_ticks(gov, [(view(0.60), view(0.60), 0.5)] * 10)
    for r in recs:
        if r.kappa["eta"] in ("CM",):
            mu = r.kappa["mu"]
            rd = r.kappa["r_dca"]
            assert rd is not None and rd > 1.0, (mu, rd)
    last = recs[-1].kappa
    assert last["eta"] != "CM", last
    collapse_visible = any(
        r.kappa["eta"] in ("MC", "SU")
        or (r.kappa["r_dca"] is not None and r.kappa["r_dca"] <= 1.0)
        for r in recs
    )
    assert collapse_visible, "margin collapse never surfaced in kappa"
    print("ok  margin collapse never certified as CM (and is observable)")


def test_ns_reason_codes_reachable_and_no_rsv():
    """DCA-NS: a strict margin collapse must log eta=MC (reachable reason
    codes), and NS must NEVER emit RS or RSV (it has no relaxed regime)."""
    gov = make("NS")
    recs = run_ticks(gov, [(view(0.60), view(0.60), 0.5)] * 15)
    etas = [r.kappa["eta"] for r in recs]
    assert "MC" in etas, etas
    assert all(e not in ("RS", "RSV") for e in etas), etas
    print("ok  NS logs MC on collapse and never emits RS/RSV")


def test_reserve_violation_excludes_candidate():
    """rho_Q < 1 must exclude a capability from the strict set: with the
    other candidate healthy, selection must go there (CS)."""
    gov = make()
    bad = view(0.15, lat=0.7, loss=0.5, fresh=0.6)     # deep strain
    good = view(0.92)
    recs = run_ticks(gov, [(bad, good, 0.2)] * 10)
    last = recs[-1]
    assert last.kappa["eta"] in ("CS", "CM"), last.kappa
    assert last.decision["target"] == "C_edge_B"
    claims = last.claims
    assert claims["C_edge_A"]["rho_q"] < 1.0
    assert claims["C_edge_B"]["rho_q"] >= 1.0
    print("ok  local QoE reserve excludes strained candidate")


def test_ns_goes_to_govresp_rr_goes_relaxed():
    """When strict certification is unavailable but conditions are inside the
    relaxed envelope, DCA-RR enters RS while DCA-NS escalates to
    GovernanceResponse (paper Sec. VI-D divergence)."""
    marginal = [(view(0.55, lat=0.35, fresh=0.3), view(0.55, lat=0.35, fresh=0.3), 0.8)] * 20
    ns_recs = run_ticks(make("NS"), marginal)
    rr_recs = run_ticks(make("RR"), marginal)
    assert any(r.kappa["regime"] == "GR" for r in ns_recs), "NS never reached GovernanceResponse"
    assert all(r.kappa["regime"] != "RS" for r in ns_recs), "NS must not use the relaxed branch"
    assert any(r.kappa["regime"] == "RS" for r in rr_recs), "RR never used relaxed stability"
    print("ok  NS -> GovernanceResponse, RR -> relaxed stability")


def test_rs_no_chatter():
    """Under RS, a handoff away from a relaxed-admissible active capability
    requires tension DOMINANCE by delta_RS: small oscillations must not
    produce switches inside consecutive RS ticks (transitions through the
    certified strict path are legitimate and allowed)."""
    gov = make("RR")
    # establish an active capability first
    run_ticks(gov, [(view(0.9), view(0.5, lat=0.5), 0.0)] * 5)
    # marginal oscillation: alternate which candidate looks better
    recs = []
    for k in range(40):
        a, b = (0.62, 0.48) if (k // 5) % 2 == 0 else (0.48, 0.62)
        recs += run_ticks(gov, [(view(a, lat=0.30, fresh=0.25), view(b, lat=0.30, fresh=0.25), 0.9)])
    rs_switches = sum(
        1
        for prev, cur in zip(recs, recs[1:])
        if prev.kappa["regime"] == "RS"
        and cur.kappa["regime"] == "RS"
        and cur.decision["action"] == "switch"
    )
    n_rs = sum(1 for r in recs if r.kappa["regime"] == "RS")
    assert rs_switches == 0, f"{rs_switches} switches inside consecutive RS ticks"
    print(f"ok  no chatter inside RS ({n_rs} RS ticks, 0 intra-RS switches)")


def test_gr_sticky_until_strict():
    """After GovernanceResponse, re-authorisation requires strict
    certification; marginal admissibility must not re-deploy an edge."""
    gov = make("RR")
    # force GR: both capabilities inadmissible (available=0)
    run_ticks(gov, [(view(0.5, avail=0.0), view(0.5, avail=0.0), 0.9)] * 5)
    assert gov.logs[-1].kappa["regime"] == "GR"
    # relaxed-admissible but NOT strict (u above theta_u): must remain GR
    # (marginal relaxed admissibility is not a re-entry path from fallback)
    recs = run_ticks(gov, [(view(0.55, lat=0.35), view(0.55, lat=0.35), 0.9)] * 5, u_val=0.7)
    assert all(r.kappa["regime"] == "GR" for r in recs), [r.kappa for r in recs]
    # now a clearly certifiable candidate: strict exit allowed
    recs = run_ticks(gov, [(view(0.97), view(0.3, lat=0.6, fresh=0.5), 0.0)] * 30)
    assert any(r.kappa["regime"] == "strict" for r in recs), "never exited GR on strict evidence"
    print("ok  GovernanceResponse sticky until strict certification")


def test_regret_monotone_bounded():
    """The regret actuator is bounded by zeta_max and non-decreasing under
    sustained regret (paper Sec. V-B)."""
    from dca.regret import RegretConfig, RegretEvaluator
    ev = RegretEvaluator(RegretConfig())
    zs = []
    for k in range(100):
        t = k * 0.2
        ev.record_event(t, "switch")
        zs.append(ev.step(t))
    assert all(z2 >= z1 - 1e-12 for z1, z2 in zip(zs, zs[1:])), "not monotone under sustained regret"
    assert max(zs) <= RegretConfig().zeta_max + 1e-12, "exceeded zeta_max"
    print(f"ok  regret actuator bounded ({max(zs):.3f} <= zeta_max) and monotone under sustained regret")


def test_hard_gate_immediate_no_persistence():
    """Hard context admissibility (G_i) must fail immediately; the RSV
    persistence tolerance applies only to the chi envelope."""
    gov = make("RR")
    run_ticks(gov, [(view(0.9), view(0.4, lat=0.6), 0.0)] * 5)
    recs = run_ticks(gov, [(view(0.9, avail=0.0), view(0.4, lat=0.6, avail=0.0), 0.0)] * 1)
    assert recs[-1].kappa["regime"] == "GR", recs[-1].kappa
    print("ok  hard gate fails immediately (no persistence tolerance)")


def test_replay_determinism():
    """Same stream in -> identical decision/kappa sequence out."""
    specs = [(view(0.9 - 0.02 * k, lat=0.02 * k), view(0.3 + 0.02 * k), min(1.0, 0.05 * k)) for k in range(40)]
    r1 = run_ticks(make("RR"), specs)
    r2 = run_ticks(make("RR"), specs)
    for a, b in zip(r1, r2):
        assert a.kappa == b.kappa and a.decision == b.decision
    print("ok  replay determinism")


if __name__ == "__main__":
    test_certified_margin_when_clearly_dominant()
    test_margin_collapse_never_asserts_strict()
    test_ns_reason_codes_reachable_and_no_rsv()
    test_reserve_violation_excludes_candidate()
    test_ns_goes_to_govresp_rr_goes_relaxed()
    test_rs_no_chatter()
    test_gr_sticky_until_strict()
    test_regret_monotone_bounded()
    test_hard_gate_immediate_no_persistence()
    test_replay_determinism()
    print("\nALL CONTRACT TESTS PASSED")

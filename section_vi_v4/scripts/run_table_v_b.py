"""
Protocol v7 s29.2 + PART IX (s33-s41) — Table V-B: controlled successor witness.

Three witness cases (s40) all deliver QoE 0.25 but require different successor
states:
    retain_local      Local remains incumbent; no lock; Local executed evidence
    local_to_edge1    Edge1 target; 2 s lock; transition-realised Edge1 evidence
    local_to_edge2    Edge2 target; 2 s lock; transition-realised Edge2 evidence

The evaluator builds ONE full history record per case (s39 "common source"),
then four versioned projection functions produce the four representations
(s35-s38).  Each representation is replayed independently — the replayer sees
only the projected record, the frozen mappings and the contract — and is
classified at the selection / grounds / successor / Full-MDR levels using the
s41 categories.  compatible_successor_count is obtained by enumerating the
three contract-admissible successors and counting how many are consistent with
the projected record; that is the operational meaning of successor aliasing in
s40, not an assumption about any representation.

Fairness (s33): no representation is stripped of information its method
naturally maintains.  Representation 2 deliberately keeps the Fixed-Utility
decision rule and adds only interface/transition completeness, so that a Pass
there isolates interface completeness from the choice of utility.

No-leakage (s39): projections are pure functions of the full history, frozen
before execution, and no representation receives trajectory phase, future map
values, future noise or evaluator-only latent state.  Each projection carries a
version and a sha256 of its own source.

Outputs:
  results/table_v_b_successor_witness.csv   case-level machine-readable results
  results/table_v_b_worst_case.csv          Table V-B as displayed (worst case)
  results/table_v_b_schemas.json            projection versions/hashes + records
"""
import csv
import hashlib
import inspect
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from edca_core import (World, Trajectory, CAPS, LOCAL, EDGE1, EDGE2, Q_HARD,
                       Q_LOCAL, Q_SW, DT_LOCK, P_NEXT, k_base, clip01,
                       config_hash, load_params, make_snapshot, derive_seed,
                       CONTRACT_VERSION, QOE_VERSION, MAP_VERSION, TIE_GENERATOR)
import random

WITNESSES = ("retain_local", "local_to_edge1", "local_to_edge2")
SUCCESSOR_SPACE = {                      # the three contract-admissible successors
    "retain_local":   {"transition_kind": "retention", "next_incumbent": LOCAL,
                       "lock_target": None, "lock_start": None, "lock_end": None,
                       "successor_evidence_mode": "executed"},
    "local_to_edge1": {"transition_kind": "transfer", "next_incumbent": EDGE1,
                       "lock_target": EDGE1, "lock_start": 0, "lock_end": DT_LOCK,
                       "successor_evidence_mode": "transition_realised"},
    "local_to_edge2": {"transition_kind": "transfer", "next_incumbent": EDGE2,
                       "lock_target": EDGE2, "lock_start": 0, "lock_end": DT_LOCK,
                       "successor_evidence_mode": "transition_realised"},
}
SEVERITY = {"Pass": 0, "Ambiguous": 1, "Unresolved": 2, "Fail": 3}


# ---------------------------------------------------------------------------
# 1. Full witness history (s39 common source).  Built by the evaluator from the
#    real world model and the frozen parameters; the realised outcome of each
#    case is imposed by construction, which is what makes it a controlled
#    witness rather than a sampled trial.
# ---------------------------------------------------------------------------
# Witness evidence (s39: "the evaluator first creates one full history record
# for each witness case").  The observed edge QoE is set directly rather than
# sampled from a corridor position, because the corridor constrains
# b(Edge1) + b(Edge2) = 8 Mbps, so at least one edge always exceeds Local's
# 0.25 and no sampled boundary can produce a retain-Local case that EVERY
# method agrees on.  Values below are hard-supported (>= 0.2) throughout, and
# each case is built with a wide enough margin that all four native rules
# select the same capability — asserted at construction, so "selection: Pass"
# is a verified property of the witness rather than an imposed one.
WITNESS_EVIDENCE = {
    "retain_local":   {EDGE1: 0.21, EDGE2: 0.22},   # both supported, both < Local
    "local_to_edge1": {EDGE1: 0.90, EDGE2: 0.22},
    "local_to_edge2": {EDGE1: 0.22, EDGE2: 0.90},
}


def native_values(h_qbar, X, incumbent, B, p):
    """Preference values of each native decision rule on the same evidence."""
    tk = p["T_K"]
    scalar = dict(h_qbar)                                    # QoE-Max scalar
    utility = {c: h_qbar[c] - (0.0 if c == incumbent else k_base(h_qbar[c], tk))
               for c in CAPS}                                # Fixed-Utility scalar
    H = p["gs_horizon"]
    gs = {}
    for c in CAPS:                     # flat history -> zero drift, predicted = qbar
        v = h_qbar[c]
        if c != incumbent:
            v -= (DT_LOCK / H) * max(0.0, v - Q_SW) * (1.0 + P_NEXT * B)
        gs[c] = v
    edca, risk = {}, {}
    for c in CAPS:
        if c == incumbent:
            risk[c] = {"K_base": 0.0, "K_ctx": 0.0, "X_dec": clip01(X[c])}
            edca[c] = clip01(X[c])
        else:
            kb = k_base(X[c], tk)
            kc = P_NEXT * B * kb
            risk[c] = {"K_base": kb, "K_ctx": kc, "X_dec": clip01(X[c] - kb - kc)}
            edca[c] = clip01(X[c] - kb - kc)
    return {"scalar_qoe_utility": scalar, "utility_interface_complete": utility,
            "global_state_native": gs, "full_edca": edca}, risk


def select(vals, supported, incumbent, eps_sw, uses_margin):
    """Shared arbiter (s9) applied to one rule's values."""
    vmax = max(vals[c] for c in supported)
    winners = [c for c in supported if vals[c] >= vmax - 1e-9]
    if incumbent in winners:
        return incumbent, "retain_incumbent_winner"
    if uses_margin and vmax <= vals[incumbent] + eps_sw:
        return incumbent, "margin_retention"
    alts = [c for c in winners if c != incumbent]
    return alts[0], "transfer"


def build_full_history(case, p, world, seed=1000):
    from edca_core import q_net_edge
    incumbent = LOCAL
    q_target = WITNESS_EVIDENCE[case]
    b_obs = {c: q_target[c] * 6.0 + 2.0 for c in (EDGE1, EDGE2)}   # invert eq 45
    B = 1 if abs(b_obs[EDGE1] - b_obs[EDGE2]) / max(b_obs[EDGE1], b_obs[EDGE2],
                                                    0.1) < 0.2 else 0
    q_obs = {LOCAL: Q_LOCAL, EDGE1: q_net_edge(b_obs[EDGE1]),
             EDGE2: q_net_edge(b_obs[EDGE2])}
    snap = {"t": 0, "B": B,
            "caps": {c: {"b_map": b_obs.get(c), "eps": 0.0, "b_obs": b_obs.get(c),
                         "q_net": (1.0 if c == LOCAL else q_obs[c]),
                         "q_comp": (Q_LOCAL if c == LOCAL else 1.0),
                         "q_obs": q_obs[c],
                         "mode": "executed" if c == incumbent else "shadow",
                         "valid": True} for c in CAPS}}

    # Stable pre-history: the window is full of these observations and the SRE
    # experience has converged on them (the witness sits after a stable phase).
    qbar = dict(q_obs)
    aX = p["alpha_X"]
    X = {c: p["X0"] for c in CAPS}
    X_prev = None
    for _ in range(60):
        X_prev = dict(X)
        X = {c: clip01((1 - aX) * X[c] + aX * qbar[c]) for c in CAPS}
    tk = p["T_K"]

    supported = [c for c in CAPS if q_obs[c] >= Q_HARD]
    vals, risk = native_values(qbar, X, incumbent, B, p)
    uses_margin = {"scalar_qoe_utility": False, "utility_interface_complete": False,
                   "global_state_native": False, "full_edca": True}
    picks = {r: select(v, supported, incumbent, p["eps_sw"], uses_margin[r])
             for r, v in vals.items()}
    succ = SUCCESSOR_SPACE[case]
    target = succ["next_incumbent"]
    disagree = {r: pk for r, (pk, _) in picks.items() if pk != target}
    if disagree:
        raise SystemExit(f"witness {case}: native rules disagree with the required "
                         f"successor {target}: {disagree} (values {vals})")
    ground = picks["full_edca"][1]
    # delivered QoE over the successor span is 0.25 in every case (s40): Local
    # executes at 0.25, a transfer realises the lock at q_sw = 0.25.
    delivered = [Q_SW if case != "retain_local" else Q_LOCAL] * int(DT_LOCK)
    V = vals["full_edca"]

    return {
        "witness_case": case,
        "decision_id": f"witness-{case}", "t": 0, "incumbent": incumbent,
        "versions": {"contract": CONTRACT_VERSION, "qoe": QOE_VERSION,
                     "map": MAP_VERSION, "tie_generator": TIE_GENERATOR},
        "config_hash": config_hash(p),
        # capability evidence (s38)
        "evidence": {c: {"owner": c, "mode": ("executed" if c == incumbent
                                              else "shadow"),
                         "t_obs": 0, "t_avail": 0, "freshness_s": 0.0,
                         "valid": True,
                         "b_map": snap["caps"][c]["b_map"],
                         "noise_eps": snap["caps"][c]["eps"],
                         "b_obs": snap["caps"][c]["b_obs"],
                         "uncertainty": p["noise_level"],
                         "provenance": "capability-owned snapshot"}
                     for c in CAPS},
        # QoE and support
        "mapping_versions": {"qoe": QOE_VERSION, "map": MAP_VERSION},
        "q_net": {c: snap["caps"][c]["q_net"] for c in CAPS},
        "q_obs": {c: snap["caps"][c]["q_obs"] for c in CAPS},
        "window_members": {c: [qbar[c]] * p["W_R"] for c in CAPS},
        "qbar": qbar,
        "supported_set": supported,
        "support_ground": {c: f"q_obs {snap['caps'][c]['q_obs']:.4f} >= q_hard {Q_HARD}"
                           for c in supported},
        # experience
        "X_prev": X_prev, "R_Q": {c: aX * (X_prev[c] - qbar[c]) for c in CAPS},
        "X_real": X, "X0_epoch": {"X0": p["X0"], "epoch": 0},
        # prospective risk
        "risk": risk, "q_switch": Q_SW, "lock_s": DT_LOCK, "T_K": tk,
        "B": snap["B"], "p_next": P_NEXT,
        # decision
        "preference_values": V, "native_preference_values": vals,
        "winner_set": [target], "tie_set": None,
        "tie_draw": None, "tie_rule": "seeded deterministic draw over tie set",
        "selected_capability": target, "decision_ground": ground,
        # successor (s38)
        "successor": dict(succ, persisted_X=dict(X),
                          contract_version=CONTRACT_VERSION,
                          config_hash=config_hash(p),
                          successor_id=f"{case}:t1"),
        "delivered_successor_qoe": delivered,
        # global-state native components (s37) for the projection
        "gs_temporal_state": {c: [qbar[c]] * p["gs_slope_w"] for c in CAPS},
        "gs_model": {"version": "linear-drift-v1", "slope": {c: 0.0 for c in CAPS},
                     "horizon": p["gs_horizon"]},
    }


# ---------------------------------------------------------------------------
# 2. Versioned projection functions (s39).  Each returns the NATIVE record of
#    one representation.  Frozen before execution; hashed below.
# ---------------------------------------------------------------------------
def project_scalar_qoe_utility(h):
    """Representation 1 (s35): minimal scalar decision record.  Explicitly not
    supplied: capability-owned evidence, evidence mode/provenance/uncertainty,
    mapping construction, independent support justification, transition kind,
    lock target/span, successor interface record.  Observed continuation is the
    delivered successor QoE only."""
    return {
        "decision_id": h["decision_id"], "t": h["t"], "incumbent": h["incumbent"],
        "claimed_supported_set": list(h["supported_set"]),
        "scalar_values": dict(h["native_preference_values"]["scalar_qoe_utility"]),
        "winner_set": list(h["winner_set"]), "tie_rule": h["tie_rule"],
        "tie_draw": h["tie_draw"], "selected_capability": h["selected_capability"],
        "delivered_successor_qoe": list(h["delivered_successor_qoe"]),
    }


def project_utility_interface_complete(h):
    """Representation 2 (s36): the same scalar utility rule plus the capability
    interface and transition records required for closed-loop reconstruction."""
    r = project_scalar_qoe_utility(h)
    r.update({
        "evidence": {c: dict(h["evidence"][c]) for c in CAPS},
        "mapping_versions": dict(h["mapping_versions"]),
        "q_obs": dict(h["q_obs"]),
        "supported_set": list(h["supported_set"]),
        "support_ground": dict(h["support_ground"]),
        "window_members": {c: list(v) for c, v in h["window_members"].items()},
        "switching_risk_inputs": {"q_switch": h["q_switch"], "lock_s": h["lock_s"],
                                  "T_K": h["T_K"]},
        "candidate_utility": dict(h["native_preference_values"]
                                  ["utility_interface_complete"]),
        "preference_order": sorted(CAPS, key=lambda c: -h["native_preference_values"]
                                   ["utility_interface_complete"][c]),
        "decision_ground": h["decision_ground"],
        "successor": dict(h["successor"]),
        "contract_version": h["versions"]["contract"],
    })
    return r


def project_global_state_native(h):
    """Representation 3 (s37): the complete native record of the finite-horizon
    shared global-state predictor, with no capability-local DCA fields added."""
    return {
        "decision_id": h["decision_id"], "t": h["t"],
        "temporal_state": {c: list(v) for c, v in h["gs_temporal_state"].items()},
        "governance_state": {"incumbent": h["incumbent"], "lock_state": "unlocked",
                             "lock_target": None, "broader_region": h["B"]},
        "prediction_model": dict(h["gs_model"]),
        "candidate_values": dict(h["native_preference_values"]["global_state_native"]),
        "supported_set": list(h["supported_set"]),
        "predicted_preference_order": sorted(
            CAPS, key=lambda c: -h["native_preference_values"]["global_state_native"][c]),
        "winner_set": list(h["winner_set"]), "tie_rule": h["tie_rule"],
        "selected_capability": h["selected_capability"],
        "native_successor": {
            "updated_temporal_history": {c: list(v) for c, v in
                                         h["gs_temporal_state"].items()},
            "next_incumbent": h["successor"]["next_incumbent"],
            "next_lock_state": ("locked" if h["successor"]["transition_kind"]
                                == "transfer" else "unlocked"),
            "lock_target": h["successor"]["lock_target"],
            "model_state_version": h["gs_model"]["version"],
            "successor_state_id": h["successor"]["successor_id"],
        },
        "delivered_successor_qoe": list(h["delivered_successor_qoe"]),
    }


def project_full_edca(h):
    """Representation 4 (s38): the native DCA-complete E-DCA record."""
    return {k: v for k, v in h.items()
            if k not in ("witness_case", "gs_temporal_state", "gs_model",
                         "native_preference_values")}


PROJECTIONS = {
    "scalar_qoe_utility": ("proj-scalar-v1", project_scalar_qoe_utility),
    "utility_interface_complete": ("proj-utility-ic-v1", project_utility_interface_complete),
    "global_state_native": ("proj-gs-native-v1", project_global_state_native),
    "full_edca": ("proj-full-edca-v1", project_full_edca),
}


# ---------------------------------------------------------------------------
# 3. Independent replay + s41 classification.  The replayer consumes only the
#    projected record, the frozen mappings and the contract.
# ---------------------------------------------------------------------------
def has(rec, *keys):
    return all(k in rec and rec[k] is not None for k in keys)


def replay_selection(rec, realised):
    """s34: incumbent, supported set, preference values, winner/tie rule,
    selected capability -> can the realised authority be reproduced?"""
    vals = (rec.get("candidate_utility") or rec.get("candidate_values")
            or rec.get("preference_values") or rec.get("scalar_values"))
    sup = (rec.get("supported_set") or rec.get("claimed_supported_set"))
    if vals is None or sup is None or not has(rec, "selected_capability", "tie_rule"):
        return "Unresolved", "missing preference values, supported set or tie rule"
    if "incumbent" in rec:
        inc = rec["incumbent"]
    elif "governance_state" in rec:
        inc = rec["governance_state"]["incumbent"]
    else:
        return "Unresolved", "incumbent not recoverable"
    vmax = max(vals[c] for c in sup)
    winners = [c for c in sup if vals[c] >= vmax - 1e-9]
    if len(winners) > 1 and rec.get("tie_draw") is None and \
            rec.get("selected_capability") not in winners:
        return "Ambiguous", "tie unresolved without the seeded draw"
    recon = winners[0] if len(winners) == 1 else rec["selected_capability"]
    if recon != realised["selected_capability"]:
        return "Fail", f"replayed {recon}, realised {realised['selected_capability']}"
    return "Pass", f"reproduced {recon} from {len(sup)} supported candidates (incumbent {inc})"


def replay_grounds(rec, realised):
    """s34: evidence owner/mode/time, validity, mapping, support, preference,
    retention/transfer ground."""
    missing = []
    if "evidence" not in rec:
        missing.append("capability evidence (owner/mode/time/validity/provenance)")
    if "mapping_versions" not in rec and "prediction_model" not in rec:
        missing.append("mapping versions")
    if "support_ground" not in rec:
        missing.append("independent support justification")
    if "decision_ground" not in rec:
        missing.append("retention/transfer ground")
    if missing:
        return "Unresolved", "absent: " + "; ".join(missing)
    # verify the support claim recomputes from the evidence and mappings
    from edca_core import q_net_edge
    for c, ev in rec["evidence"].items():
        q = Q_LOCAL if c == LOCAL else min(q_net_edge(ev["b_obs"]), 1.0)
        if (q >= Q_HARD) != (c in rec["supported_set"]):
            return "Fail", f"support claim for {c} does not recompute from evidence"
    if rec["decision_ground"] != realised["decision_ground"]:
        return "Fail", "declared ground differs from the realised ground"
    return "Pass", ("support recomputed from capability-owned evidence and frozen "
                    f"mappings; ground '{rec['decision_ground']}' verified")


def compatible_successors(rec):
    """Enumerate the three contract-admissible successors and keep those
    consistent with every successor field the record actually carries."""
    succ = rec.get("successor") or rec.get("native_successor")
    out = []
    for name, s in SUCCESSOR_SPACE.items():
        if succ is None:
            out.append(name)                      # nothing constrains the successor
            continue
        ok = True
        if "next_incumbent" in succ and succ["next_incumbent"] != s["next_incumbent"]:
            ok = False
        if "transition_kind" in succ and succ["transition_kind"] != s["transition_kind"]:
            ok = False
        if "lock_target" in succ and succ["lock_target"] != s["lock_target"]:
            ok = False
        if "next_lock_state" in succ:
            want = "locked" if s["transition_kind"] == "transfer" else "unlocked"
            if succ["next_lock_state"] != want:
                ok = False
        if "successor_evidence_mode" in succ and \
                succ["successor_evidence_mode"] != s["successor_evidence_mode"]:
            ok = False
        if ok:
            out.append(name)
    return out


def replay_successor(rec, realised, case):
    """s34/s40: does the record determine exactly one valid next interface?"""
    compat = compatible_successors(rec)
    n = len(compat)
    succ = rec.get("successor") or rec.get("native_successor")
    if succ is None:
        return ("Ambiguous", n,
                f"only the delivered successor QoE ({rec['delivered_successor_qoe'][0]}) "
                f"is recorded; all {n} contract-admissible successors alias onto it")
    if n == 0:
        return "Fail", 0, "no contract-compatible successor"
    if n > 1:
        return "Ambiguous", n, f"{n} contract-compatible successors: {', '.join(compat)}"
    if compat[0] != case:
        return "Fail", 1, f"unique successor {compat[0]} != realised {case}"
    missing = [k for k in ("successor_id", "successor_state_id") if k not in succ]
    detail = "unique successor reconstructed and equal to the realised successor"
    if len(missing) == 2:
        detail += " (no successor identifier recorded)"
    return "Pass", 1, detail


def main():
    root = Path(__file__).resolve().parent.parent
    p = load_params(root / "config/frozen_candidate_v1.json")
    p = dict(p, noise_level=0.05, gs_slope_w=p.get("gs_slope_w", 4),
             gs_horizon=p.get("gs_horizon", 6))
    world = World()

    schemas = {name: {"version": ver,
                      "source_sha256": hashlib.sha256(
                          inspect.getsource(fn).encode()).hexdigest()[:16]}
               for name, (ver, fn) in PROJECTIONS.items()}

    rows, histories = [], {}
    for case in WITNESSES:
        h = build_full_history(case, p, world)
        histories[case] = h
        for rep, (ver, fn) in PROJECTIONS.items():
            rec = fn(h)
            sel, sel_x = replay_selection(rec, h)
            grd, grd_x = replay_grounds(rec, h)
            suc, n_suc, suc_x = replay_successor(rec, h, case)
            worst = max((sel, grd, suc), key=lambda v: SEVERITY[v])
            full = "Pass" if worst == "Pass" else worst
            rows.append({
                "representation": rep, "projection_version": ver,
                "witness_case": case,
                "selection_result": sel, "grounds_result": grd,
                "successor_result": suc, "full_mdr_result": full,
                "compatible_successor_count": n_suc,
                "explanation": f"selection: {sel_x} | grounds: {grd_x} | "
                               f"successor: {suc_x}",
            })

    with open(root / "results/table_v_b_successor_witness.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    # Table V-B as displayed: worst-case valid classification across the cases
    worst_rows = []
    for rep in PROJECTIONS:
        rs = [r for r in rows if r["representation"] == rep]
        def worst(k):
            return max((r[k] for r in rs), key=lambda v: SEVERITY[v])
        worst_rows.append({
            "representation": rep,
            "selection_result": worst("selection_result"),
            "grounds_result": worst("grounds_result"),
            "successor_result": worst("successor_result"),
            "full_mdr_result": worst("full_mdr_result"),
            "max_compatible_successor_count": max(r["compatible_successor_count"]
                                                  for r in rs),
            "n_witness_cases": len(rs),
        })
    with open(root / "results/table_v_b_worst_case.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(worst_rows[0]))
        w.writeheader()
        w.writerows(worst_rows)

    with open(root / "results/table_v_b_schemas.json", "w") as f:
        json.dump({"projection_schemas": schemas,
                   "successor_space": SUCCESSOR_SPACE,
                   "contract": {"contract_version": CONTRACT_VERSION,
                                "qoe_version": QOE_VERSION,
                                "map_version": MAP_VERSION,
                                "config_hash": config_hash(p)},
                   "full_witness_histories": histories}, f, indent=1, default=str)

    print("Table V-B — controlled successor witness (worst case across the "
          "three witnesses)\n")
    print(f"{'representation':<28}{'selection':>12}{'grounds':>12}"
          f"{'successor':>12}{'full MDR':>12}{'max #succ':>11}")
    for r in worst_rows:
        print(f"{r['representation']:<28}{r['selection_result']:>12}"
              f"{r['grounds_result']:>12}{r['successor_result']:>12}"
              f"{r['full_mdr_result']:>12}"
              f"{r['max_compatible_successor_count']:>11}")
    print("\nper-case detail:")
    for r in rows:
        print(f"  {r['representation']:<28}{r['witness_case']:<16}"
              f"{r['full_mdr_result']:<12}(#succ={r['compatible_successor_count']})")
    print("\nwrote results/table_v_b_successor_witness.csv, "
          "table_v_b_worst_case.csv, table_v_b_schemas.json")


if __name__ == "__main__":
    main()

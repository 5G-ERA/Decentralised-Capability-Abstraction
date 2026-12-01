"""
Replayer for the scenario families (S-base, S-dip, S-load, S-asym).

It is replay_mdr.replay_trial with the scenario taken from a contract instead
of from the engine's World: per-edge map (peak, slope), per-edge noise bound,
and the evidence rule of the families.  It consumes only the persisted records
and the contract (scenarios.contract_of); it keeps its own window, lock and
experience chain.  Violations carry the same invariant names and wording as
replay_mdr, so the level attribution of Protocol S1 applies unchanged.  On
S-base it must return exactly what replay_mdr returns (checked by
replay_families.py).

Evidence rule added for the families:
  * a capability that holds authority at the boundary carries EXECUTED
    evidence: its recorded compute quality is its own (0..1) and its experience
    is min(network, compute);
  * any other edge carries PREDICTED evidence: compute quality 1 and experience
    min(network, 1) — a prediction cannot carry an executed compute quality.
A load is private to its capability.  The replayer checks that the record is
consistent with what it declares; it cannot check a compute quality against
the world.  That is grounding (adequacy), not reconstruction.
"""
import random

from edca_core import CAPS, LOCAL, EDGE1, EDGE2, clip01, derive_seed


def replay(records, K):
    P = K["params"]
    TAU = K["tolerance"]
    v = []
    bad = lambda t, inv, detail: v.append({"t": t, "invariant": inv, "detail": detail})
    num = lambda z, zh: abs(z - zh) <= TAU

    def map_mbps(c, x):
        b0, k = K["maps"][c]
        return max(0.0, b0 - k * (x if c == EDGE1 else K["corridor_length"] - x))

    def q_signal(b):
        lo, hi = K["signal_floor"], K["signal_ceiling"]
        return 0.0 if b <= lo else 1.0 if b >= hi else (b - lo) / (hi - lo)

    k_base = lambda x, tk: (K["lock_s"] / tk) * max(0.0, x - K["q_switch"])
    Q_SW, Q_HARD, DT_LOCK, PN = K["q_switch"], K["q_hard"], K["lock_s"], K["p_next"]
    tie_rng = random.Random(derive_seed(records[0]["trial_seed"], "tie"))
    win = {c: [] for c in CAPS}
    X = {c: P["X0"] for c in CAPS}
    lock_until = lock_obs_until = -1.0
    chain = None

    for idx, rec in enumerate(records):
        t = rec["t"]
        if rec["config_hash"] != K["config_hash"]:
            bad(t, "version_config", "config hash mismatch")
        if any(rec["versions"][k] != K["versions"][k]
               for k in ("contract", "qoe", "map", "tie_generator")):
            bad(t, "version_config", "mapping version mismatch")
        for field, want in (("alpha_X", P["alpha_X"]), ("W_R", P["W_R"]),
                            ("eps_sw", P["eps_sw"]), ("T_K", P["T_K"]),
                            ("q_switch", Q_SW), ("lock_s", DT_LOCK), ("p_next", PN)):
            if rec[field] != want:
                bad(t, "version_config", f"{field} != frozen value")
        snap = rec["snap"]
        if snap["t"] != t or idx != t:
            bad(t, "evidence", "snapshot availability time != boundary")
        dec = rec["decision"]
        incumbent = dec["incumbent"]
        if chain is None:
            chain = incumbent
        if incumbent != chain:
            bad(t, "authority", "incumbent differs from replayed chain")

        x = snap["x"]
        for c in CAPS:
            e = snap["caps"][c]
            if c == LOCAL:
                if not (num(e["q_net"], 1.0) and num(e["q_comp"], K["q_local"])
                        and num(e["q_obs"], K["q_local"])):
                    bad(t, "evidence", "local QoE mismatch")
                continue
            if not num(e["b_map"], map_mbps(c, x)):
                bad(t, "evidence", f"{c} map ownership: b_map != frozen map(x)")
            if not (-K["noise"][c] - TAU <= e["eps"] <= K["noise"][c] + TAU):
                bad(t, "evidence", f"{c} noise out of declared bound")
            if not num(e["b_obs"], e["b_map"] * (1.0 + e["eps"])):
                bad(t, "evidence", f"{c} noise/observation inconsistent")
            if not num(e["q_net"], q_signal(e["b_obs"])):
                bad(t, "evidence", f"{c} q_net recomputation")
            if c == chain:                               # executed evidence
                if not (-TAU <= e["q_comp"] <= 1.0 + TAU):
                    bad(t, "evidence", f"{c} q_comp out of range")
                if e["mode"] not in ("executed", "transition_realised"):
                    bad(t, "evidence", f"{c} evidence mode of the incumbent")
            else:                                        # predicted evidence
                if not num(e["q_comp"], 1.0):
                    bad(t, "evidence", f"{c} q_comp recomputation")
                if e["mode"] != "shadow":
                    bad(t, "evidence", f"{c} evidence mode of a non-incumbent")
            if not num(e["q_obs"], min(e["q_net"], e["q_comp"])):
                bad(t, "evidence", f"{c} overall QoE recomputation")

        b1, b2 = snap["caps"][EDGE1]["b_map"], snap["caps"][EDGE2]["b_map"]
        B = 1 if abs(b1 - b2) / max(b1, b2, K["border_floor"]) < K["border_rel"] else 0
        if rec["B"] != B or snap["B"] != B:
            bad(t, "risk", "broader-region flag mismatch")

        q_in = {}
        for c in CAPS:
            q_in[c] = Q_SW if (t <= lock_obs_until and c == chain) else snap["caps"][c]["q_obs"]
            if not num(rec["q_in"][c], q_in[c]):
                bad(t, "window", f"{c} window input != evidence (single-accounting / realised-lock)")
            win[c].append(q_in[c])
            if len(win[c]) > P["W_R"]:
                win[c].pop(0)
            if [round(z, 9) for z in rec["windows"][c]] != [round(z, 9) for z in win[c]]:
                bad(t, "window", f"{c} window members mismatch")
            if not num(rec["qbar"][c], sum(win[c]) / len(win[c])):
                bad(t, "window", f"{c} q_bar recomputation")

        a = P["alpha_X"]
        for c in CAPS:
            xp = rec["X_prev"][c]
            if not num(xp, X[c]):
                bad(t, "regret_sre", f"{c} prior X breaks continuity (eq 42)")
            qb = sum(win[c]) / len(win[c])
            if not num(rec["R_Q"][c], a * (xp - qb)):
                bad(t, "regret_sre", f"{c} Regret recomputation (eq 50)")
            xh = clip01((1 - a) * xp + a * qb)
            if not num(rec["X_real"][c], xh):
                bad(t, "regret_sre", f"{c} X_real recomputation (eq 51)")
            if not num(rec["persisted_X"][c], xh):
                bad(t, "lock_transition", f"{c} persisted state != X_real (persist X_real, never X_dec)")
            X[c] = xh

        tk = P["T_K"]
        for c in CAPS:
            r = rec["risk"][c]
            if c == incumbent:
                if not (num(r["K_base"], 0.0) and num(r["K_ctx"], 0.0)):
                    bad(t, "risk", "incumbent Risk != 0")
                continue
            kb = k_base(X[c], tk)
            kc = PN * B * kb
            if not num(r["K_base"], kb):
                bad(t, "risk", f"{c} K_base recomputation (candidate X_real)")
            if not num(r["K_ctx"], kc):
                bad(t, "risk", f"{c} K_ctx recomputation")
            if not num(r["X_dec"], clip01(X[c] - kb - kc)):
                bad(t, "risk", f"{c} X_dec recomputation (eq 56)")

        locked = t < lock_until
        if dec["locked"] != locked:
            bad(t, "lock_transition", "lock status mismatch")
        if not locked and "V" not in dec:
            bad(t, "authority", "decision fields missing under replayed lock state")
        elif not locked:
            sup = [c for c in CAPS if q_in[c] >= Q_HARD]
            if dec["supported"] != sup:
                bad(t, "support", "supported set mismatch")
            V = {}
            for o in CAPS:
                if o == incumbent:
                    V[o] = clip01(X[o])
                else:
                    kb = k_base(X[o], tk)
                    V[o] = clip01(X[o] - kb - PN * B * kb)
                if not num(dec["V"][o], V[o]):
                    bad(t, "authority", f"{o} preference value mismatch")
            Vs = {o: V[o] for o in sup}
            vmax = max(Vs.values())
            winners = [o for o in sup if Vs[o] >= vmax - P["tie_tol"]]
            if dec["winners"] != winners:
                bad(t, "authority", "winner set mismatch")
            warm = len(win[chain]) < P["W_R"]
            cands = None
            if incumbent not in sup:
                cands, ground = winners, "forced_reselection"
            elif incumbent in winners:
                target, ground = incumbent, "retain_incumbent_winner"
            elif warm:
                target, ground = incumbent, "warmup_retention"
            elif vmax <= Vs[incumbent] + P["eps_sw"]:
                target, ground = incumbent, "margin_retention"
            else:
                cands, ground = [o for o in winners if o != incumbent], "transfer"
            if cands is not None:
                if len(cands) > 1:
                    draw = tie_rng.random()
                    target = cands[int(draw * len(cands))]
                    if dec["tied_draw"] is None or not num(dec["tied_draw"], draw):
                        bad(t, "tie_replay", "tied draw does not reproduce")
                else:
                    target = cands[0]
            if dec["target"] != target:
                bad(t, "authority", "authority outcome != declared rule")
            if dec["ground"] != ground:
                bad(t, "authority", "authority ground mismatch")
            if dec["target"] not in sup:
                bad(t, "support", "ordinary authority to unsupported capability")
            if dec["target"] != incumbent:
                lc = rec["lock_created"]
                if (lc is None or lc["start"] != t or lc["end"] != t + DT_LOCK
                        or lc["target"] != dec["target"]):
                    bad(t, "lock_transition", "transfer without conforming lock")
                chain = dec["target"]
                lock_until = lock_obs_until = t + DT_LOCK
            elif rec["lock_created"] is not None:
                bad(t, "lock_transition", "lock created without transfer")
        elif rec.get("lock_created") is not None:
            bad(t, "lock_transition", "lock created during lock freeze")
        if rec["next_state_id"] != {"trial": rec["trial_seed"], "t": t + 1}:
            bad(t, "lock_transition", "successor state identifier mismatch")
    return v

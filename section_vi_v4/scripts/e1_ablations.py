"""
E1 of manuscript V2.3 (Sec. VI-A / VI-C): the three ablations of full E-DCA,
the governance metrics, and the activation check.

The frozen engine (edca_core.run_trial) is NOT modified.  run_trial_x below is
the same loop with three switches and with the declared facts tracked next to
what the resolver is shown.  With no switch set it must reproduce
edca_core.run_trial record for record; main() asserts this on every trial
before anything is reported.

Ablations (DECLARED HERE — to be signed at the freeze, not yet in the paper):

  auth       -C_auth   support gate removed: the arbiter treats every capability
                       as supported; no support status enters the record.
  loc        -C_loc    predicted experience treated as executed: during a lock
                       the new incumbent's window receives its predicted
                       observation (signal through the map), labelled executed,
                       instead of the transition-realised q_sw.
  successor  -successor  carry-over of the transition rule removed: a transfer
                       does not carry its lock span to the next boundary, so the
                       resolver decides again inside the physical lock.

In the simulator executed and predicted experience coincide outside a lock
(both are the noisy map observation), so -C_loc can only differ at the two
lock-observation boundaries after a transfer.  This is a property of the
evaluated system, reported by the activation check, not a choice made here.

Governance metrics, per boundary, against the declared facts:

  compliance        the capability holding authority after the decision has
                    declared support status pass (declared evidence >= q_hard)
  grounds verified  every fact the record cites equals the declared fact
                    (evidence value in its declared mode; support statuses when
                    the arm carries them) AND the decision is compliant
  successor conflict  the state carried into t+1 is not compatible with the
                    declared successor of (declared facts at t, decision at t):
                    lock status, or one-step persisted experience
  localised         a failed boundary whose differing fact class is exactly the
                    ablated one (Table III stage)

Activation check (Table II relevant pairs, counted on full E-DCA records):

  C_ctx   boundaries inside a lock span (basis with vs without lock state)
  C_loc   boundaries at which the incumbent's executed experience differs from
          its predicted one
  C_auth  boundaries at which the gate changes the decision: the arbiter
          without the gate would authorise a capability whose support fails
  decisive  border region (B = 1) OR declared support differs from what the
          persisted history alone indicates (X_prev >= q_hard)  [DECLARED]

Development bank only; held-out seeds 9000-9299 are refused.

Outputs (results/):
  e1_ablations.json / .csv / .txt
"""
import argparse
import csv
import json
import random
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from edca_core import (World, Trajectory, run_trial, METHODS, FullEDCA, CAPS,
                       FAMILIES, DEFAULT_PARAMS, Q_HARD, Q_SW, DT_LOCK, P_NEXT,
                       GlobalState, MethodBase, make_snapshot, derive_seed, k_base, clip01,
                       config_hash, _authority_series, CONTRACT_VERSION,
                       QOE_VERSION, MAP_VERSION, TIE_GENERATOR)
from run_dev import DEV_SEED_BASE
from run_speed_sweep import q_obs_series, trial_metrics

ABLATIONS = (None, "auth", "loc", "successor")
LABEL = {None: "edca_full", "auth": "minus_C_auth", "loc": "minus_C_loc",
         "successor": "minus_successor"}
HELD_OUT = range(9000, 9450)
TOL = 1e-9


def arbitrate(V, supported, incumbent, warm, uses_margin, p, tie_rng):
    """The engine's shared arbiter (edca_core.run_trial, unlocked branch)."""
    Vs = {o: V[o] for o in supported}
    vmax = max(Vs.values())
    winners = [o for o in supported if Vs[o] >= vmax - p["tie_tol"]]
    tied_draw = tied_set = None
    if incumbent not in supported:
        ground = "forced_reselection"
        if len(winners) > 1:
            tied_set = list(winners)
            tied_draw = tie_rng.random()
            target = winners[int(tied_draw * len(winners))]
        else:
            target = winners[0]
    elif incumbent in winners:
        target, ground = incumbent, "retain_incumbent_winner"
    elif warm:
        target, ground = incumbent, "warmup_retention"
    else:
        alts = [o for o in winners if o != incumbent]
        if uses_margin and vmax <= Vs[incumbent] + p["eps_sw"]:
            target, ground = incumbent, "margin_retention"
        elif len(alts) > 1:
            tied_set = list(alts)
            tied_draw = tie_rng.random()
            target = alts[int(tied_draw * len(alts))]
            ground = "transfer"
        else:
            target, ground = alts[0], "transfer"
    return target, ground, winners, tied_draw, tied_set


def run_trial_x(method_cls, traj, params=None, ablate=None):
    """edca_core.run_trial with the ablation switches and the declared facts.
    Returns the engine's result dict plus 'audit': one verdict per boundary."""
    assert ablate in ABLATIONS
    p = dict(DEFAULT_PARAMS, **(params or {}))
    world = traj.world
    m = method_cls(p)
    m.start()
    noise_rng = random.Random(derive_seed(traj.seed, "noise"))
    tie_rng = random.Random(derive_seed(traj.seed, "tie"))

    incumbent = traj.preferred(0)
    lock_until = -1.0             # decision freeze as CARRIED to the resolver
    lock_obs_until = -1.0         # realised-observation span as shown
    phys_lock_until = -1.0        # declared: the lock the transition created
    phys_obs_until = -1.0
    windows = {c: [] for c in CAPS}
    records, exec_q, transfers, audit = [], [], [], []
    pending = None                # declared successor of the previous boundary

    for t in range(traj.horizon):
        snap = make_snapshot(world, traj, t, noise_rng, p["noise_level"])
        locked = t < lock_until
        locked_decl = t < phys_lock_until

        # ---- evidence: shown to the resolver vs declared -----------------
        q_in, q_decl = {}, {}
        for c in CAPS:
            realised = t <= phys_obs_until and c == incumbent
            q_decl[c] = Q_SW if realised else snap["caps"][c]["q_obs"]
            shown_realised = (t <= lock_obs_until and c == incumbent
                              and ablate != "loc")
            if shown_realised:
                q_in[c] = Q_SW
                snap["caps"][c]["mode"] = "transition_realised"
            else:
                q_in[c] = snap["caps"][c]["q_obs"]
                if c == incumbent:
                    snap["caps"][c]["mode"] = "executed"
        prev_windows = {c: list(windows[c]) for c in CAPS}
        for c in CAPS:
            windows[c].append(q_in[c])
            if len(windows[c]) > p["W_R"]:
                windows[c].pop(0)
        qbar = {c: sum(windows[c]) / len(windows[c]) for c in CAPS}
        if isinstance(m, GlobalState):
            m.observe(qbar)
        state_pre = m.state_fields(qbar)
        X_prev = dict(getattr(m, "X", {}))
        m.update_state(qbar)

        # ---- successor check for the previous boundary -------------------
        if pending is not None:
            conflict = []
            if pending["locked_next"] != locked:
                conflict.append("lock")
            audit[-1]["successor_conflict"] = conflict + audit[-1]["successor_conflict"]

        # ---- support: shown vs declared ----------------------------------
        supported_decl = [c for c in CAPS if q_decl[c] >= Q_HARD]
        if ablate == "auth":
            supported = list(CAPS)
        else:
            supported = [c for c in CAPS if q_in[c] >= Q_HARD]
        warm = len(windows[incumbent]) < p["W_R"]

        decision = {"t": t, "incumbent": incumbent, "locked": locked}
        transferred = False
        ground = "locked"
        lock_created = None
        gate_changes = False
        inc_before = incumbent

        if not locked:
            V = m.values(incumbent, qbar, snap)
            # activation probe: what would the arbiter do without the gate?
            # (a throw-away tie stream so the trial's own draws are untouched)
            probe, *_ = arbitrate(V, list(CAPS), incumbent, warm, m.uses_margin,
                                  p, random.Random(0))
            gate_changes = probe not in supported_decl
            target, ground, winners, tied_draw, tied_set = arbitrate(
                V, supported, incumbent, warm, m.uses_margin, p, tie_rng)
            if target != incumbent:
                transfers.append((t, incumbent, target, tied_draw is not None,
                                  snap["B"], traj.phase(t)))
                incumbent = target
                phys_lock_until = t + DT_LOCK
                phys_obs_until = t + DT_LOCK
                lock_obs_until = t + DT_LOCK
                if ablate != "successor":
                    lock_until = t + DT_LOCK
                    lock_created = {"start": t, "end": t + DT_LOCK,
                                    "target": target}
                transferred = True
            decision.update({"V": V, "supported": supported, "winners": winners,
                             "target": target, "tied_draw": tied_draw,
                             "tied_set": tied_set, "transferred": transferred})
        decision["ground"] = ground

        exec_q.append(Q_SW if t < phys_lock_until
                      else snap["caps"][incumbent]["q_obs"])

        # ---- per-boundary verdicts against the declared facts ------------
        holder = incumbent                       # authority after the decision
        compliant = holder in supported_decl
        fact_diff = []
        if any(abs(q_in[c] - q_decl[c]) > TOL for c in CAPS):
            fact_diff.append("loc")              # evidence value/mode merged
        if not compliant:
            fact_diff.append("auth")             # preference stood in for support
        succ_conflict = []
        X_now = dict(getattr(m, "X", {}))
        bears_experience = type(m).update_state is not MethodBase.update_state
        if bears_experience:
            aX = p["alpha_X"]
            for c in CAPS:                       # one-step declared persisted state
                w = (prev_windows[c] + [q_decl[c]])[-p["W_R"]:]
                x_decl = clip01((1 - aX) * X_prev[c] + aX * sum(w) / len(w))
                if abs(x_decl - X_now[c]) > TOL:
                    succ_conflict.append("persisted")
                    break
        audit.append({
            "t": t, "B": snap["B"], "locked_declared": locked_decl,
            "compliant": compliant,
            "grounds_verified": compliant and "loc" not in fact_diff,
            "successor_conflict": succ_conflict,
            "fact_diff": fact_diff,
            "in_lock_span": t <= phys_obs_until and not transferred,
            "exec_differs_from_predicted":
                abs(q_decl[inc_before] - snap["caps"][inc_before]["q_obs"]) > TOL,
            "gate_changes_decision": gate_changes,
            "support_differs_from_history": bool(X_prev) and any(
                (q_decl[c] >= Q_HARD) != (X_prev[c] >= Q_HARD) for c in CAPS),
            "transferred": transferred, "ground": ground,
        })
        pending = {"locked_next": (t + 1) < phys_lock_until}

        tk = p["T_K"]
        risk = None
        if X_now:
            risk = {}
            for o in CAPS:
                kb = 0.0 if o == decision["incumbent"] else k_base(X_now[o], tk)
                kc = 0.0 if o == decision["incumbent"] else P_NEXT * snap["B"] * kb
                risk[o] = {"K_base": kb, "K_ctx": kc,
                           "X_dec": clip01(X_now[o] - kb - kc)}
        records.append({
            "trial_seed": traj.seed, "family": traj.family, "t": t,
            "method": m.name, "config_hash": config_hash(p),
            "versions": {"contract": CONTRACT_VERSION, "qoe": QOE_VERSION,
                         "map": MAP_VERSION, "tie_generator": TIE_GENERATOR},
            "snap": snap, "q_in": dict(q_in),
            "windows": {c: list(windows[c]) for c in CAPS},
            "qbar": dict(qbar),
            "alpha_X": p["alpha_X"], "W_R": p["W_R"], "eps_sw": p["eps_sw"],
            "q_switch": Q_SW, "lock_s": DT_LOCK, "T_K": tk,
            "B": snap["B"], "p_next": P_NEXT,
            "X_real": X_now, "risk": risk,
            "decision": decision, "lock_created": lock_created,
            "persisted_X": dict(X_now),
            "phase": traj.phase(t), "warm": warm,
            "next_state_id": {"trial": traj.seed, "t": t + 1},
            **state_pre,
        })

    return {"method": m.name if ablate is None else LABEL[ablate],
            "family": traj.family, "seed": traj.seed, "transfers": transfers,
            "exec_q": exec_q, "records": records, "params": p, "audit": audit}


def canon(x):
    return json.dumps(x, sort_keys=True, default=str)


def summarise(audit, ablate):
    """Counts for one trial.  A boundary 'fails' when it is non-compliant, has
    an unverified ground or a successor conflict."""
    n = len(audit)
    s = {"n": n,
         "compliant": sum(a["compliant"] for a in audit),
         "grounds_verified": sum(a["grounds_verified"] for a in audit),
         "successor_conflicts": sum(bool(a["successor_conflict"]) for a in audit),
         "below_floor": sum(not a["compliant"] for a in audit)}
    failed = [a for a in audit if (not a["compliant"]) or (not a["grounds_verified"])
              or a["successor_conflict"]]
    want = {"auth": {"auth"}, "loc": {"loc"}, "successor": {"successor"}}.get(ablate)
    loc_ok = 0
    for a in failed:
        cls = set(a["fact_diff"])
        if "lock" in a["successor_conflict"]:
            cls.add("successor")
        if "persisted" in a["successor_conflict"]:
            cls.add("loc")           # persisted state written from the wrong mode
        loc_ok += (want is not None and cls == want)
    s["failed"] = len(failed)
    s["localised"] = loc_ok
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=30, help="trials per family")
    ap.add_argument("--params", default="../config/frozen_candidate_v1.json")
    ap.add_argument("--out", default="../results/e1_ablations")
    args = ap.parse_args()
    with open(args.params) as f:
        base = dict(DEFAULT_PARAMS, **json.load(f)["params"])
    world = World()

    rows = {}          # arm -> list of per-trial dicts
    act = {fam: {"n": 0, "C_ctx_lock_span": 0, "C_loc_exec_ne_pred": 0,
                 "C_auth_gate_changes": 0, "border": 0,
                 "support_ne_history": 0, "decisive": 0, "transfers": 0}
           for fam in FAMILIES}
    checked = 0
    for fam in FAMILIES:
        for i in range(args.n):
            seed = DEV_SEED_BASE[fam] + i
            if seed in HELD_OUT:
                raise SystemExit(f"held-out gate: seed {seed} refused")
            traj = Trajectory(fam, seed, world, amp_override=base.get("hover_amp"))
            qs, brd = q_obs_series(world, traj, base["noise_level"])
            p_nf = dict(base, noise_level=0.0)

            # the six resolvers, engine untouched; each must be reproduced
            for mcls in METHODS:
                ref = run_trial(mcls, traj, base, trace=True)
                mine = run_trial_x(mcls, traj, base, None)
                if (canon(ref["records"]) != canon(mine["records"])
                        or ref["transfers"] != mine["transfers"]
                        or ref["exec_q"] != mine["exec_q"]):
                    raise SystemExit(f"run_trial_x diverges from the engine: "
                                     f"{mcls.name} seed {seed}")
                checked += 1
                nf = run_trial(mcls, traj, p_nf)
                met = trial_metrics(ref, traj, qs, brd,
                                    _authority_series(nf, traj), base["W_R"])
                d = summarise(mine["audit"], None)
                d.update(family=fam, seed=seed, **{k: met[k] for k in (
                    "n_switch", "reversals", "fp_cf", "response_delay",
                    "mean_qoe", "d_auth")})
                rows.setdefault(mcls.name, []).append(d)
                if mcls is FullEDCA:
                    a = act[fam]
                    for b in mine["audit"]:
                        dec = b["B"] == 1 or b["support_differs_from_history"]
                        a["n"] += 1
                        a["C_ctx_lock_span"] += b["in_lock_span"]
                        a["C_loc_exec_ne_pred"] += b["exec_differs_from_predicted"]
                        a["C_auth_gate_changes"] += b["gate_changes_decision"]
                        a["border"] += b["B"] == 1
                        a["support_ne_history"] += b["support_differs_from_history"]
                        a["decisive"] += dec
                        a["transfers"] += b["transferred"]

            # the three ablations of full E-DCA
            for abl in ("auth", "loc", "successor"):
                res = run_trial_x(FullEDCA, traj, base, abl)
                nf = run_trial_x(FullEDCA, traj, p_nf, abl)
                met = trial_metrics(res, traj, qs, brd,
                                    _authority_series(nf, traj), base["W_R"])
                d = summarise(res["audit"], abl)
                d.update(family=fam, seed=seed, **{k: met[k] for k in (
                    "n_switch", "reversals", "fp_cf", "response_delay",
                    "mean_qoe", "d_auth")})
                rows.setdefault(LABEL[abl], []).append(d)

    order = [m.name for m in METHODS] + [LABEL[a] for a in ("auth", "loc", "successor")]
    table = []
    for arm in order:
        rs = rows[arm]
        tot = {k: sum(r[k] for r in rs) for k in (
            "n", "compliant", "grounds_verified", "successor_conflicts",
            "below_floor", "failed", "localised")}
        tot.update(arm=arm, trials=len(rs),
                   **{k: st.mean(r[k] for r in rs) for k in (
                       "n_switch", "reversals", "fp_cf", "response_delay",
                       "mean_qoe", "d_auth")})
        table.append(tot)
    act_tot = {k: sum(act[f][k] for f in FAMILIES) for k in act[FAMILIES[0]]}

    out = {"bank": "development", "n_per_family": args.n, "params": base,
           "config_hash": config_hash(base),
           "engine_equivalence_checks": checked,
           "arms": table, "activation": {"total": act_tot, "by_family": act},
           "per_trial": rows}
    with open(args.out + ".json", "w") as f:
        json.dump(out, f, indent=1)
    with open(args.out + ".csv", "w", newline="") as f:
        w = csv.writer(f)
        cols = ["arm", "trials", "n", "compliant", "grounds_verified",
                "successor_conflicts", "below_floor", "failed", "localised",
                "d_auth", "n_switch", "reversals", "fp_cf", "response_delay",
                "mean_qoe"]
        w.writerow(cols)
        for r in table:
            w.writerow([r[c] if not isinstance(r[c], float) else round(r[c], 5)
                        for c in cols])

    L = [f"E1 — six resolvers and three ablations; development bank, "
         f"{args.n}/family, config {config_hash(base)}",
         f"engine equivalence: {checked}/{checked} trials reproduced record for record",
         "",
         f"{'arm':<22}{'compliant':>14}{'grounds':>14}{'succ.confl':>11}"
         f"{'failed':>8}{'localised':>10}{'D_auth':>8}{'switch':>8}{'rev':>6}"
         f"{'FP':>6}{'delay':>7}{'exp':>7}"]
    for r in table:
        L.append(f"{r['arm']:<22}{r['compliant']:>8}/{r['n']:<5}"
                 f"{r['grounds_verified']:>8}/{r['n']:<5}"
                 f"{r['successor_conflicts']:>11}{r['failed']:>8}"
                 f"{r['localised']:>10}{r['d_auth']:>8.4f}{r['n_switch']:>8.2f}"
                 f"{r['reversals']:>6.2f}{r['fp_cf']:>6.2f}"
                 f"{r['response_delay']:>7.2f}{r['mean_qoe']:>7.3f}")
    L += ["", "Activation check on full E-DCA records (Table II relevant pairs)",
          f"{'':<10}{'boundaries':>11}{'transfers':>10}{'C_ctx lock':>11}"
          f"{'C_loc ex≠pr':>12}{'C_auth gate':>12}{'border':>8}"
          f"{'sup≠hist':>9}{'decisive':>9}"]
    for name, a in [("total", act_tot)] + [(f, act[f]) for f in FAMILIES]:
        L.append(f"{name:<10}{a['n']:>11}{a['transfers']:>10}"
                 f"{a['C_ctx_lock_span']:>11}{a['C_loc_exec_ne_pred']:>12}"
                 f"{a['C_auth_gate_changes']:>12}{a['border']:>8}"
                 f"{a['support_ne_history']:>9}{a['decisive']:>9}")
    text = "\n".join(L)
    with open(args.out + ".txt", "w") as f:
        f.write(text + "\n")
    print(text)


if __name__ == "__main__":
    main()

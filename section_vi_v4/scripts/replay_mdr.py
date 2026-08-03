"""
MDR replay + fault injection (protocol s16-s19, paper Sec VI.B.5, Table V).

Replay is an INDEPENDENT reconstruction, not a second governance algorithm: it
consumes only (a) the persisted per-boundary meta-decision records emitted by
edca_core.run_trial(trace=True), (b) the frozen contract mappings (QoE map,
bandwidth maps, Risk mappings — pure functions), and (c) the frozen
configuration.  It maintains its own window/lock/experience chain and verifies
every record against the declared invariants (s19):

  I1  version_config   identifiers, versions, configuration hash
  I2  evidence         map ownership, noise consistency, QoE recomputation, timing
  I3  window           window members / q_bar reconstruction (incl. realised q_sw)
  I4  regret_sre       Regret, X_real recomputation, recursive-state continuity
  I5  risk             B flag, K_base, K_ctx, X_dec recomputation; incumbent K = 0
  I6  support          hard support gate; no unsupported ordinary authority
  I7  authority        preference values, winner set, margin/tie/retention rule
  I8  tie_replay       seeded generator reproduces every tied draw exactly
  I9  lock_transition  lock creation/span, single accounting, persisted state,
                       successor continuity (persist X_real, never X_dec)

A numerical field conforms when |z - z_hat| <= EPS_NUM (provisional 1e-6, s16).
"""
import argparse
import copy
import json
import random
import statistics as st

from edca_core import (World, Trajectory, run_trial, FullEDCA, CAPS, LOCAL,
                       EDGE1, EDGE2, Q_HARD, Q_SW, DT_LOCK, P_NEXT, B_REL,
                       EPS_B, q_net_edge, k_base, clip01, config_hash,
                       derive_seed, DEFAULT_PARAMS, CONTRACT_VERSION,
                       QOE_VERSION, MAP_VERSION, TIE_GENERATOR, FAMILIES)
from run_dev import DEV_SEED_BASE

EPS_NUM = 1e-6


def _num(z, zh):
    return abs(z - zh) <= EPS_NUM


class Violation(dict):
    def __init__(self, t, invariant, detail):
        super().__init__(t=t, invariant=invariant, detail=detail)


def replay_trial(records, params, world=None):
    """Replay one trial's persisted records. Returns list of Violations."""
    world = world or World()
    p = params
    v = []
    exp_hash = config_hash(p)
    tie_rng = random.Random(derive_seed(records[0]["trial_seed"], "tie"))

    # replayer's own reconstructed chain
    rp_windows = {c: [] for c in CAPS}
    rp_X = {c: p["X0"] for c in CAPS}
    rp_lock_until = -1.0
    rp_lock_obs_until = -1.0
    rp_incumbent = None
    prev_persisted = None

    for idx, rec in enumerate(records):
        t = rec["t"]

        # ---- I1 versions / configuration ---------------------------------
        if rec["config_hash"] != exp_hash:
            v.append(Violation(t, "version_config", "config hash mismatch"))
        ver = rec["versions"]
        if (ver["contract"] != CONTRACT_VERSION or ver["qoe"] != QOE_VERSION
                or ver["map"] != MAP_VERSION or ver["tie_generator"] != TIE_GENERATOR):
            v.append(Violation(t, "version_config", "mapping version mismatch"))
        for field, want in (("alpha_X", p["alpha_X"]), ("W_R", p["W_R"]),
                            ("eps_sw", p["eps_sw"]), ("T_K", p["T_K"]),
                            ("q_switch", Q_SW), ("lock_s", DT_LOCK),
                            ("p_next", P_NEXT)):
            if rec[field] != want:
                v.append(Violation(t, "version_config", f"{field} != frozen value"))

        snap = rec["snap"]
        if snap["t"] != t or idx != t:
            v.append(Violation(t, "evidence", "snapshot availability time != boundary"))

        # ---- I2 evidence: ownership, noise, QoE recomputation ------------
        x = snap["x"]
        for c in CAPS:
            e = snap["caps"][c]
            if c == LOCAL:
                if not (_num(e["q_net"], 1.0) and _num(e["q_comp"], 0.25)
                        and _num(e["q_obs"], 0.25)):
                    v.append(Violation(t, "evidence", "local QoE mismatch"))
                continue
            b_hat = world.b_map(c, x)
            if not _num(e["b_map"], b_hat):
                v.append(Violation(t, "evidence", f"{c} map ownership: b_map != frozen map(x)"))
            if not (-0.05 - EPS_NUM <= e["eps"] <= 0.05 + EPS_NUM):
                v.append(Violation(t, "evidence", f"{c} noise out of declared bound"))
            if not _num(e["b_obs"], e["b_map"] * (1.0 + e["eps"])):
                v.append(Violation(t, "evidence", f"{c} noise/observation inconsistent"))
            if not _num(e["q_net"], q_net_edge(e["b_obs"])):
                v.append(Violation(t, "evidence", f"{c} q_net recomputation"))
            if not _num(e["q_comp"], 1.0):
                v.append(Violation(t, "evidence", f"{c} q_comp recomputation"))
            if not _num(e["q_obs"], min(e["q_net"], e["q_comp"])):
                v.append(Violation(t, "evidence", f"{c} overall QoE recomputation"))

        # ---- broader region flag (pre-noise maps) ------------------------
        b1, b2 = snap["caps"][EDGE1]["b_map"], snap["caps"][EDGE2]["b_map"]
        B_hat = 1 if abs(b1 - b2) / max(b1, b2, EPS_B) < B_REL else 0
        if rec["B"] != B_hat or snap["B"] != B_hat:
            v.append(Violation(t, "risk", "broader-region flag mismatch"))

        # ---- I3 window reconstruction (incl. transition-realised q_sw) ---
        dec = rec["decision"]
        incumbent = dec["incumbent"]
        if rp_incumbent is None:
            rp_incumbent = incumbent          # matched initial incumbent
        if incumbent != rp_incumbent:
            v.append(Violation(t, "authority", "incumbent differs from replayed chain"))

        exp_q_in = {}
        for c in CAPS:
            if t <= rp_lock_obs_until and c == rp_incumbent:
                exp_q_in[c] = Q_SW            # realised switching observation
            else:
                exp_q_in[c] = snap["caps"][c]["q_obs"]
            if not _num(rec["q_in"][c], exp_q_in[c]):
                v.append(Violation(t, "window", f"{c} window input != evidence "
                                                "(single-accounting / realised-lock)"))
            rp_windows[c].append(exp_q_in[c])
            if len(rp_windows[c]) > p["W_R"]:
                rp_windows[c].pop(0)
            if [round(z, 9) for z in rec["windows"][c]] != [round(z, 9) for z in rp_windows[c]]:
                v.append(Violation(t, "window", f"{c} window members mismatch"))
            qbar_hat = sum(rp_windows[c]) / len(rp_windows[c])
            if not _num(rec["qbar"][c], qbar_hat):
                v.append(Violation(t, "window", f"{c} q_bar recomputation"))

        # ---- I4 Regret + SRE + continuity --------------------------------
        aX = p["alpha_X"]
        for c in CAPS:
            xp = rec["X_prev"][c]
            if not _num(xp, rp_X[c]):
                v.append(Violation(t, "regret_sre", f"{c} prior X breaks continuity (eq 42)"))
            qb = sum(rp_windows[c]) / len(rp_windows[c])
            if not _num(rec["R_Q"][c], aX * (xp - qb)):
                v.append(Violation(t, "regret_sre", f"{c} Regret recomputation (eq 50)"))
            x_hat = clip01((1 - aX) * xp + aX * qb)
            if not _num(rec["X_real"][c], x_hat):
                v.append(Violation(t, "regret_sre", f"{c} X_real recomputation (eq 51)"))
            if not _num(rec["persisted_X"][c], x_hat):
                v.append(Violation(t, "lock_transition",
                                   f"{c} persisted state != X_real (persist X_real, never X_dec)"))
            rp_X[c] = x_hat

        # ---- I5 Risk recomputation ---------------------------------------
        tk = p["T_K"]
        for c in CAPS:
            r = rec["risk"][c]
            if c == incumbent:
                if not (_num(r["K_base"], 0.0) and _num(r["K_ctx"], 0.0)):
                    v.append(Violation(t, "risk", "incumbent Risk != 0"))
                continue
            kb_hat = k_base(rp_X[c], tk)
            kc_hat = P_NEXT * B_hat * kb_hat
            if not _num(r["K_base"], kb_hat):
                v.append(Violation(t, "risk", f"{c} K_base recomputation (candidate X_real)"))
            if not _num(r["K_ctx"], kc_hat):
                v.append(Violation(t, "risk", f"{c} K_ctx recomputation"))
            if not _num(r["X_dec"], clip01(rp_X[c] - kb_hat - kc_hat)):
                v.append(Violation(t, "risk", f"{c} X_dec recomputation (eq 56)"))

        # ---- I6-I8 support, preference, authority, tie -------------------
        rp_locked = t < rp_lock_until
        if dec["locked"] != rp_locked:
            v.append(Violation(t, "lock_transition", "lock status mismatch"))

        if not rp_locked and "V" not in dec:
            # replayed chain expects a decided boundary but the record carries
            # no decision fields — record/chain divergence (fault symptom)
            v.append(Violation(t, "authority", "decision fields missing under replayed lock state"))
        elif not rp_locked:
            supported_hat = [c for c in CAPS
                             if (Q_SW if (t <= rp_lock_obs_until and c == rp_incumbent)
                                 else snap["caps"][c]["q_obs"]) >= Q_HARD]
            if dec["supported"] != supported_hat:
                v.append(Violation(t, "support", "supported set mismatch"))

            V_hat = {}
            for o in CAPS:
                if o == incumbent:
                    V_hat[o] = clip01(rp_X[o])
                else:
                    kb = k_base(rp_X[o], tk)
                    V_hat[o] = clip01(rp_X[o] - kb - P_NEXT * B_hat * kb)
            for o in CAPS:
                if not _num(dec["V"][o], V_hat[o]):
                    v.append(Violation(t, "authority", f"{o} preference value mismatch"))

            Vs = {o: V_hat[o] for o in supported_hat}
            vmax = max(Vs.values())
            winners_hat = [o for o in supported_hat if Vs[o] >= vmax - p["tie_tol"]]
            if dec["winners"] != winners_hat:
                v.append(Violation(t, "authority", "winner set mismatch"))

            warm_hat = len(rp_windows[rp_incumbent]) < p["W_R"]
            # authority rule (eq 39): reproduce expected target + ground
            if incumbent not in supported_hat:
                cands = winners_hat
                if len(cands) > 1:
                    draw = tie_rng.random()
                    exp_target = cands[int(draw * len(cands))]
                    if dec["tied_draw"] is None or not _num(dec["tied_draw"], draw):
                        v.append(Violation(t, "tie_replay", "tied draw does not reproduce"))
                else:
                    exp_target = cands[0]
                exp_ground = "forced_reselection"
            elif incumbent in winners_hat:
                exp_target, exp_ground = incumbent, "retain_incumbent_winner"
            elif warm_hat:
                exp_target, exp_ground = incumbent, "warmup_retention"
            else:
                alts = [o for o in winners_hat if o != incumbent]
                if vmax <= Vs[incumbent] + p["eps_sw"]:
                    exp_target, exp_ground = incumbent, "margin_retention"
                elif len(alts) > 1:
                    draw = tie_rng.random()
                    exp_target = alts[int(draw * len(alts))]
                    exp_ground = "transfer"
                    if dec["tied_draw"] is None or not _num(dec["tied_draw"], draw):
                        v.append(Violation(t, "tie_replay", "tied draw does not reproduce"))
                else:
                    exp_target, exp_ground = alts[0], "transfer"

            if dec["target"] != exp_target:
                v.append(Violation(t, "authority", "authority outcome != declared rule"))
            if dec["ground"] != exp_ground:
                v.append(Violation(t, "authority", "authority ground mismatch"))
            if dec["target"] not in supported_hat:
                v.append(Violation(t, "support", "ordinary authority to unsupported capability"))

            # ---- I9 lock creation & successor ----------------------------
            if dec["target"] != incumbent:
                lc = rec["lock_created"]
                if (lc is None or lc["start"] != t or lc["end"] != t + DT_LOCK
                        or lc["target"] != dec["target"]):
                    v.append(Violation(t, "lock_transition", "transfer without conforming lock"))
                rp_incumbent = dec["target"]
                rp_lock_until = t + DT_LOCK
                rp_lock_obs_until = t + DT_LOCK
            else:
                if rec["lock_created"] is not None:
                    v.append(Violation(t, "lock_transition", "lock created without transfer"))
        else:
            if rec.get("lock_created") is not None:
                v.append(Violation(t, "lock_transition", "lock created during lock freeze"))

        if rec["next_state_id"] != {"trial": rec["trial_seed"], "t": t + 1}:
            v.append(Violation(t, "lock_transition", "successor state identifier mismatch"))

        prev_persisted = rec["persisted_X"]

    return v


# ---------------------------------------------------------------------------
# Fault injection (protocol s18): single faults on deep-copied valid records.
# Each injector returns (class, name, mutated_records, t_injected) or None if
# no eligible boundary exists in the trial.
# ---------------------------------------------------------------------------
def _decided(recs):
    return [r for r in recs if "V" in r["decision"]]


def _transfers(recs):
    return [r for r in recs if r["decision"].get("transferred")]


def _pick(rng, pool):
    return pool[rng.randrange(len(pool))] if pool else None


def make_faults(recs, rng):
    """Yield one instance of every defect type applicable to this trial."""
    out = []

    def add(cls, name, mutate, pool):
        r = _pick(rng, pool)
        if r is None:
            return
        m = copy.deepcopy(recs)
        mutate(m[r["t"]], m)
        out.append((cls, name, m, r["t"]))

    dec_pool = _decided(recs)
    tr_pool = _transfers(recs)
    alt_pool = [r for r in dec_pool
                if any(o != r["decision"]["incumbent"] and r["X_real"][o] > Q_SW + 0.02
                       for o in CAPS)]

    # ---- configuration ----------------------------------------------------
    add("configuration", "wrong_alpha_X",
        lambda r, m: r.update(alpha_X=r["alpha_X"] * 2), dec_pool)
    add("configuration", "wrong_risk_horizon",
        lambda r, m: r.update(T_K=r["T_K"] + 4), dec_pool)
    add("configuration", "wrong_qoe_mapping_version",
        lambda r, m: r["versions"].update(qoe="qoe-map-v3"), dec_pool)
    add("configuration", "wrong_contract_version",
        lambda r, m: r["versions"].update(contract="edca-protocol-v3"), dec_pool)
    add("configuration", "corrupted_config_hash",
        lambda r, m: r.update(config_hash="deadbeefdeadbeef"), dec_pool)
    add("configuration", "wrong_margin",
        lambda r, m: r.update(eps_sw=0.0), dec_pool)

    # ---- evidence / support ----------------------------------------------
    def swap_maps(r, m):
        c = r["snap"]["caps"]
        c[EDGE1], c[EDGE2] = c[EDGE2], c[EDGE1]
    add("evidence_support", "swapped_edge_maps", swap_maps, dec_pool)

    def stale(r, m):
        old = m[max(0, r["t"] - 5)]
        r["snap"] = copy.deepcopy(old["snap"])   # keeps old availability time
    add("evidence_support", "stale_evidence", stale,
        [r for r in dec_pool if r["t"] >= 5])

    def bad_noise(r, m):
        # mutate the edge whose map value is large enough for the changed
        # noise realisation to alter the evidence (a zero-map edge would make
        # the fault vacuous: identical evidence is not a defect)
        c = EDGE1 if r["snap"]["caps"][EDGE1]["b_map"] >= r["snap"]["caps"][EDGE2]["b_map"] else EDGE2
        e = r["snap"]["caps"][c]
        e["eps"] = e["eps"] - 0.04 if e["eps"] > 0 else e["eps"] + 0.04
    add("evidence_support", "changed_noise_seed", bad_noise,
        [r for r in dec_pool
         if max(r["snap"]["caps"][EDGE1]["b_map"], r["snap"]["caps"][EDGE2]["b_map"]) > 1.0])

    def unsupported_sel(r, m):
        weak = [o for o in CAPS if r["snap"]["caps"][o]["q_obs"] < Q_HARD]
        r["decision"]["target"] = weak[0]
        r["decision"]["transferred"] = True
        r["decision"]["ground"] = "transfer"
    add("evidence_support", "unsupported_selection", unsupported_sel,
        [r for r in dec_pool
         if any(r["snap"]["caps"][o]["q_obs"] < Q_HARD for o in CAPS)])

    def out_of_bound_noise(r, m):
        e = r["snap"]["caps"][EDGE2]
        e["eps"] = 0.09
        e["b_obs"] = e["b_map"] * 1.09
        e["q_net"] = q_net_edge(e["b_obs"])
        e["q_obs"] = min(e["q_net"], e["q_comp"])
    add("evidence_support", "noise_outside_declared_bound", out_of_bound_noise, dec_pool)

    # ---- experience / impact ---------------------------------------------
    add("experience_impact", "altered_prior_X",
        lambda r, m: r["X_prev"].update(edge1=clip01(r["X_prev"][EDGE1] + 0.07)), dec_pool)
    def alter_window(r, m):
        w = r["windows"][EDGE2]
        w[0] = w[0] - 0.05 if w[0] > 0.5 else w[0] + 0.05   # always a real change
    add("experience_impact", "altered_window_member", alter_window, dec_pool)

    def double_lock(r, m):
        tgt = r["decision"]["target"]
        r["q_in"][tgt] = Q_SW                     # charge lock in Regret at the
        r["windows"][tgt][-1] = Q_SW              # same boundary as base Risk
    add("experience_impact", "lock_in_regret_and_risk_same_boundary", double_lock,
        [r for r in tr_pool
         if abs(r["q_in"][r["decision"]["target"]] - Q_SW) > 1e-4])

    add("experience_impact", "risk_applied_to_incumbent",
        lambda r, m: r["risk"][r["decision"]["incumbent"]].update(
            K_base=DT_LOCK / r["T_K"] * 0.25), dec_pool)

    def persist_xdec(r, m):
        for o in CAPS:
            if o != r["decision"]["incumbent"] and r["risk"][o]["K_base"] > EPS_NUM:
                r["persisted_X"][o] = r["risk"][o]["X_dec"]
                return
    add("experience_impact", "persisted_X_dec",
        persist_xdec,
        [r for r in dec_pool
         if any(o != r["decision"]["incumbent"] and r["risk"][o]["K_base"] > 1e-4
                for o in CAPS)])

    def risk_from(src):
        def f(r, m):
            inc = r["decision"]["incumbent"]
            for o in CAPS:
                if o == inc:
                    continue
                if src == "incumbent":
                    ref = r["X_real"][inc]
                elif src == "other":
                    ref = r["X_real"][next(c for c in CAPS if c not in (o, inc))]
                elif src == "previous":
                    ref = r["X_prev"][o]
                else:
                    ref = 0.5
                kb = k_base(ref, r["T_K"])
                r["risk"][o] = {"K_base": kb, "K_ctx": P_NEXT * r["B"] * kb,
                                "X_dec": clip01(r["X_real"][o] - kb * (1 + P_NEXT * r["B"]))}
        return f
    for src in ("incumbent", "other", "previous", "fixed_soft_reference"):
        add("experience_impact", f"risk_from_{src}", risk_from(src), alt_pool)

    # ---- authority / transition ------------------------------------------
    def flip_margin(r, m):
        alts = [o for o in r["decision"]["winners"] if o != r["decision"]["incumbent"]]
        pool = alts or [o for o in CAPS if o != r["decision"]["incumbent"]]
        r["decision"]["target"] = pool[0]
        r["decision"]["transferred"] = True
        r["decision"]["ground"] = "transfer"
        r["lock_created"] = {"start": r["t"], "end": r["t"] + DT_LOCK, "target": pool[0]}
    add("authority_transition", "margin_retention_overridden", flip_margin,
        [r for r in dec_pool if r["decision"]["ground"] == "margin_retention"])

    def bad_tie(r, m):
        r["decision"]["tied_draw"] = 1.0 - r["decision"]["tied_draw"]
    add("authority_transition", "changed_tie_draw", bad_tie,
        [r for r in dec_pool if r["decision"].get("tied_draw") is not None])

    add("authority_transition", "omitted_lock",
        lambda r, m: r.update(lock_created=None), tr_pool)

    def alter_successor(r, m):
        nxt = r["t"] + 1
        if nxt < len(m):
            m[nxt]["X_prev"][EDGE1] = clip01(m[nxt]["X_prev"][EDGE1] + 0.05)
    add("authority_transition", "altered_successor_state", alter_successor,
        [r for r in dec_pool if r["t"] + 1 < len(recs)])

    def bad_next_id(r, m):
        r["next_state_id"] = {"trial": r["trial_seed"], "t": r["t"] + 3}
    add("authority_transition", "successor_identifier_mismatch", bad_next_id, dec_pool)

    return out


# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=30, help="clean trials per family")
    ap.add_argument("--fault-trials", type=int, default=10,
                    help="trials per family used for fault sampling rounds")
    ap.add_argument("--rounds", type=int, default=7,
                    help="fault sampling rounds per trial (different boundaries)")
    ap.add_argument("--params", default="../config/frozen_candidate_v1.json")
    ap.add_argument("--out", default="../results/mdr_table_v.json")
    args = ap.parse_args()

    with open(args.params) as f:
        params = dict(DEFAULT_PARAMS, **json.load(f)["params"])
    world = World()

    # ---- valid-record replay (acceptance) --------------------------------
    total_records = 0
    trials_ok = 0
    all_viol = []
    strata = set()
    for fam in FAMILIES:
        for i in range(args.trials):
            traj = Trajectory(fam, DEV_SEED_BASE[fam] + i, world,
                              amp_override=params.get("hover_amp"))
            res = run_trial(FullEDCA, traj, params, trace=True)
            viol = replay_trial(res["records"], params, world)
            total_records += len(res["records"])
            if not viol:
                trials_ok += 1
            else:
                all_viol.extend([(fam, traj.seed, w) for w in viol])
    print(f"valid-record replay: {trials_ok}/{args.trials * len(FAMILIES)} trials clean, "
          f"{total_records} records, {len(all_viol)} violations")
    for fam, seed, w in all_viol[:10]:
        print("   ", fam, seed, w)

    # ---- fault injection --------------------------------------------------
    rng = random.Random(20260729)
    per_class = {}
    misses = []
    for fam in FAMILIES:
        for i in range(args.fault_trials):
            traj = Trajectory(fam, DEV_SEED_BASE[fam] + i, world,
                              amp_override=params.get("hover_amp"))
            res = run_trial(FullEDCA, traj, params, trace=True)
            for _ in range(args.rounds):
                for cls, name, mutated, t_inj in make_faults(res["records"], rng):
                    viol = replay_trial(mutated, params, world)
                    d = per_class.setdefault(cls, {"n": 0, "detected": 0, "by": {}})
                    d["n"] += 1
                    b = d["by"].setdefault(name, [0, 0])
                    b[0] += 1
                    if viol:
                        d["detected"] += 1
                        b[1] += 1
                    else:
                        misses.append((fam, traj.seed, cls, name, t_inj))
                    rec = res["records"][t_inj]
                    strata.add((fam, rec["decision"]["incumbent"],
                                rec["decision"].get("target"), rec["B"],
                                rec["decision"]["locked"]))

    print("\nTable V — MDR conformance and injected-fault detection")
    print(f"  {'record class':<24}{'n':>6}{'detected':>10}{'rate':>8}")
    print(f"  {'valid records':<24}{total_records:>6}{total_records - len(all_viol):>10}"
          f"{(total_records - len(all_viol)) / total_records:>8.3f}")
    for cls in ("configuration", "evidence_support", "experience_impact",
                "authority_transition"):
        d = per_class.get(cls, {"n": 0, "detected": 0, "by": {}})
        rate = d["detected"] / d["n"] if d["n"] else 0.0
        print(f"  {cls:<24}{d['n']:>6}{d['detected']:>10}{rate:>8.3f}")
        for name, (n, det) in sorted(d["by"].items()):
            flag = "" if det == n else "   <-- MISSES"
            print(f"      {name:<40}{det:>4}/{n}{flag}")
    if misses:
        print(f"\n  UNDETECTED faults: {len(misses)}")
        for mfault in misses[:15]:
            print("   ", mfault)
    print(f"\n  strata covered (family, incumbent, target, B, locked): {len(strata)}")

    with open(args.out, "w") as f:
        json.dump({"eps_num": EPS_NUM, "valid_records": total_records,
                   "valid_violations": len(all_viol),
                   "classes": per_class,
                   "strata_covered": len(strata),
                   "misses": misses}, f, indent=1, default=str)
    print(f"  wrote {args.out}")


if __name__ == "__main__":
    main()

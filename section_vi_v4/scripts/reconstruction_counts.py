"""
Exact reconstruction counts (manuscript Sec. VI-C "Reconstruction and detection";
Definition 3).  Reports denominators, not rates:

    total valid records                 N
    selection reconstructed             n1 / N
    grounds reconstructed               n2 / N
    successor reconstructed             n3 / N
    fully reconstructed                 n4 / N
    maximum numerical error             max |z - z_hat|
    permitted tolerance                 EPS_NUM

Nothing here is a second replayer.  The verdicts are those of
replay_mdr.replay_trial, the independent replayer that consumes only the
persisted records, the frozen mappings and the frozen configuration; this
script only (a) attributes each of its violations to one level of Definition 3
and (b) records the largest numerical discrepancy it compared against EPS_NUM.

Attribution of replay_mdr invariants to the three levels (declared here, not in
the manuscript — see LEVEL_OF below):

  selection   the realised meta-decision m_t: supported set, winner set, target,
              tie draw, and that a decision exists at an unlocked boundary
  grounds     what permitted it: versions/configuration, capability evidence,
              window, Regret and X_real, Risk and X_dec, preference values,
              decision ground
  successor   the constructed next interface Z_{t+1}: persisted state, lock
              creation/span, successor identifier, AND agreement of the next
              record's opening state (prior X, incumbent, lock status) with the
              replayed chain.  A continuity violation raised at boundary t+1 is
              therefore charged to the successor of record t; at t = 0 it is
              charged to the grounds of record 0 (contract-declared prior).

Records are serialised to JSON and parsed back before replay, so the replayer
sees exactly what a persisted record carries.  Part B re-reads the controlled
witness records of Table V-B (run_table_v_b.py) and counts them per level.

Development bank only.  The held-out gate (protocol s23) is enforced: any seed
in 9000-9299 aborts the run.

Outputs (results/):
  reconstruction_counts.json   everything, machine-readable
  reconstruction_counts.csv    one row per record set
  reconstruction_counts.txt    the block as displayed
"""
import argparse
import csv
import hashlib
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay_mdr as R
from edca_core import (World, Trajectory, run_trial, FullEDCA, FAMILIES,
                       DEFAULT_PARAMS, config_hash)
from run_dev import DEV_SEED_BASE
import run_table_v_b as VB

LEVELS = ("selection", "grounds", "successor")
HELD_OUT = range(9000, 9450)


def level_of(viol):
    """Level of Definition 3 that a replay_mdr violation falsifies.
    Returns (level, shift): shift = -1 charges the previous record."""
    inv, d = viol["invariant"], viol["detail"]
    if inv in ("version_config", "evidence", "window", "risk"):
        return "grounds", 0
    if inv == "regret_sre":
        return ("successor", -1) if "continuity" in d else ("grounds", 0)
    if inv in ("support", "tie_replay"):
        return "selection", 0
    if inv == "authority":
        if "incumbent differs" in d:
            return "successor", -1
        if "preference value" in d or "ground mismatch" in d:
            return "grounds", 0
        return "selection", 0
    if inv == "lock_transition":
        if "lock status mismatch" in d:
            return "successor", -1
        return "successor", 0
    raise ValueError(f"unattributed invariant: {inv} / {d}")


def classify(records, violations):
    """Per-record booleans for each level, from the replayer's violations."""
    n = len(records)
    ok = {lv: [True] * n for lv in LEVELS}
    for v in violations:
        lv, shift = level_of(v)
        t = v["t"] + shift
        if t < 0:                      # opening state of the trial
            lv, t = "grounds", 0
        ok[lv][t] = False
    return ok


class NumTracker:
    """Wraps replay_mdr._num to record the largest |z - z_hat| it compares."""

    def __init__(self):
        self.n = 0
        self.max = 0.0
        self.line = None
        self.nonzero = 0
        self._orig = R._num

    def __enter__(self):
        def num(z, zh):
            d = abs(z - zh)
            self.n += 1
            if d > 0.0:
                self.nonzero += 1
            if d > self.max:
                self.max = d
                self.line = sys._getframe(1).f_lineno
            return d <= R.EPS_NUM
        R._num = num
        return self

    def __exit__(self, *a):
        R._num = self._orig


def persisted(records):
    """What a persisted record carries: canonical JSON, parsed back."""
    blob = json.dumps(records, sort_keys=True, separators=(",", ":"))
    return json.loads(blob), blob.encode()


def natural_records(params, world, n_trials):
    tot = {"N": 0, "selection": 0, "grounds": 0, "successor": 0, "full": 0,
           "trials": 0, "trials_clean": 0, "decided": 0, "locked": 0,
           "transfers": 0, "violations": 0}
    by_family, by_ground = {}, {}
    digest = hashlib.sha256()
    with NumTracker() as num:
        for fam in FAMILIES:
            f = by_family.setdefault(fam, {"N": 0, "selection": 0, "grounds": 0,
                                           "successor": 0, "full": 0})
            for i in range(n_trials):
                seed = DEV_SEED_BASE[fam] + i
                if seed in HELD_OUT:
                    raise SystemExit(f"held-out gate: seed {seed} refused")
                traj = Trajectory(fam, seed, world,
                                  amp_override=params.get("hover_amp"))
                res = run_trial(FullEDCA, traj, params, trace=True)
                recs, blob = persisted(res["records"])
                digest.update(blob)
                viol = R.replay_trial(recs, params, world)
                ok = classify(recs, viol)
                tot["trials"] += 1
                tot["trials_clean"] += 0 if viol else 1
                tot["violations"] += len(viol)
                for t, rec in enumerate(recs):
                    full = all(ok[lv][t] for lv in LEVELS)
                    for d in (tot, f):
                        d["N"] += 1
                        for lv in LEVELS:
                            d[lv] += ok[lv][t]
                        d["full"] += full
                    dec = rec["decision"]
                    tot["locked" if dec["locked"] else "decided"] += 1
                    tot["transfers"] += bool(dec.get("transferred"))
                    by_ground[dec["ground"]] = by_ground.get(dec["ground"], 0) + 1
    src = Path(R.__file__).read_text().splitlines()
    return {"counts": tot, "by_family": by_family,
            "by_decision_ground": dict(sorted(by_ground.items())),
            "numerical": {"comparisons": num.n,
                          "comparisons_with_nonzero_error": num.nonzero,
                          "max_abs_error": num.max,
                          "max_error_at": (None if num.line is None else
                                           f"replay_mdr.py:{num.line}: "
                                           f"{src[num.line - 1].strip()}"),
                          "tolerance": R.EPS_NUM,
                          "window_members": "compared after rounding to 1e-9 "
                                            "(exact agreement, not counted above)"},
            "records_sha256": digest.hexdigest()}


def fault_attribution(params, world, n_trials, rounds):
    """Non-vacuity check: which level does each injected fault falsify?"""
    rng = random.Random(20260729)
    out = {}
    for fam in FAMILIES:
        for i in range(n_trials):
            traj = Trajectory(fam, DEV_SEED_BASE[fam] + i, world,
                              amp_override=params.get("hover_amp"))
            res = run_trial(FullEDCA, traj, params, trace=True)
            for _ in range(rounds):
                for cls, name, mutated, _t in R.make_faults(res["records"], rng):
                    recs, _ = persisted(mutated)
                    viol = R.replay_trial(recs, params, world)
                    ok = classify(recs, viol)
                    d = out.setdefault(f"{cls}/{name}",
                                       {"n": 0, "detected": 0, "selection": 0,
                                        "grounds": 0, "successor": 0})
                    d["n"] += 1
                    d["detected"] += bool(viol)
                    for lv in LEVELS:
                        d[lv] += not all(ok[lv])
    return dict(sorted(out.items()))


def witness_records(root):
    """Part B: the controlled witness records of Table V-B, counted per level."""
    p = VB.load_params(root / "config/frozen_candidate_v1.json")
    p = dict(p, noise_level=0.05, gs_slope_w=p.get("gs_slope_w", 4),
             gs_horizon=p.get("gs_horizon", 6))
    world = World()
    out = {}
    for rep, (ver, fn) in VB.PROJECTIONS.items():
        d = out.setdefault(rep, {"projection_version": ver, "N": 0,
                                 "selection": 0, "grounds": 0, "successor": 0,
                                 "full": 0, "not_passed": {}})
        for case in VB.WITNESSES:
            h = VB.build_full_history(case, p, world)
            rec = json.loads(json.dumps(fn(h), default=str))
            sel, _ = VB.replay_selection(rec, h)
            grd, _ = VB.replay_grounds(rec, h)
            suc, _n, _ = VB.replay_successor(rec, h, case)
            d["N"] += 1
            for lv, res in (("selection", sel), ("grounds", grd), ("successor", suc)):
                d[lv] += res == "Pass"
                if res != "Pass":
                    k = f"{lv}:{res}"
                    d["not_passed"][k] = d["not_passed"].get(k, 0) + 1
            d["full"] += sel == grd == suc == "Pass"
    return out


def block(title, c, num=None):
    N = c["N"]
    lines = [title,
             f"  Total valid records:        {N}",
             f"  Selection reconstructed:    {c['selection']}/{N}",
             f"  Grounds reconstructed:      {c['grounds']}/{N}",
             f"  Successor reconstructed:    {c['successor']}/{N}",
             f"  Fully reconstructed:        {c['full']}/{N}"]
    if num is not None:
        lines += [f"  Maximum numerical error:    {num['max_abs_error']:.3e}",
                  f"  Permitted tolerance:        {num['tolerance']:.0e}"]
    return lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=30, help="trials per family")
    ap.add_argument("--fault-trials", type=int, default=10)
    ap.add_argument("--rounds", type=int, default=7)
    ap.add_argument("--params", default="../config/frozen_candidate_v1.json")
    ap.add_argument("--out", default="../results/reconstruction_counts")
    args = ap.parse_args()

    with open(args.params) as f:
        params = dict(DEFAULT_PARAMS, **json.load(f)["params"])
    world = World()
    root = Path(__file__).resolve().parent.parent

    nat = natural_records(params, world, args.trials)
    faults = fault_attribution(params, world, args.fault_trials, args.rounds)
    wit = witness_records(root)

    seeds = {fam: [DEV_SEED_BASE[fam], DEV_SEED_BASE[fam] + args.trials - 1]
             for fam in FAMILIES}
    result = {"bank": "development", "seed_ranges": seeds,
              "method": "FullEDCA", "params": params,
              "config_hash": config_hash(params),
              "natural_records": nat,
              "fault_attribution": {"fault_trials_per_family": args.fault_trials,
                                    "rounds": args.rounds, "by_fault": faults},
              "witness_records": wit}
    with open(args.out + ".json", "w") as f:
        json.dump(result, f, indent=1)

    with open(args.out + ".csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["record_set", "N", "selection", "grounds", "successor",
                    "full", "max_abs_error", "tolerance"])
        c = nat["counts"]
        w.writerow(["natural_full_edca_dev_bank", c["N"], c["selection"],
                    c["grounds"], c["successor"], c["full"],
                    repr(nat["numerical"]["max_abs_error"]), R.EPS_NUM])
        for fam, c in nat["by_family"].items():
            w.writerow([f"natural_full_edca_{fam}", c["N"], c["selection"],
                        c["grounds"], c["successor"], c["full"], "", R.EPS_NUM])
        for rep, c in wit.items():
            w.writerow([f"witness_{rep}", c["N"], c["selection"], c["grounds"],
                        c["successor"], c["full"], "", ""])

    c = nat["counts"]
    out = [f"development bank, seeds {seeds}; FullEDCA; config {config_hash(params)}",
           f"record set sha256 {nat['records_sha256']}", ""]
    out += block("A. Natural records (independent replay of persisted records)",
                 c, nat["numerical"])
    out += [f"  (trials clean {c['trials_clean']}/{c['trials']}; decided "
            f"{c['decided']}, lock-frozen {c['locked']}, transfers "
            f"{c['transfers']}; {nat['numerical']['comparisons']} numerical "
            f"comparisons, {nat['numerical']['comparisons_with_nonzero_error']} "
            f"with non-zero error)",
            f"  max error at: {nat['numerical']['max_error_at']}",
            f"  by decision ground: {nat['by_decision_ground']}", ""]
    for fam, cf in nat["by_family"].items():
        out.append(f"  {fam:<10} N={cf['N']}  sel {cf['selection']}  grd "
                   f"{cf['grounds']}  succ {cf['successor']}  full {cf['full']}")
    out += ["", "B. Controlled witness records (Table V-B), Pass counts"]
    for rep, cw in wit.items():
        out.append(f"  {rep:<28} N={cw['N']}  sel {cw['selection']}/{cw['N']}  "
                   f"grd {cw['grounds']}/{cw['N']}  succ {cw['successor']}/{cw['N']}"
                   f"  full {cw['full']}/{cw['N']}  {cw['not_passed'] or ''}")
    out += ["", "C. Injected faults: records sets in which each level is falsified",
            f"  {'fault':<58}{'n':>5}{'det':>5}{'sel':>5}{'grd':>5}{'succ':>5}"]
    tn = td = 0
    for name, d in faults.items():
        tn += d["n"]
        td += d["detected"]
        out.append(f"  {name:<58}{d['n']:>5}{d['detected']:>5}{d['selection']:>5}"
                   f"{d['grounds']:>5}{d['successor']:>5}")
    out.append(f"  {'total':<58}{tn:>5}{td:>5}")
    text = "\n".join(out)
    with open(args.out + ".txt", "w") as f:
        f.write(text + "\n")
    print(text)


if __name__ == "__main__":
    main()

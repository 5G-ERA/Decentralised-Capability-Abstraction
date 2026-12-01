"""
Persist E-DCA records for the independent replayer (replay_independent.mjs)
and compare its verdicts with replay_mdr.py's.

  python3 export_records.py export <dir>     # writes contract.json, valid.jsonl,
                                             #   faults.jsonl and python_verdicts.json
  node replay_independent.mjs <dir>/contract.json <dir>/valid.jsonl  <dir>/js_valid.json
  node replay_independent.mjs <dir>/contract.json <dir>/faults.jsonl <dir>/js_faults.json
  python3 export_records.py compare <dir>

The contract file carries the declared constants and frozen parameters as plain
numbers: it is the only thing the two replayers share.  Development bank only.
"""
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay_mdr as R
import edca_core as E
from run_dev import DEV_SEED_BASE
from reconstruction_counts import classify, LEVELS

FAULT_TRIALS = 3        # trials per family used for the fault cross-check


def export(d):
    d.mkdir(parents=True, exist_ok=True)
    with open("../config/frozen_candidate_v1.json") as f:
        p = dict(E.DEFAULT_PARAMS, **json.load(f)["params"])
    w = E.World()
    contract = {
        "tolerance": R.EPS_NUM, "config_hash": E.config_hash(p),
        "versions": {"contract": E.CONTRACT_VERSION, "qoe": E.QOE_VERSION,
                     "map": E.MAP_VERSION, "tie_generator": E.TIE_GENERATOR},
        "params": {k: p[k] for k in ("alpha_X", "eps_sw", "T_K", "W_R", "X0", "tie_tol")},
        "q_hard": E.Q_HARD, "q_switch": E.Q_SW, "q_local": E.Q_LOCAL,
        "lock_s": E.DT_LOCK, "p_next": E.P_NEXT, "border_rel": E.B_REL,
        "border_floor": E.EPS_B, "noise_bound": p["noise_level"],
        "corridor_length": w.length, "map_b0": w.b0, "map_slope": w.k,
        "signal_floor": 2.0, "signal_ceiling": 8.0,
    }
    (d / "contract.json").write_text(json.dumps(contract, indent=1))
    verdicts = {"valid": {}, "faults": {}}
    rng = random.Random(20260729)
    with (d / "valid.jsonl").open("w") as fv, (d / "faults.jsonl").open("w") as ff:
        for fam in E.FAMILIES:
            for i in range(30):
                seed = DEV_SEED_BASE[fam] + i
                assert seed not in range(9000, 9450)
                traj = E.Trajectory(fam, seed, w, amp_override=p.get("hover_amp"))
                recs = E.run_trial(E.FullEDCA, traj, p, trace=True)["records"]
                recs = json.loads(json.dumps(recs))
                fv.write(json.dumps({"id": f"valid:{seed}", "records": recs}) + "\n")
                viol = R.replay_trial(recs, p, w)
                verdicts["valid"][f"valid:{seed}"] = {"clean": not viol}
                if i < FAULT_TRIALS:
                    for k, (cls, name, mutated, t_inj) in enumerate(R.make_faults(recs, rng)):
                        mutated = json.loads(json.dumps(mutated))
                        fid = f"fault:{seed}:{cls}/{name}"
                        ff.write(json.dumps({"id": fid, "records": mutated}) + "\n")
                        viol = R.replay_trial(mutated, p, w)
                        ok = classify(mutated, viol)
                        verdicts["faults"][fid] = {
                            "clean": not viol,
                            "broken": [lv for lv in LEVELS if not all(ok[lv])]}
    (d / "python_verdicts.json").write_text(json.dumps(verdicts, indent=1))
    print(f"exported {len(verdicts['valid'])} valid trials and "
          f"{len(verdicts['faults'])} fault sets to {d}")


def compare(d):
    py = json.loads((d / "python_verdicts.json").read_text())
    out = []
    for kind in ("valid", "faults"):
        js = {t["id"]: t for t in json.loads((d / f"js_{kind}.json").read_text())["trials"]}
        same_clean = sum(js[i]["clean"] == v["clean"] for i, v in py[kind].items())
        line = f"{kind}: {len(py[kind])} sets; clean/not-clean verdict agrees in {same_clean}"
        if kind == "faults":
            det_py = sum(not v["clean"] for v in py[kind].values())
            det_js = sum(not js[i]["clean"] for i in py[kind])
            same_lv = sum(sorted(js[i]["broken"]) == sorted(v["broken"])
                          for i, v in py[kind].items())
            line += (f"; detected by replay_mdr.py {det_py}, by the independent replayer "
                     f"{det_js}; same falsified levels in {same_lv}")
            diff = [i for i, v in py[kind].items()
                    if sorted(js[i]["broken"]) != sorted(v["broken"])]
            if diff:
                line += f"; differing: {diff[:5]}"
        out.append(line)
    jv = json.loads((d / "js_valid.json").read_text())
    out.append(f"independent replayer on valid records: {jv['totals']} ; numerical {jv['numerical']}")
    text = "\n".join(out)
    (d / "comparison.txt").write_text(text + "\n")
    print(text)


def faults_all(d):
    """Every injected fault set of replay_mdr.py at its defaults (same seeded
    stream, same order: 10 trials per family, 7 rounds), written to stdout as
    JSON lines for the independent replayer; replay_mdr's verdicts go to
    python_verdicts_all.json."""
    d.mkdir(parents=True, exist_ok=True)
    with open("../config/frozen_candidate_v1.json") as f:
        p = dict(E.DEFAULT_PARAMS, **json.load(f)["params"])
    w = E.World()
    rng = random.Random(20260729)
    verdicts, k = {}, 0
    for fam in E.FAMILIES:
        for i in range(10):
            seed = DEV_SEED_BASE[fam] + i
            assert seed not in range(9000, 9450)
            traj = E.Trajectory(fam, seed, w, amp_override=p.get("hover_amp"))
            recs = E.run_trial(E.FullEDCA, traj, p, trace=True)["records"]
            for rnd in range(7):
                for cls, name, mutated, t_inj in R.make_faults(recs, rng):
                    mutated = json.loads(json.dumps(mutated))
                    fid = f"fault:{k}:{seed}:{rnd}:{cls}/{name}"
                    k += 1
                    sys.stdout.write(json.dumps({"id": fid, "records": mutated}) + "\n")
                    viol = R.replay_trial(mutated, p, w)
                    ok = classify(mutated, viol)
                    verdicts[fid] = {"clean": not viol,
                                     "broken": [lv for lv in LEVELS if not all(ok[lv])]}
    (d / "python_verdicts_all.json").write_text(json.dumps(verdicts))
    sys.stderr.write(f"exported {k} fault sets\n")


def compare_all(d):
    py = json.loads((d / "python_verdicts_all.json").read_text())
    js = {t["id"]: t for t in json.loads((d / "js_faults_all.json").read_text())["trials"]}
    n = len(py)
    det_py = sum(not v["clean"] for v in py.values())
    det_js = sum(not js[i]["clean"] for i in py)
    same = sum(sorted(js[i]["broken"]) == sorted(v["broken"]) for i, v in py.items())
    by = {}
    for i in py:
        c = i.split(":", 4)[4].split("/")[0]
        by.setdefault(c, [0, 0])
        by[c][0] += 1
        by[c][1] += not js[i]["clean"]
    text = (f"all injected faults: {n} sets; detected by replay_mdr.py {det_py}, by the "
            f"independent replayer {det_js}; same falsified levels in {same}; "
            f"independent replayer by class (detected/sets): "
            + ", ".join(f"{c} {v[1]}/{v[0]}" for c, v in by.items()))
    (d / "comparison_all.txt").write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    mode, d = sys.argv[1], Path(sys.argv[2])
    {"export": export, "compare": compare, "faults-all": faults_all,
     "compare-all": compare_all}[mode](d)

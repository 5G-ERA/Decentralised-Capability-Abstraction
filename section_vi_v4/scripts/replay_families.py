"""
Reconstruction across the scenario families, with both replayers.

  python3 replay_families.py export <dir>    records, contracts and the Python
                                             replayer's verdicts, per family
  (then, per family)  node replay_independent.mjs <contract> <jsonl> <out>
  python3 replay_families.py compare <dir>

Per family and setting, on its development trajectories and full E-DCA:
  * valid records: replay_s (Python) verdict; on S-base also replay_mdr's,
    which must be identical;
  * injected faults: replay_mdr's 24 fault types on the first FAULT_TRIALS
    trajectories, plus one fault of the new evidence rule
    (predicted_carries_executed_compute: a non-incumbent edge recorded with an
    executed compute quality);
  * the independent JavaScript replayer on the same files.
Development bank only.
"""
import copy
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import edca_core as E
import replay_mdr as R
import replay_s as RS
import scenarios as S
import param_study as P
from reconstruction_counts import classify, LEVELS

FAULT_TRIALS = 4
SETTINGS = {"provisional": {"T_R": 2, "half_life": 6.7, "eps_sw": 0.028, "T_K": 6.9,
                            "p_next": 0.26}}
FAMILIES = ("S-base", "S-dip", "S-load", "S-asym")


def new_fault(recs, rng):
    pool = [r for r in recs if "V" in r["decision"]]
    r = pool[rng.randrange(len(pool))]
    m = copy.deepcopy(recs)
    inc = r["decision"]["incumbent"]
    c = next(e for e in (E.EDGE1, E.EDGE2) if e != inc)
    e = m[r["t"]]["snap"]["caps"][c]
    e["q_comp"] = 0.5
    e["q_obs"] = min(e["q_net"], 0.5)
    return "evidence_support", "predicted_carries_executed_compute", m


def export(d):
    d.mkdir(parents=True, exist_ok=True)
    base = P.base_params()
    settings = dict(SETTINGS, frozen=P.frozen_setting(base))
    summary = {}
    for tag, s in settings.items():
        p, pn = P.params_of(base, s), s["p_next"]
        for name in FAMILIES:
            scn = S.SCENARIOS[name]
            K = S.contract_of(scn, p, pn)
            key = f"{name}__{tag}"
            (d / f"{key}__contract.json").write_text(json.dumps(K, indent=1))
            rng = random.Random(20261129)
            verd = {"valid": {}, "faults": {}}
            n_rec = clean_rec = mdr_same = mdr_n = 0
            with P.p_next(pn), (d / f"{key}__valid.jsonl").open("w") as fv, \
                    (d / f"{key}__faults.jsonl").open("w") as ff:
                for i, (period, seed) in enumerate(S.dev_bank(name)):
                    tr = S.build(scn, period, seed)
                    recs = json.loads(json.dumps(S.run(E.FullEDCA, tr, p, pn, trace=True)["records"]))
                    fv.write(json.dumps({"id": f"valid:{seed}", "records": recs}) + "\n")
                    viol = RS.replay(recs, K)
                    verd["valid"][f"valid:{seed}"] = {"clean": not viol}
                    n_rec += len(recs)
                    clean_rec += len(recs) if not viol else 0
                    if name == "S-base":
                        mdr_n += 1
                        mdr_same += (not R.replay_trial(recs, p, E.World())) == (not viol)
                    period_first = i < FAULT_TRIALS or (name != "S-base" and 15 <= i < 15 + FAULT_TRIALS)
                    if not period_first:
                        continue
                    faults = []
                    for c, nm, m, t_inj in R.make_faults(recs, rng):
                        if nm == "noise_outside_declared_bound":
                            # replay_mdr hard-codes 0.09, which is inside S-asym's 10 % bound:
                            # use this family's own bound plus 0.04
                            m = copy.deepcopy(recs)
                            e = m[t_inj]["snap"]["caps"][E.EDGE2]
                            e["eps"] = scn.noise[E.EDGE2] + 0.04
                            e["b_obs"] = e["b_map"] * (1.0 + e["eps"])
                            e["q_net"] = E.q_net_edge(e["b_obs"])
                            e["q_obs"] = min(e["q_net"], e["q_comp"])
                        faults.append((c, nm, m))
                    faults.append(new_fault(recs, rng))
                    for cls, nm, mutated in faults:
                        mutated = json.loads(json.dumps(mutated))
                        fid = f"fault:{seed}:{cls}/{nm}"
                        ff.write(json.dumps({"id": fid, "records": mutated}) + "\n")
                        viol = RS.replay(mutated, K)
                        ok = classify(mutated, viol)
                        verd["faults"][fid] = {"clean": not viol,
                                               "broken": [lv for lv in LEVELS if not all(ok[lv])]}
                        if name == "S-base":
                            v2 = R.replay_trial(mutated, p, E.World())
                            ok2 = classify(mutated, v2)
                            mdr_n += 1
                            mdr_same += ([lv for lv in LEVELS if not all(ok2[lv])]
                                         == verd["faults"][fid]["broken"])
            (d / f"{key}__python.json").write_text(json.dumps(verd))
            summary[key] = {"records": n_rec, "clean_records": clean_rec,
                            "fault_sets": len(verd["faults"]),
                            "faults_detected": sum(not v["clean"] for v in verd["faults"].values()),
                            "replay_mdr_agreement": [mdr_same, mdr_n] if mdr_n else None}
            print(key, summary[key], flush=True)
    (d / "summary_python.json").write_text(json.dumps(summary, indent=1))


def compare(d):
    summ = json.loads((d / "summary_python.json").read_text())
    lines = [f"{'family / setting':<26}{'records':>9}{'py clean':>10}{'js clean':>10}"
             f"{'faults':>8}{'py det':>8}{'js det':>8}{'same levels':>13}{'js max err':>12}"
             f"{'  replay_mdr agreement (S-base)'}"]
    for key, s in summ.items():
        py = json.loads((d / f"{key}__python.json").read_text())
        jv = json.loads((d / f"{key}__js_valid.json").read_text())
        jf = {t["id"]: t for t in json.loads((d / f"{key}__js_faults.json").read_text())["trials"]}
        same = sum(sorted(jf[i]["broken"]) == sorted(v["broken"]) for i, v in py["faults"].items())
        undet = [i for i, v in py["faults"].items() if v["clean"] or jf[i]["clean"]]
        lines.append(f"{key:<26}{s['records']:>9}{s['clean_records']:>10}{jv['totals']['full']:>10}"
                     f"{s['fault_sets']:>8}{s['faults_detected']:>8}"
                     f"{sum(not jf[i]['clean'] for i in py['faults']):>8}{same:>13}"
                     f"{jv['numerical']['max_abs_error']:>12.1e}"
                     f"  {s['replay_mdr_agreement'] or ''}")
        for i in undet[:4]:
            lines.append(f"      undetected by one replayer: {i}")
    text = "\n".join(lines)
    (d / "comparison_families.txt").write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    {"export": export, "compare": compare}[sys.argv[1]](Path(sys.argv[2]))

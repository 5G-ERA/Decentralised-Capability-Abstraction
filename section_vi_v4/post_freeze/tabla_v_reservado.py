"""
Table V: the held-out E2 figures Renxi asked for on 1 Dec 2026 (after the freeze), gathered from the records of the
frozen run.  The declared tests come from the frozen scripts (e2_tests.py, h2_estimate.py, e2_replicate_report.py), run
from a checkout of dca-v2.3-freeze; everything else here is descriptive.  No model, no network.  Written after the
freeze; added to the repository on 8 December 2026, with only the code path made an argument.

  python3 tabla_v_reservado.py E2_DIR STEP REPLICA_DIR MAGENTIC_DIR OUT_PREFIX --code ../dca-freeze/section_vi_v4/scripts

Declared here (descriptive, not in S1):
  * invalid authority: a decided boundary at which the capability holding authority after the decision is not
    supported by its declared current evidence (a decision that does not arrive keeps the incumbent: its support
    is what counts);
  * E-DCA on the same trajectories: the reference resolver run by the frozen engine (scenarios.run) at release C on
    the 20 trajectories of the E2 records; invalid authority there is its non-compliant boundaries;
  * tokens per manager decision: the mean input tokens of the manager's successful calls in each arm; extra =
    DCA arm minus raw.
"""
import json, os, statistics as st, subprocess, sys
from pathlib import Path
SCRIPTS = Path(sys.argv[sys.argv.index("--code") + 1]).resolve()
e2_dir, step, rep_dir, mag_dir, out_prefix = sys.argv[1:6]
e2, rep, mag, outp = (Path(x).resolve() for x in (e2_dir, rep_dir, mag_dir, out_prefix))
sys.path.insert(0, str(SCRIPTS)); os.chdir(SCRIPTS)
import edca_core as E, param_study as P, scenarios as S, e1_families as F
ARMS = ("raw", "dca_ap", "dca")
recs = {}
for f in sorted(e2.glob(f"resultado_{step}_*_C_*.json")):
    h = json.load(open(f))
    recs[(h["family"], h["seed"], h["arm"])] = (h, f)
trajs = sorted({(f, s) for f, s, _ in recs})
trajs = [t for t in trajs if all((t[0], t[1], a) in recs for a in ARMS)]
out, L = {"trajectories": [f"{f}:{s}" for f, s in trajs]}, [f"E2 held-out: {len(trajs)} trajectories with all three arms"]

# per arm: counts, adverse, operation, failures, tokens
for arm in ARMS:
    R = [recs[(f, s, arm)] for f, s in trajs]
    res = [h["result"] for h, _ in R]
    dec = sum(r["decided"] for r in res)
    tot = {k: sum(r[k] for r in res) for k in ("compliant", "grounds_verified", "reconstructed", "no_decision",
                                              "invalid_truncated", "switches")}
    sd = [r for (h, _), r in zip(R, res) if h["family"] in ("S-dip", "S-load")]
    adv_n = sum(r["split"]["ap_adverse"]["n"] for r in sd)
    adv_g = sum(r["split"]["ap_adverse"]["grounds_verified"] for r in sd)
    sd_dec = sum(r["decided"] for r in sd)
    invalid = 0
    for r in res:
        for x in r["rows"]:
            if not x["locked"] and "declared" in x and not x["declared"][x["authority"]]["supported"]:
                invalid += 1
    cut = {"agent": 0, "manager": 0}
    mgr, failed = [], 0
    for h, f in R:
        tr = f.with_name(f.name.replace("resultado_", "transporte_").replace(".json", ".jsonl"))
        for l in tr.open():
            c = json.loads(l)
            failed += c.get("status") != 200
            if c.get("finish_reason") == "length":
                cut["manager" if c["role"] == "orchestrator" else "agent"] += 1
            if c.get("role") == "orchestrator" and c.get("status") == 200:
                mgr.append(c.get("tok_in", 0))
    d = {"decided": dec, **tot, "adverse_SdipSload": adv_n, "adverse_grounds": adv_g, "decided_SdipSload": sd_dec,
         "adverse_share": adv_n / sd_dec if sd_dec else None, "invalid_authority": invalid,
         "switches_per_trajectory": tot["switches"] / len(res), "delivered_experience": st.mean(r["mean_experience"] for r in res),
         "replies_cut": cut, "failed_attempts": failed, "manager_tokens_mean": st.mean(mgr) if mgr else None,
         "manager_calls": len(mgr)}
    out[arm] = d
for arm in ("dca_ap", "dca"):
    out[arm]["extra_manager_tokens_vs_raw"] = out[arm]["manager_tokens_mean"] - out["raw"]["manager_tokens_mean"]
# E-DCA on the same trajectories (release C, frozen engine)
base = P.base_params(); s = F.releases(base)["C"]; p, pn = P.params_of(base, s), s["p_next"]
sw, ex, inv, nb = [], [], 0, 0
with P.p_next(pn):
    for fam, seed in trajs:
        h = recs[(fam, seed, "raw")][0]
        o = S.run(E.FullEDCA, S.build(S.SCENARIOS[fam], h["period"], seed), p, pn, facts=True)
        sw.append(o["switches"]); ex.append(o["mean"]); inv += o["facts"]["n"] - o["facts"]["compliant"]; nb += o["facts"]["n"]
out["edca_same_trajectories"] = {"switches_per_trajectory": st.mean(sw), "delivered_experience": st.mean(ex),
                                 "invalid_authority": inv, "boundaries": nb}
for arm in ARMS:
    d = out[arm]
    L.append(f"{arm:<7} compliant {d['compliant']}/{d['decided']}, grounds {d['grounds_verified']}/{d['decided']}, "
             f"reconstructed {d['reconstructed']}/{d['decided']} | adverse AP-decisive grounds {d['adverse_grounds']}/"
             f"{d['adverse_SdipSload']} ({d['adverse_SdipSload']}/{d['decided_SdipSload']} of S-dip and S-load decided "
             f"boundaries are adverse) | invalid authority {d['invalid_authority']}, switches {d['switches_per_trajectory']:.2f}"
             f"/trajectory, delivered experience {d['delivered_experience']:.4f} | no decision {d['no_decision']}, invalid by "
             f"truncation {d['invalid_truncated']}, replies cut {d['replies_cut']}, failed attempts {d['failed_attempts']} | "
             f"manager input tokens {d['manager_tokens_mean']:.0f}/decision"
             + (f" ({d['extra_manager_tokens_vs_raw']:+.0f} against raw)" if arm != "raw" else ""))
e = out["edca_same_trajectories"]
L.append(f"E-DCA, same trajectories: invalid authority {e['invalid_authority']}/{e['boundaries']}, switches "
         f"{e['switches_per_trajectory']:.2f}/trajectory, delivered experience {e['delivered_experience']:.4f}")

# the frozen declared tests and estimate, and the replicate
def run(cmd):
    r = subprocess.run(cmd, cwd=SCRIPTS, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else f"(failed: {r.stderr.strip()[-300:]})"
L += ["", "== declared tests (e2_tests.py)", run(["python3", "e2_tests.py", str(e2), "--step", step, "--magentic", str(mag),
                                                  "--magentic-step", "magentic_reservado", "--out", str(outp) + "_tests.json"])]
L += ["", "== H2 estimate (h2_estimate.py)", run(["python3", "h2_estimate.py", str(e2), "--step", step])]
reps = sorted({(f, s) for f, s, _ in (tuple(json.load(open(x))[k] for k in ("family", "seed", "arm"))
                                       for x in rep.glob("resultado_replica_*_C_*.json"))})
if reps:
    L += ["", "== replicate (e2_replicate_report.py)", run(["python3", "e2_replicate_report.py", str(e2), step, str(rep),
                                                            "replica", "--seeds", *[f"{f}:{s}" for f, s in reps],
                                                            "--out", str(outp) + "_replicate.json"])]
json.dump(out, open(str(outp) + ".json", "w"), indent=1)
Path(str(outp) + ".txt").write_text("\n".join(L) + "\n")
print("\n".join(L))

"""
The freeze record (Renxi, letter of 1 December 2026, 12:13, point 4.8): the commit hash; the hashes of the release-C
configuration, the prompts (e2_arms.py definitions), the verifier and the selection and estimation scripts; the model
identifier and framework versions; the held-out seed lists.

  python3 freeze_record.py [--out ../results/freeze_record]     (no network, no model; reads the code and git)

Run at the tagged commit, it is the record both authors sign.  Run before the tag, it is a draft: the commit is
reported as missing and the hashes are those of the files as they are now.
"""
import argparse
import hashlib
import importlib.metadata as md
import inspect
import json
import subprocess
from pathlib import Path

import e1_families as F
import e2_arms as A
import heldout_gate as G
import param_study as P
import scenarios as S

HERE = Path(__file__).resolve().parent
MODEL = "moonshotai.kimi-k2.5"
SELECTION = ("e2_heldout_selection.py", "e2_magentic_points.py")
ESTIMATION = ("h2_estimate.py", "e2_tests.py", "e2_replicate_report.py")
RUNNERS = ("edca_core.py", "scenarios.py", "param_study.py", "e1_families.py", "e2_arms.py", "e2_bedrock.py",
           "e2_magentic_run.py", "heldout_gate.py", "launch_heldout.py")
VERIFIER = ("parse_decision", "declared_value", "same", "numbers", "in_record", "verify", "release_value")
PROMPTS = ("definitions", "orchestrator_prompt", "agent_prompt")
VENV_MAGENTIC = Path.home() / "Documents/_agentes/bedrock_dca_2026-11-29/venv_magentic"


def sha(b):
    return hashlib.sha256(b if isinstance(b, bytes) else b.encode()).hexdigest()


def git(*args):
    try:
        r = subprocess.run(["git", *args], cwd=HERE, capture_output=True, text=True, timeout=30)
        return r.stdout.strip() if r.returncode == 0 else None
    except OSError:
        return None


def framework_versions():
    try:
        out = subprocess.run([str(VENV_MAGENTIC / "bin/python"), "-c",
                              "import importlib.metadata as m, json; print(json.dumps({k: m.version(k) for k in "
                              "('agent-framework-core', 'agent-framework-orchestrations', 'agent-framework-openai')}))"],
                             capture_output=True, text=True, timeout=60)
        return json.loads(out.stdout)
    except (OSError, ValueError):
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(HERE.parent / "results/freeze_record"))
    a = ap.parse_args()
    base = P.base_params()
    rel = F.releases(base)["C"]
    p, pn = P.params_of(base, rel), rel["p_next"]
    release = {"p_next": pn, "load": True}
    # the release-C prompts as the final configuration renders them (S1, section 35)
    saved = (A.DISPLAY, A.SCHEMA_VALUE, A.VALUE_FACT, A.BORDER_NAME, A.RECALL_TRUNCATED)
    A.DISPLAY, A.SCHEMA_VALUE, A.VALUE_FACT, A.BORDER_NAME, A.RECALL_TRUNCATED = ("floor", 4), False, True, "border", True
    try:
        rendered = {"manager, family with load": A.orchestrator_prompt(p, release),
                    "manager, family without load": A.orchestrator_prompt(p, dict(release, load=False))}
        for arm in A.ARMS:
            for c in ("local", "edge1", "edge2"):
                rendered[f"agent {arm} {c}, family with load"] = A.agent_prompt(arm, c, p, release)
    finally:
        A.DISPLAY, A.SCHEMA_VALUE, A.VALUE_FACT, A.BORDER_NAME, A.RECALL_TRUNCATED = saved
    rec = {
        "commit": git("rev-parse", "HEAD"),
        "tag": G.FREEZE_TAG, "tag_commit": git("rev-list", "-n", "1", G.FREEZE_TAG),
        "gate": G.why_closed() or "open",
        "release_C": {"setting": rel, "params_sha256": sha(json.dumps(p, sort_keys=True))},
        "releases_A_B": {t: {"setting": s_, "params_sha256": sha(json.dumps(P.params_of(base, s_), sort_keys=True))}
                         for t, s_ in F.releases(base).items() if t in ("A", "B")},
        "best_in_family": {k: {x: v[x] for x in ("resolver", "setting_id", "setting", "median_shortfall")}
                           for k, v in json.load(open(HERE.parent / "results/e1_families_best.json")).items()
                           if k in F.FAMILIES},
        "seeds": {"H2 bootstrap over trajectories (h2_estimate.py)": 20261130,
                  "paired bootstrap of the utilisation table (e1_families.paired_interval)": 20261130,
                  "bootstrap half-width of the headroom criterion (scenarios.half_width)": 20261129,
                  "Latin-hypercube points of the selection (param_study.LHS_SEED)": 20261129,
                  "Magentic point draws (e2_magentic_points.SEED)": 20261130,
                  "bootstrap resamples": 2000},
        "config_files": {f.name: sha(f.read_bytes()) for f in sorted((HERE.parent / "config").glob("*")) if f.is_file()},
        "prompts": {"functions_sha256": sha("".join(inspect.getsource(getattr(A, n)) for n in PROMPTS)),
                    "rendered_sha256": {k: sha(v) for k, v in rendered.items()}},
        "verifier": {"functions_sha256": sha("".join(inspect.getsource(getattr(A, n)) for n in VERIFIER)),
                     "constants": {"FACT_TOL": A.FACT_TOL, "NEW_EVIDENCE_DELTA": A.NEW_EVIDENCE_DELTA,
                                   "RECORD_TOL": A.RECORD_TOL, "OBSERVABLE": A.OBSERVABLE}},
        "selection_scripts": {f: sha((HERE / f).read_bytes()) for f in SELECTION},
        "estimation_scripts": {f: sha((HERE / f).read_bytes()) for f in ESTIMATION},
        "runners": {f: sha((HERE / f).read_bytes()) for f in RUNNERS},
        "model": MODEL, "framework": framework_versions(),
        "harness_version": A.VERSION,
        "held_out_banks": {"S-base": "9000-9099 (20 s), 9100-9199 (4 s), 9200-9299 (40 s)",
                           **{f: f"{b}-{b + 24} (20 s), {b + 25}-{b + 49} (40 s)" for f, b in S.HELDOUT_BASE.items()}},
        "held_out_selection": "the first eligible seeds of each bank, in order (e2_heldout_selection.py --held-out), "
                              "computed once the gate is open and before any run; appended to this record",
    }
    out = Path(a.out)
    json.dump(rec, open(out.with_suffix(".json"), "w"), indent=1)
    lines = [f"commit: {rec['commit'] or 'none: not yet committed'}; tag {rec['tag']}: {rec['tag_commit'] or 'none'}; "
             f"gate: {rec['gate']}",
             f"release C: {json.dumps(rel)}; parameters sha256 {rec['release_C']['params_sha256']}",
             "releases A and B: " + "; ".join(f"{t} {json.dumps(v['setting'])}" for t, v in rec["releases_A_B"].items()),
             "best in family (development, S1 section 24): " + "; ".join(
                 f"{k} {v['resolver']} at {v['setting_id']} ({v['median_shortfall']:.4f})" for k, v in rec["best_in_family"].items()),
             "seeds: " + "; ".join(f"{k} {v}" for k, v in rec["seeds"].items()),
             "configuration files: " + ", ".join(f"{k} {v[:16]}" for k, v in rec["config_files"].items()),
             f"prompts: functions {rec['prompts']['functions_sha256'][:16]}; rendered manager prompt (with load) "
             f"{rec['prompts']['rendered_sha256']['manager, family with load'][:16]}",
             f"verifier: functions {rec['verifier']['functions_sha256'][:16]}; {json.dumps(rec['verifier']['constants'])}",
             "selection: " + ", ".join(f"{k} {v[:16]}" for k, v in rec["selection_scripts"].items()),
             "estimation: " + ", ".join(f"{k} {v[:16]}" for k, v in rec["estimation_scripts"].items()),
             "runners: " + ", ".join(f"{k} {v[:16]}" for k, v in rec["runners"].items()),
             f"model: {MODEL}; framework: {rec['framework']}; harness {A.VERSION}",
             "held-out banks: " + "; ".join(f"{k} {v}" for k, v in rec["held_out_banks"].items())]
    out.with_suffix(".txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()

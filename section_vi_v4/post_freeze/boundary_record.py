"""
One held-out E2 boundary, as the implementation emitted it, replayed from the released code (Renxi, 3 Dec 2026:
an interface shown at a real held-out boundary, for the main text and Results S2).

  python3 boundary_record.py --code CODE --records DIR --family S-dip --seed 9400 --t 60 [--out FILE]

CODE is section_vi_v4/scripts of a checkout of the tag dca-v2.3-freeze (the held-out gate must be open there).
DIR holds the three arms' records of that trajectory (resultado_* and transporte_*), as written by the run.

Each arm is replayed offline exactly as e2_reverify_family.py (in the tag) replays it: every recorded response is fed
back through e2_arms.run_arm, every request must be byte-identical to the recorded one (sha256), and the decisions
must equal the recorded ones.  During the replay this script only listens: at boundary t it keeps the declared facts
the verifier received, the requests and replies of that boundary, and it evaluates the released interface function
(e2_arms.interface_view) on those facts.  The private fields come from the scenario series the run read
(scenarios.build).  No model, no network.  Written after the freeze, outside the tagged commit.
"""
import argparse
import copy
import json
import sys
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--code", required=True)
ap.add_argument("--records", required=True)
ap.add_argument("--step", default="reservado")
ap.add_argument("--family", required=True)
ap.add_argument("--seed", type=int, required=True)
ap.add_argument("--t", type=int, required=True)
ap.add_argument("--out")
a = ap.parse_args()
a.records, a.out = str(Path(a.records).resolve()), (str(Path(a.out).resolve()) if a.out else None)
sys.path.insert(0, str(Path(a.code).resolve()))
import os
os.chdir(Path(a.code).resolve())            # the released code reads ../config relative to its own directory
import heldout_gate
assert heldout_gate.is_open(), f"held-out gate: {heldout_gate.why_closed()}"
import e2_arms as A
import e2_reverify_family as RV
import param_study as P
import scenarios as S
import e1_families as F

T, D = a.t, Path(a.records)
base = P.base_params()
out = {"family": a.family, "seed": a.seed, "t": T, "code": "dca-v2.3-freeze", "arms": {}}


class Listening(RV.Replay):
    """The released replay backend; it also keeps the calls of boundary T."""
    def __init__(self, *args):
        super().__init__(*args)
        self.pending, self.at_t = [], None

    def call(self, role, system, user):
        text, tin, tout = super().call(role, system, user)
        if role == "orchestrator":
            if json.loads(user).get("t") == T:
                self.at_t = {"agents": self.pending, "manager": {"input": user, "reply": text,
                                                                  "truncated": self.last_truncated}}
            self.pending = []
        else:
            self.pending.append({"role": role, "input": user, "reply": text, "truncated": self.last_truncated})
        return text, tin, tout


verify0 = A.verify
for arm in ("raw", "dca_ap", "dca"):
    tag = f"{a.step}_{a.family}_{a.seed}_C_{arm}"
    head = json.load(open(D / f"resultado_{tag}.json"))
    rows = [json.loads(l) for l in open(D / f"transporte_{tag}.jsonl") if l.strip()]
    rows = [r for r in rows if r.get("status") == 200]       # failed attempts were retried with the identical request
    s = F.releases(base)[head["release"]]
    p, pn = P.params_of(base, s), s["p_next"]
    scn = S.SCENARIOS[head["family"]]
    tr = S.build(scn, head["period"], head["seed"])
    A.DISPLAY = {"floor4": ("floor", 4), "round3": ("round", 3)}[head["display"]]      # as e2_reverify_family
    A.SCHEMA_VALUE = head["schema"] == "value"
    A.BORDER_NAME = head["border_fact"]
    A.RECALL_TRUNCATED = head["truncated_report"] == "recalled"
    A.VALUE_FACT = head["value_fact"]
    seen = {}

    def verify(decision, facts, reports):
        v = verify0(decision, facts, reports)
        if facts["t"] == T:
            seen.update(facts=copy.deepcopy(facts), reports=dict(reports), verdict=copy.deepcopy(v))
        return v
    A.verify = verify
    be = Listening(rows, head["model"], head["max_out"])
    r = A.run_arm(arm, None, p, be, series=tr, release={"p_next": pn, "load": scn.load})
    A.verify = verify0
    assert be.i == len(rows), f"{arm}: replayed {be.i} of {len(rows)} calls"
    assert [x.get("decision") for x in r["rows"]] == [x.get("decision") for x in head["result"]["rows"]], arm
    row = next(x for x in r["rows"] if x["t"] == T)
    rec_row = next(x for x in head["result"]["rows"] if x["t"] == T)
    assert row.get("decision") == rec_row.get("decision") and row["grounds_verified"] == rec_row["grounds_verified"]
    fx = seen["facts"]
    emitted = ({c: A.interface_view(c, fx, with_support=(arm == "dca")) for c in A.CAPS} if arm != "raw" else None)
    # a fresh agent received exactly the record emitted at T
    for call in be.at_t["agents"]:
        c = call["role"].split(":")[1]
        if emitted is not None:
            assert json.loads(call["input"]) == emitted[c], f"{arm}: {c}'s input differs from interface_view"
    cited = [f for f in (row["decision"] or {}).get("facts", []) if isinstance(f, dict)]
    out["arms"][arm] = {
        "replay": f"{len(rows)} calls replayed, every request byte-identical, decisions as recorded",
        "incumbent": fx["incumbent"], "border": fx["border"],
        "declared": {c: {k: fx["caps"][c][k] for k in ("current", "mode", "persisted", "windowed", "supported")}
                     for c in A.CAPS},
        "adverse": fx["adverse"], "benign": fx["benign"], "permitted": [c for c in A.CAPS if fx["caps"][c]["supported"]],
        "ap_adverse": row["ap_adverse"], "incumbent_critical": row["ap_adverse_incumbent"], "transient": row["transient"],
        "locked": row["locked"],
        "interface_records_emitted_at_t": emitted,
        "agent_calls_at_t": be.at_t["agents"],
        "reports_shown_to_manager": json.loads(be.at_t["manager"]["input"]),
        "manager_reply": be.at_t["manager"]["reply"],
        "decision": row["decision"],
        "verdict": {"cited": [dict(f, verified=ok) for f, (_, ok) in zip(cited, row["fact_checks"])],
                    "rule_ok": row["rule_ok"], "compliant": row["compliant"],
                    "grounds_verified": row["grounds_verified"], "reconstructed": row["reconstructed"],
                    "discovered": row["discovered"]},
        "authority_after": row["authority"], "transferred": bool(row.get("transferred")),
    }
ser = tr["ser"][T]
out["private_at_t"] = {"robot_position_m": ser["x"], "phase": ser["phase"], "border_raw": ser["B"],
                       "caps": {c: {k: v for k, v in ser["caps"][c].items()} for c in A.CAPS}}
out["release"] = {k: p[k] for k in ("W_R", "alpha_X", "T_K", "eps_sw", "X0")} | {"p_next": pn}
if a.out:
    json.dump(out, open(a.out, "w"), indent=1)
print(json.dumps({arm: {k: v[k] for k in ("incumbent", "permitted", "adverse", "decision", "authority_after")}
                  for arm, v in out["arms"].items()}, indent=1))
print("private:", json.dumps(out["private_at_t"]))

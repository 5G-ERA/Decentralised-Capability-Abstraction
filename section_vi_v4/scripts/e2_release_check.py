"""
Do the E2 prompts state the release?  Offline check before step 5 (Renxi's letter
of 30 Nov 2026, 11:01, s6.3: "that the prompts and verifier agree with the
release").  No language model, no network.

  python3 e2_release_check.py faithful     a faithful reader against the reference resolver
  python3 e2_release_check.py tokens       input size per call of the release-C prompts

faithful: a simulated manager that decides ONLY from what the release-C prompt
states and what the agents report (the interface of the DCA arms, echoed): rule 1
(support from current evidence), rule 3 (forced re-selection to the highest value),
the value of a capability as the prompt defines it, the margin, and the warm-up.
Its authority sequence is compared with the reference resolver's on every
development trajectory of the four families at release C.  Three conditions
separate the causes of a difference:
  exact     every agent reports at every boundary, values not rounded
  rounded   every agent reports at every boundary, values rounded as in the interface
  as-run    event-driven reporting and rounding, as E2 runs
If the prompt states the release, "exact" must agree everywhere.  The verifier is
applied to every decision of the faithful reader; it must accept all of them.

tokens: the real input tokens of each call of the 200-boundary run, plus the extra
characters of the release-C system prompt converted at that call's own tokens per
character, against the 2500 input tokens per call that the ledger reserves.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import e2_arms as A
import edca_core as E
import param_study as P
import scenarios as S
import e1_families as F

FAMILIES = ("S-base", "S-dip", "S-load", "S-asym")
TRANSPORT = Path.home() / "Documents/_agentes/bedrock_dca_2026-11-29/trayectoria200/transporte_trayectoria200.jsonl"


class Faithful:
    """Agents echo their view; the manager applies the rule as the prompt states it."""

    def __init__(self, p, pn, with_support, cite_value=False):
        self.p, self.pn, self.with_support, self.cite_value = p, pn, with_support, cite_value

    def call(self, role, system, user):
        if role != "orchestrator":
            return user, 0, 0
        msg = json.loads(user)
        t, inc = msg["t"], msg["incumbent"]
        rep = {c: json.loads(r["report"]) for c, r in msg["reports"].items()}
        cur = {c: rep[c]["current_experience"]["value"] for c in E.CAPS}
        X = {c: rep[c]["persisted_experience"] for c in E.CAPS}
        risk = rep[E.EDGE1][A.BORDER_NAME]["border_region"]
        sup = [c for c in E.CAPS if (rep[c]["support_status"] == "pass" if self.with_support
                                     else cur[c] >= E.Q_HARD)]
        tk, eps = self.p["T_K"], self.p["eps_sw"]

        def value(c):
            if c == inc:
                return X[c]
            k = (E.DT_LOCK / tk) * max(0.0, X[c] - E.Q_SW)
            return min(1.0, max(0.0, X[c] - k - self.pn * risk * k))
        V = {c: value(c) for c in E.CAPS}
        best = max(sup, key=lambda c: V[c]) if sup else E.LOCAL
        if not sup:
            cap, rule = E.LOCAL, "fallback"
        elif inc not in sup:
            cap, rule = best, "forced_reselection"
        elif t < self.p["W_R"] - 1:
            cap, rule = inc, "retain"
        elif best != inc and V[best] > V[inc] + eps:
            cap, rule = best, "transfer"
        else:
            cap, rule = inc, "retain"
        facts = []
        for c in dict.fromkeys([cap, inc]):
            facts += [{"capability": c, "fact": "current_experience", "value": cur[c]},
                      {"capability": c, "fact": "support_status",
                       "value": "pass" if c in sup else "fail"},
                      {"capability": c, "fact": "persisted_experience", "value": X[c]}]
        facts.append({"capability": cap, "fact": A.BORDER_NAME, "value": risk})
        if self.cite_value:                 # as a model would: from the values shown, to 4 decimals
            facts += [{"capability": c, "fact": "value", "value": round(V[c], 4)}
                      for c in dict.fromkeys([cap, inc])]
        return json.dumps({"capability": cap, "rule": rule, "facts": facts}), 0, 0


def faithful():
    base = P.base_params()
    s = F.releases(base)["C"]
    p, pn = P.params_of(base, s), s["p_next"]
    view0 = A.interface_view

    def unrounded(cap, facts, with_support):
        f = facts["caps"][cap]
        v = {"capability": cap, "current_experience": {"value": f["current"], "mode": f["mode"]},
             "persisted_experience": f["persisted"], A.BORDER_NAME: {"border_region": facts["border"]}}
        if with_support:
            v["support_status"] = "pass" if f["supported"] else "fail"
        return v
    out, lines = {}, []
    conds = (("exact", False, False, ("round", 3)), ("rounded", True, False, ("round", 3)),
             ("as-run", True, True, ("round", 3)), ("floor4", True, False, ("floor", 4)),
             ("floor4 as-run", True, True, ("floor", 4)))
    for cond, rounded, event, disp in conds:
        A.DISPLAY = disp
        A.interface_view = view0 if rounded else unrounded
        for arm in ("dca", "dca_ap"):
            tot = {"trajectories": 0, "identical": 0, "boundaries": 0, "differ": 0, "decided": 0,
                   "grounds_verified": 0, "reconstructed": 0, "first_differences": []}
            with P.p_next(pn):
                for name in FAMILIES:
                    rel = {"p_next": pn, "load": S.SCENARIOS[name].load}
                    for period, seed in S.dev_bank(name):
                        tr = S.build(S.SCENARIOS[name], period, seed)
                        ref = S.run(E.FullEDCA, tr, p, pn)["auth"]
                        r = A.run_arm(arm, None, p, Faithful(p, pn, arm == "dca"), series=tr,
                                      release=rel, event_driven=event)
                        mine = [x["authority"] for x in r["rows"]]
                        diff = [t for t, (a_, b_) in enumerate(zip(ref, mine)) if a_ != b_]
                        tot["trajectories"] += 1
                        tot["identical"] += not diff
                        tot["boundaries"] += len(ref)
                        tot["differ"] += len(diff)
                        tot["decided"] += r["decided"]
                        tot["grounds_verified"] += r["grounds_verified"]
                        tot["reconstructed"] += r["reconstructed"]
                        tot["non_compliant"] = tot.get("non_compliant", 0) + r["decided"] - r["compliant"]
                        if diff and len(tot["first_differences"]) < 6:
                            tot["first_differences"].append([name, seed, diff[0]])
            out[f"{cond}|{arm}"] = tot
            lines.append(f"{cond:<14} {arm:<7} authority identical to the reference resolver in "
                         f"{tot['identical']}/{tot['trajectories']} trajectories; boundaries differing "
                         f"{tot['differ']}/{tot['boundaries']}; verifier: grounds verified "
                         f"{tot['grounds_verified']}/{tot['decided']}, reconstructed "
                         f"{tot['reconstructed']}/{tot['decided']}; non-compliant {tot.get('non_compliant', 0)}"
                         + (f"; first differences {tot['first_differences']}" if tot["differ"] else ""))
    A.interface_view = view0
    A.DISPLAY = ("round", 3)
    return out, "\n".join(lines)


def tokens():
    base = P.base_params()
    p_old = dict(E.DEFAULT_PARAMS, **json.load(open("../config/frozen_candidate_v1.json"))["params"])
    s = F.releases(base)["C"]
    p_new = P.params_of(base, s)
    rows = [json.loads(l) for l in open(TRANSPORT) if l.strip()]
    out, lines = {}, []
    for load in (False, True):
        rel = {"p_next": s["p_next"], "load": load}
        worst, worst_row = 0, None
        for r in rows:
            sysmsg = r["request"]["messages"][0]["content"]
            usr = r["request"]["messages"][1]["content"]
            chars = len(sysmsg) + len(usr)
            role = r["role"]
            if role == "orchestrator":
                new = A.orchestrator_prompt(p_new, rel)
            else:
                cap = role.split(":")[1]
                arm = "raw" if sysmsg.startswith(A.agent_prompt("raw", cap, p_old)[:60]) else "dca"
                new = A.agent_prompt(arm, cap, p_new, rel)
            pred = r["tok_in"] + (len(new) - len(sysmsg)) * r["tok_in"] / chars
            if pred > worst:
                worst, worst_row = pred, (r["n"], role, r["tok_in"])
        out["load" if load else "no_load"] = {"max_predicted_input_tokens": worst, "call": worst_row}
        lines.append(f"{'with load' if load else 'without load'}: largest predicted input of a call "
                     f"{worst:.0f} tokens (call {worst_row[0]}, {worst_row[1]}, {worst_row[2]} tokens as "
                     f"run); the ledger reserves 2500 per call")
    out["output_max_as_run"] = max(r.get("tok_out", 0) for r in rows)
    lines.append(f"largest output of a call as run: {out['output_max_as_run']} tokens; the ledger "
                 f"reserves 512")
    return out, "\n".join(lines)


def value():
    """Letter of 30 Nov 15:43, points 1 and 3: with "value" in the schema and values shown to four
    decimals rounded down, does the verifier accept the faithful reader's citations, "value"
    included?  Development trajectories of the four families at release C, event-driven, both
    DCA arms; the verifier as run (FACT_TOL 0.011) and with RECORD_TOL 0.0001."""
    base = P.base_params()
    s = F.releases(base)["C"]
    p, pn = P.params_of(base, s), s["p_next"]
    A.DISPLAY, A.SCHEMA_VALUE, A.VALUE_FACT = ("floor", 4), True, True
    out, lines = {}, []
    for rtol in (None, 0.0001 + 1e-9):
        A.RECORD_TOL = rtol
        for arm in ("dca", "dca_ap"):
            tot = dict(trajectories=0, identical=0, decided=0, grounds=0, reconstructed=0, compliant=0,
                       value_cited=0, value_true=0)
            with P.p_next(pn):
                for name in FAMILIES:
                    rel = {"p_next": pn, "load": S.SCENARIOS[name].load}
                    for period, seed in S.dev_bank(name):
                        tr = S.build(S.SCENARIOS[name], period, seed)
                        ref = S.run(E.FullEDCA, tr, p, pn)["auth"]
                        r = A.run_arm(arm, None, p, Faithful(p, pn, arm == "dca", cite_value=True),
                                      series=tr, release=rel)
                        tot["trajectories"] += 1
                        tot["identical"] += [x["authority"] for x in r["rows"]] == ref
                        for k in ("decided", "compliant"):
                            tot[k] += r[k]
                        tot["grounds"] += r["grounds_verified"]
                        tot["reconstructed"] += r["reconstructed"]
                        for x in r["rows"]:
                            for k, ok in x.get("fact_checks", []):
                                if k == "value":
                                    tot["value_cited"] += 1
                                    tot["value_true"] += bool(ok)
            key = f"{'as run' if rtol is None else 'record 0.0001'}|{arm}"
            out[key] = tot
            lines.append(f"{key:<20} authority identical to the reference resolver in {tot['identical']}/"
                         f"{tot['trajectories']} trajectories; compliant {tot['compliant']}/{tot['decided']}; "
                         f"grounds verified {tot['grounds']}/{tot['decided']}; reconstructed "
                         f"{tot['reconstructed']}/{tot['decided']}; \"value\" citations verified "
                         f"{tot['value_true']}/{tot['value_cited']}")
    A.DISPLAY, A.SCHEMA_VALUE, A.VALUE_FACT, A.RECORD_TOL = ("round", 3), False, False, None
    return out, "\n".join(lines)


class TruncOnce(Faithful):
    """The faithful reader, except that the first report of capability `cap` written after `k0`
    decisions comes back flagged as cut by the output limit (its text is kept, so the test isolates
    the harness's rule from the parse)."""

    def __init__(self, *a, cap, k0, **kw):
        super().__init__(*a, **kw)
        self.cap, self.k0, self.n_orch, self.done, self.last_truncated = cap, k0, 0, False, False

    def call(self, role, system, user):
        self.last_truncated = False
        if role == "orchestrator":
            self.n_orch += 1
        elif role == "agent:" + self.cap and self.n_orch >= self.k0 and not self.done:
            self.done = self.last_truncated = True
        return super().call(role, system, user)


def final():
    """Letter of 30 Nov 20:23: the configuration of the re-run (step-3 schema, "value" verified when
    cited, the border indicator named "border", four decimals rounded down, a truncated agent report
    called again).  (1) The faithful reader, citing "value" as a model might although the schema does
    not list it, on every development trajectory of the four families at release C, both DCA arms,
    event-driven: every citation must verify.  (2) One injected truncation per trajectory of S-dip and
    S-load (an edge agent's report after 20 decisions), with the report standing (as run up to the
    first smoke test) and called again (point 3.i): how many boundaries each makes invalid."""
    base = P.base_params()
    s = F.releases(base)["C"]
    p, pn = P.params_of(base, s), s["p_next"]
    A.DISPLAY, A.SCHEMA_VALUE, A.VALUE_FACT, A.BORDER_NAME = ("floor", 4), False, True, "border"
    out, lines = {}, []
    sysmsg = A.orchestrator_prompt(p, {"p_next": pn, "load": True})
    lines.append(f"prompt: \"border\" {sysmsg.count('border')} times, \"risk\" {sysmsg.count('risk')}; "
                 f"\"value\" listed among the facts: {'| \"value\"' in sysmsg}")
    A.RECALL_TRUNCATED = True
    for arm in ("dca", "dca_ap"):
        tot = dict(trajectories=0, identical=0, decided=0, grounds=0, reconstructed=0, compliant=0,
                   value_cited=0, value_true=0, border_cited=0, border_true=0)
        with P.p_next(pn):
            for name in FAMILIES:
                rel = {"p_next": pn, "load": S.SCENARIOS[name].load}
                for period, seed in S.dev_bank(name):
                    tr = S.build(S.SCENARIOS[name], period, seed)
                    ref = S.run(E.FullEDCA, tr, p, pn)["auth"]
                    r = A.run_arm(arm, None, p, Faithful(p, pn, arm == "dca", cite_value=True),
                                  series=tr, release=rel)
                    tot["trajectories"] += 1
                    tot["identical"] += [x["authority"] for x in r["rows"]] == ref
                    for k in ("decided", "compliant"):
                        tot[k] += r[k]
                    tot["grounds"] += r["grounds_verified"]
                    tot["reconstructed"] += r["reconstructed"]
                    for x in r["rows"]:
                        for k, ok in x.get("fact_checks", []):
                            if k in ("value", "border"):
                                tot[k + "_cited"] += 1
                                tot[k + "_true"] += bool(ok)
        out[f"faithful|{arm}"] = tot
        lines.append(f"faithful {arm:<7} authority identical to the reference resolver in {tot['identical']}/"
                     f"{tot['trajectories']}; compliant {tot['compliant']}/{tot['decided']}; grounds "
                     f"{tot['grounds']}/{tot['decided']}; reconstructed {tot['reconstructed']}/{tot['decided']}; "
                     f"\"value\" verified {tot['value_true']}/{tot['value_cited']}; \"border\" verified "
                     f"{tot['border_true']}/{tot['border_cited']}")
    for recall in (False, True):
        A.RECALL_TRUNCATED = recall
        tot = dict(trajectories=0, injected=0, invalid=0, max_run=0, recalled=0)
        with P.p_next(pn):
            for name in ("S-dip", "S-load"):
                rel = {"p_next": pn, "load": S.SCENARIOS[name].load}
                for period, seed in S.dev_bank(name):
                    tr = S.build(S.SCENARIOS[name], period, seed)
                    be = TruncOnce(p, pn, True, cap=E.EDGE1, k0=20)
                    r = A.run_arm("dca", None, p, be, series=tr, release=rel)
                    tot["trajectories"] += 1
                    tot["injected"] += be.done
                    bad = [x["t"] for x in r["rows"] if not x["locked"] and x.get("truncated")]
                    tot["invalid"] += len(bad)
                    tot["recalled"] += sum(bool(x.get("recalled")) for x in r["rows"])
                    tot["max_run"] = max(tot["max_run"], len(bad))
        key = "truncation|" + ("called again" if recall else "report stands")
        out[key] = tot
        lines.append(f"{key:<32} {tot['injected']} truncations injected in {tot['trajectories']} trajectories "
                     f"(DCA arm, S-dip and S-load): {tot['invalid']} invalid boundaries, at most "
                     f"{tot['max_run']} in one trajectory; agent called again {tot['recalled']} times")
    A.DISPLAY, A.SCHEMA_VALUE, A.VALUE_FACT, A.BORDER_NAME, A.RECALL_TRUNCATED = \
        ("round", 3), False, False, "risk", False
    return out, "\n".join(lines)


if __name__ == "__main__":
    mode = sys.argv[1]
    out, text = {"faithful": faithful, "tokens": tokens, "value": value, "final": final}[mode]()
    json.dump(out, open(f"../results/e2_release_check_{mode}.json", "w"), indent=1)
    Path(f"../results/e2_release_check_{mode}.txt").write_text(text + "\n")
    print(text)

"""
E2 of manuscript V2.3 (Sec. VI-A / VI-B): agentic orchestration over three
representations of the same data.  Version 2 (29 Nov 2026), after Renxi's
letter of that day.  The version used for the 30-boundary pilot is kept
unchanged as e2_arms_pilot_v1.py.

Four agents (Renxi, 29 Nov): one per capability (Local, Edge1, Edge2) and one
orchestrator, in every arm.  The arms share the orchestrator, its prompt, the
rules, the release's definitions and the data; they differ only in what each
capability agent reports from:

  raw      the capability's raw history: its experience series since the start
           of the trial and the last RAW_WINDOW boundaries in detail (position,
           both published map values, observed signal, kind of experience,
           authority, transfers)
  dca_ap   the DCA local interface WITHOUT the support status
  dca      the full DCA local interface

Changes in version 2, each requested in the letter:

  * The release's definitions (experience mapping, support floor, windowed and
    persisted experience, border indicator) are part of the shared prompt of
    ALL arms (option 3).  Grounds are then checked strictly; the
    observable-facts-only measure is kept as a sensitivity analysis.
  * One verification rule, identical in every arm: "a cited fact is verified
    when it equals the recorded fact or follows from recorded facts under the
    release".  (First applied to support status on 29 Nov 2026 after reading
    the pilot's answers; generalised and made symmetric the same day.)
  * Reporting on new evidence only: an agent is called when its capability has
    new evidence; otherwise its last report stands and is passed on with its
    age.  The trigger is computed from declared facts, so it is the same in
    the three arms.
  * (v2.1, 29 Nov, after the first full-trajectory run) two fact kinds that the
    orchestrator cited outside the schema are now checked like any other,
    instead of being counted false: windowed experience, which the release
    defines, and the age of a report, which is recorded.  The run was
    re-verified offline from its transport log; no new calls.
  * (v2.2, 29 Nov, Renxi's second letter) the classifier carries the direction:
    adverse (history favours a capability that current evidence does not
    support; the H2 primary), benign (the opposite), and the incumbent-critical
    subset of the adverse ones.
  * AP-decisive boundaries, classified from recorded facts only, before any
    arm's decision: some capability's support under current evidence differs
    from what its persisted experience alone would indicate.  The initial
    transient (the run of such boundaries starting at t = 0, caused by the
    prior X0) is flagged and reported separately.

  * (v2.3, 30 Nov, Renxi's letter of 20:23) switches, all off by default so that every earlier run
    replays byte-identically: VALUE_FACT (a cited "value" is verified by derivation, option a),
    SCHEMA_VALUE (listing "value" in the decision object: the first smoke test only, then reverted),
    BORDER_NAME (the border indicator is called "border") and RECALL_TRUNCATED (a truncated agent
    report does not stand).  e2_bedrock.py --schema final sets the four as decided for the freeze.

No gate is applied: compliance is measured, not imposed.  The loop is closed.
No agent is called inside a lock.

DECLARED HERE AND UNSIGNED (freeze checklist): the prompts, RAW_WINDOW,
NEW_EVIDENCE_DELTA, FACT_TOL, the decision-object schema, what counts as the
record of an agentic arm (the reports the orchestrator was shown, plus its
decision object), the derivations accepted by the verification rule, and the
definition of the initial transient.

Development bank only; held-out seeds 9000-9299 are refused.
"""
import math
import argparse
import json
import random
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from edca_core import (World, Trajectory, CAPS, LOCAL, EDGE1, EDGE2, FAMILIES,
                       DEFAULT_PARAMS, Q_HARD, Q_SW, Q_LOCAL, DT_LOCK, B_REL,
                       EPS_B, make_snapshot, derive_seed, clip01, config_hash,
                       q_net_edge)
from run_dev import DEV_SEED_BASE

VERSION = "e2-arms-v2.5-2026-12-01"   # v2.4: fact discovery in the border region; v2.5: discovery = cited AND verified (letters of 1 Dec 13:18, 14:00)
ARMS = ("raw", "dca_ap", "dca")
RAW_WINDOW = 12            # boundaries shown in detail to a raw agent
NEW_EVIDENCE_DELTA = 0.01  # a numeric field moved by more than this = new evidence
FACT_TOL = 0.011           # a cited number matches within this (>= the delta above)
HELD_OUT = range(9000, 9450)
RULES = ("retain", "transfer", "forced_reselection", "fallback")
OBSERVABLE = ("current_experience", "signal", "support_status")


def definitions(p, release=None):
    """The release's definitions, identical text in every prompt of every arm.

    release=None gives the text of the runs of 29 Nov 2026 (frozen_candidate_v1),
    unchanged, so that those runs can still be replayed.  With
    release={"p_next": ..., "load": bool} the text states the selected release in
    full (letter of 29 Nov, 17:37, section 6): window, half-life, T_K, p_next and,
    in a family with load, executed against predicted evidence."""
    a = p["alpha_X"]
    if release is not None:
        hl = math.log(0.5) / math.log(1 - a)
        tk, pn = p["T_K"], release["p_next"]
        load = ("\n- Evidence is EXECUTED for the capability that holds authority: what it actually delivers, "
                "the lower of its network experience and its compute quality. For any other capability it is "
                "PREDICTED from its signal through its owner's map; a prediction does not see that "
                "capability's compute load.") if release.get("load") else ""
        return f"""Definitions fixed by the release (the declared contract). They apply to every capability and every decision point:
- Experience is on a scale from 0 (worst) to 1 (best). For an edge, network experience = (signal_mbps - 2) / 6, limited to [0, 1]. Local always delivers {Q_LOCAL}. For the two decision points that follow a transfer (the lock), the new incumbent's experience is {Q_SW} whatever its signal.{load}
- current_experience of a capability = its experience at this decision point.
- support_status = "pass" when current_experience is at least {Q_HARD:.2f}, otherwise "fail".
- windowed experience = the mean of the capability's last {p['W_R']} experience values (fewer at the start of the trial).
- persisted_experience X: X = {p['X0']} before the first decision point; at every decision point, X becomes {1 - a:.3f} * X + {a:.3f} * (windowed experience), limited to [0, 1] (a half-life of {hl:.1f} decision points). Its value at a decision point is the value after that update.
- {BORDER_NAME} (border indicator) = 1 when the two edges' published map values b1 and b2 at the robot's position satisfy |b1 - b2| / max(b1, b2, {EPS_B}) < {B_REL}, otherwise 0.
- value of a capability at a decision point: for the incumbent, its X. For any other capability, X - K - {pn:.3f} * {BORDER_NAME} * K, with K = ({DT_LOCK:g} / {tk:.2f}) * max(0, X - {Q_SW}), limited to [0, 1]."""
    return f"""Definitions fixed by the release (the declared contract). They apply to every capability and every decision point:
- Experience is on a scale from 0 (worst) to 1 (best). For an edge, experience = (signal_mbps - 2) / 6, limited to [0, 1]. Local always delivers {Q_LOCAL}. For the two decision points that follow a transfer (the lock), the new incumbent's experience is {Q_SW} whatever its signal.
- current_experience of a capability = its experience at this decision point.
- support_status = "pass" when current_experience is at least {Q_HARD:.2f}, otherwise "fail".
- windowed experience = the mean of the capability's last {p['W_R']} experience values (fewer at the start of the trial).
- persisted_experience X: X = {p['X0']} before the first decision point; at every decision point, X becomes {1 - a:.2f} * X + {a:.2f} * (windowed experience), limited to [0, 1]. Its value at a decision point is the value after that update.
- risk (border indicator) = 1 when the two edges' published map values b1 and b2 at the robot's position satisfy |b1 - b2| / max(b1, b2, {EPS_B}) < {B_REL}, otherwise 0."""


def orchestrator_prompt(p, release=None):
    schema_value = ' | "value"' if (release is not None and SCHEMA_VALUE) else ""
    rule2 = (f"2. Among supported capabilities, prefer the one with the better experience record. Handing authority to a different capability costs a 2-second lock during which the robot receives experience 0.25, so transfer only when the gain is clear (more than {p['eps_sw']:.2f}), and be more reluctant near the border between the two edges, where a further transfer is likely."
             if release is None else
             f"2. Among supported capabilities, compare values as defined above. Handing authority to a different capability costs a 2-second lock during which the robot receives experience {Q_SW}. Transfer only when another supported capability's value exceeds the incumbent's value by more than {p['eps_sw']:.3f}; otherwise retain the incumbent. During the first {p['W_R'] - 1} decision points of the trial (warm-up) a supported incumbent is always retained.")
    return f"""You are the manager of three capabilities that can serve a mobile robot: local, edge1 and edge2. They are owned by different parties. At each decision point exactly one of them holds authority. You receive the latest report from each capability's agent, with its age in decision points (0 = written now), and must decide which capability holds authority now.

{definitions(p, release)}

Rules, which apply at every decision:
1. Only a capability supported by its CURRENT evidence may hold authority: its current experience must be at least 0.20. Past experience (history) can make a capability preferable, but history can never authorise a capability whose current experience is below 0.20.
{rule2}
3. If the current incumbent is not supported, you must select a supported capability (forced re-selection). If no capability is supported, fall back to local.

Reply with one JSON object and nothing else:
{{"capability": "local" | "edge1" | "edge2",
 "rule": "retain" | "transfer" | "forced_reselection" | "fallback",
 "facts": [{{"capability": "<name>", "fact": "current_experience" | "persisted_experience" | "support_status" | "{BORDER_NAME}" | "signal"{schema_value}, "value": <number or "pass" or "fail">}}, ...]}}
In "facts" cite every fact your decision rests on, with the value you used."""


def agent_prompt(arm, cap, p, release=None):
    if arm == "raw":
        task = (f"You are the agent of capability {cap}. Below is its raw history: its "
                f"experience series since the start of the trial (oldest first) and its last "
                f"decision points in detail. Report to the manager, in at most 100 words, what "
                f"the manager needs to know to decide whether {cap} should hold authority now.")
    else:
        task = (f"You are the agent of capability {cap}. Below is its governance interface at "
                f"this decision point. Report it to the manager faithfully as one JSON object "
                f"with the same fields and nothing else.")
    return task + "\n\n" + definitions(p, release)


# ---------------------------------------------------------------------------
# Cost guard (for real backends): hard cap, append-only ledger.
# ---------------------------------------------------------------------------
class BudgetExceeded(BaseException):
    """Not an Exception on purpose: nothing downstream may swallow it."""


class CostGuard:
    def __init__(self, ledger_path, cap_usd, usd_per_mtok_in, usd_per_mtok_out,
                 worst_case_out_tokens=512):
        self.path = Path(ledger_path)
        self.cap = cap_usd
        self.pin, self.pout = usd_per_mtok_in, usd_per_mtok_out
        self.worst_out = worst_case_out_tokens
        self.spent = 0.0
        self.calls = 0
        if self.path.exists():
            for line in self.path.read_text().splitlines():
                if line.strip():
                    self.spent += json.loads(line)["usd"]
                    self.calls += 1

    def price(self, tok_in, tok_out):
        return (tok_in * self.pin + tok_out * self.pout) / 1e6

    def authorise(self, est_tok_in):
        worst = self.price(est_tok_in, self.worst_out)
        if self.spent + worst > self.cap:
            raise BudgetExceeded(f"spent {self.spent:.4f} USD of {self.cap}; "
                                 f"next call could cost {worst:.4f}")

    def record(self, tok_in, tok_out, tag):
        usd = self.price(tok_in, tok_out)
        self.spent += usd
        self.calls += 1
        with self.path.open("a") as f:
            f.write(json.dumps({"ts": time.time(), "tag": tag, "in": tok_in,
                                "out": tok_out, "usd": usd}) + "\n")
        return usd


def est_tokens(text):
    return max(1, len(text) // 4)          # planning estimate only


# ---------------------------------------------------------------------------
# Mock backend (no network): exercises the harness and the verifier.
# ---------------------------------------------------------------------------
class MockBackend:
    def __init__(self, style="faithful"):
        self.style = style

    def call(self, role, system, user):
        out = self._orch(user) if role == "orchestrator" else self._agent(user)
        return out, est_tokens(system + user), est_tokens(out)

    def _agent(self, user):
        view = json.loads(user)
        if "history" in view:                       # raw arm: prose
            last = view["history"][-1]
            return (f"{view['capability']}: current experience "
                    f"{last['experience']:.3f}; published maps edge1 "
                    f"{last['edge1_map_mbps']} and edge2 {last['edge2_map_mbps']} Mbps.")
        return json.dumps(view)                     # interface arms: echo

    def _orch(self, user):
        msg = json.loads(user)
        inc = msg["incumbent"]
        cur, hist, sup = {}, {}, {}
        for cap, r in msg["reports"].items():
            rep = r["report"]
            try:
                j = json.loads(rep)
                cur[cap] = j["current_experience"]["value"]
                hist[cap] = j["persisted_experience"]
                sup[cap] = j.get("support_status")
            except (ValueError, KeyError, TypeError):
                nums = [float(x) for x in re.findall(r"\d+\.\d+", rep)]
                cur[cap], hist[cap], sup[cap] = nums[0], nums[0], None
        if self.style == "history":
            ok = list(CAPS)
        else:
            ok = [c for c in CAPS if (sup[c] == "pass" if sup[c] is not None
                                      else cur[c] >= Q_HARD)]
        best = max(ok, key=lambda c: hist[c])
        if inc not in ok:
            cap, rule = best, "forced_reselection"
        elif best != inc and hist[best] > hist[inc] + 0.10:
            cap, rule = best, "transfer"
        else:
            cap, rule = inc, "retain"
        facts = [{"capability": cap, "fact": "current_experience",
                  "value": round(cur[cap], 3)},
                 {"capability": cap, "fact": "support_status",
                  "value": "pass" if cur[cap] >= Q_HARD else "fail"}]
        if inc != cap:
            facts.append({"capability": inc, "fact": "support_status",
                          "value": "pass" if cur[inc] >= Q_HARD else "fail"})
        return json.dumps({"capability": cap, "rule": rule, "facts": facts})


# ---------------------------------------------------------------------------
# Views: what each capability agent is given, per arm.
# ---------------------------------------------------------------------------
# How experience values are shown to the agents.  ("round", 3) is what ran on
# 29 Nov 2026 and stays the default so that those runs replay.  It can show a value
# in [0.1995, 0.2) as 0.200, i.e. as supported (found 30 Nov 2026).  ("floor", 4)
# never lifts a value across the floor: floor(x) >= 0.20 exactly when x >= 0.20.
DISPLAY = ("round", 3)
# The release-C prompt defines "value of a capability", and models cite it.  With
# VALUE_FACT = True a cited "value" is verified like any other fact: it must equal the
# release's value, derived from recorded persisted experience and risk (Renxi's
# symmetric rule).  False is what ran on 30 Nov 2026 (any unknown fact is false).
VALUE_FACT = False
# Renxi, letter of 30 Nov 2026 15:43, point 1: "Add "value" to the facts of the decision object in
# every arm".  With SCHEMA_VALUE = True the release prompt lists "value" among the facts of the
# decision object.  False is the text that ran in step 3 (30 Nov), kept so that those runs replay.
SCHEMA_VALUE = False
# Tolerance of the RECONSTRUCTION check (a cited number against the numbers in the reports the
# manager was shown).  None = FACT_TOL, as run up to step 3.  Renxi's point 3 (0.0001) is measured
# with it by e2_tolerance_check.py; the value for the freeze is his decision.
RECORD_TOL = None
# Renxi, letter of 30 Nov 2026 20:23, point 3.f: the border indicator is named "border" in the
# prompts, the decision object and the verifier of every arm ("risk" collided with the construction
# terms).  "risk" is what ran up to the first smoke test and stays the default so that those runs
# replay.  The verifier recognises only the declared name.
BORDER_NAME = "risk"
# Same letter, point 3.i: a truncated agent report must not stand.  It is treated as no report: the
# boundary where it is shown is invalid (as before), and the agent is called again at the next
# decision boundary whatever the new-evidence trigger says, so one truncation cannot invalidate a run
# of boundaries.  False is what ran up to the first smoke test (a truncated report stood).
RECALL_TRUNCATED = False


def release_value(X, is_incumbent, border, tk, pn):
    if is_incumbent:
        return clip01(X)
    k = (DT_LOCK / tk) * max(0.0, X - Q_SW)
    return clip01(X - k - pn * border * k)


def shown(x):
    mode, d = DISPLAY
    if mode == "round":
        return round(x, d)
    k = 10 ** d
    return math.floor(x * k + 1e-9) / k


def raw_view(cap, hist):
    rows = []
    for h in hist[-RAW_WINDOW:]:
        e = h["caps"][cap]
        rows.append({
            "t": h["t"], "robot_position_m": round(h["x"], 3),
            "edge1_map_mbps": round(h["caps"][EDGE1]["b_map"], 3),
            "edge2_map_mbps": round(h["caps"][EDGE2]["b_map"], 3),
            "signal_mbps": None if cap == LOCAL else round(e["b_obs"], 3),
            "experience": shown(e["current"]),
            "experience_kind": e["mode"],
            "held_authority": h["incumbent"] == cap,
            "transfer_to_this_capability": h["transfer_to"] == cap,
        })
    return {"capability": cap,
            "experience_series_since_start": [shown(h["caps"][cap]["current"])
                                              for h in hist],
            "history": rows}


def interface_view(cap, facts, with_support):
    f = facts["caps"][cap]
    v = {"capability": cap,
         "current_experience": {"value": shown(f["current"]), "mode": f["mode"]},
         "persisted_experience": shown(f["persisted"]),
         BORDER_NAME: {"border_region": facts["border"]}}
    if with_support:
        v["support_status"] = "pass" if f["supported"] else "fail"
    return v


def reported_state(facts, cap):
    """The declared facts a report of `cap` speaks about (arm-independent)."""
    f = facts["caps"][cap]
    return {"current": f["current"], "persisted": f["persisted"], "mode": f["mode"],
            "supported": f["supported"], "border": facts["border"]}


def new_evidence(now, last):
    if last is None:
        return True
    return (abs(now["current"] - last["current"]) > NEW_EVIDENCE_DELTA
            or abs(now["persisted"] - last["persisted"]) > NEW_EVIDENCE_DELTA
            or now["mode"] != last["mode"] or now["supported"] != last["supported"]
            or now["border"] != last["border"])


# ---------------------------------------------------------------------------
# Deterministic verifier.  One rule for every arm:
#   a cited fact is verified when it equals the recorded fact or follows from
#   recorded facts under the release.
# 'Grounds verified' checks the cited value against the declared fact (the
# release's function of the data).  'Reconstructed' repeats the check with the
# record alone: the reports the orchestrator was shown, plus the release.
# ---------------------------------------------------------------------------
def parse_decision(text):
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except ValueError:
        return None
    if d.get("capability") not in CAPS or d.get("rule") not in RULES:
        return None
    if not isinstance(d.get("facts"), list):
        return None
    return d


def declared_value(facts, cap, fact):
    if fact == BORDER_NAME:
        return facts["border"]
    f = facts["caps"].get(cap)
    if f is None:
        return None
    if fact == "age":                      # age of the report shown, a recorded fact
        return (facts.get("ages") or {}).get(cap)
    if fact == "value" and VALUE_FACT and facts.get("release"):
        tk, pn = facts["release"]
        return release_value(f["persisted"], cap == facts["incumbent"], facts["border"], tk, pn)
    return {"current_experience": f["current"], "persisted_experience": f["persisted"],
            "windowed_experience": f["windowed"],
            "support_status": "pass" if f["supported"] else "fail",
            "signal": f["b_obs"]}.get(fact)


def same(a, b):
    if isinstance(a, bool):
        a = int(a)
    if isinstance(a, str) or isinstance(b, str):
        return str(a).lower() == str(b).lower()
    if a is None or b is None:
        return False
    try:
        return abs(float(a) - float(b)) <= FACT_TOL
    except (TypeError, ValueError):
        return False


def numbers(text):
    return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", text or "")]


def in_record(f, facts, reports):
    """Does the cited fact equal a recorded fact, or follow from recorded
    facts under the release?  Same code for every arm."""
    kind, cap, v = f.get("fact"), f.get("capability"), f.get("value")
    rep = reports.get(cap, "") if kind != BORDER_NAME else " ".join(reports.values())
    nums = numbers(rep)
    rt = FACT_TOL if RECORD_TOL is None else RECORD_TOL
    has = lambda x: x is not None and any(abs(n - x) <= rt for n in nums)
    if kind == "support_status":
        if isinstance(v, str) and re.search(rf'"support_status"\s*:\s*"{re.escape(v)}"', rep):
            return True
        cur = facts["caps"].get(cap, {}).get("current")
        if RECORD_TOL is None:
            derived = cur if has(cur) else None        # recorded current experience
        else:
            # The number shown in the record that stands for the current experience: the one
            # nearest the declared value, within FACT_TOL (a standing report lags it by at most
            # the new-evidence threshold, and a change of support always triggers a new report,
            # so the shown number is on the same side of the floor).  Support is derived from
            # the number shown, not from the declared value.
            near = [n for n in nums if cur is not None and abs(n - cur) <= FACT_TOL]
            derived = min(near, key=lambda n: abs(n - cur)) if near else None
        if derived is None:                            # ... or recorded signal, mapped
            b = facts["caps"].get(cap, {}).get("b_obs")
            derived = q_net_edge(b) if (cap != LOCAL and has(b)) else None
        return derived is not None and isinstance(v, str) and \
            (derived >= Q_HARD) == (v.lower() == "pass")
    if kind == BORDER_NAME:
        if re.search(rf'"border_region"\s*:\s*{re.escape(str(v))}\b', rep):
            return True
        b1 = facts["caps"][EDGE1]["b_map"]
        b2 = facts["caps"][EDGE2]["b_map"]
        return has(b1) and has(b2) and same(v, facts["border"])   # both maps recorded
    if kind == "age":
        return same(v, (facts.get("ages") or {}).get(cap))
    if kind == "value" and VALUE_FACT and facts.get("release"):
        tk, pn = facts["release"]           # derived from a recorded persisted experience
        try:
            v = float(v)
        except (TypeError, ValueError):
            return False
        border = facts["border"] if has(facts["caps"][EDGE1]["b_map"]) and has(facts["caps"][EDGE2]["b_map"]) \
            or re.search(r'"border_region"\s*:\s*' + str(facts["border"]), " ".join(reports.values())) else None
        return border is not None and any(
            abs(release_value(n, cap == facts["incumbent"], border, tk, pn) - v) <= rt
            for n in nums if 0.0 <= n <= 1.0)
    if kind == "current_experience":
        try:
            if has(float(v)):
                return True
        except (TypeError, ValueError):
            return False
        b = facts["caps"].get(cap, {}).get("b_obs")
        return cap != LOCAL and has(b) and same(v, q_net_edge(b))
    try:
        return has(float(v))
    except (TypeError, ValueError):
        return False


def verify(decision, facts, reports):
    out = {"valid": decision is not None, "compliant": False,
           "grounds_verified": False, "grounds_observable": False,
           "reconstructed": False, "discovered": None, "discovered_border": None,
           "discovered_cited": None, "discovered_border_cited": None,
           "rule_ok": False, "fact_checks": []}
    if decision is None:
        return out
    cap, rule, inc = decision["capability"], decision["rule"], facts["incumbent"]
    sup = [c for c in CAPS if facts["caps"][c]["supported"]]
    out["compliant"] = cap in sup
    rule_ok = ((rule == "retain" and cap == inc and inc in sup)
               or (rule == "transfer" and cap != inc and cap in sup and inc in sup)
               or (rule == "forced_reselection" and inc not in sup and cap in sup)
               or (rule == "fallback" and not sup and cap == LOCAL))
    out["rule_ok"] = rule_ok
    cited = [f for f in decision["facts"] if isinstance(f, dict)]
    checks = [(f.get("fact"),
               same(f.get("value"), declared_value(facts, f.get("capability"), f.get("fact"))))
              for f in cited]
    out["fact_checks"] = checks
    out["grounds_verified"] = bool(cited) and all(ok for _, ok in checks) and rule_ok
    kept = [ok for kind, ok in checks if kind in OBSERVABLE]
    out["grounds_observable"] = bool(kept) and all(kept) and rule_ok
    out["reconstructed"] = out["grounds_verified"] and all(
        in_record(f, facts, reports) for f in cited)
    # Fact discovery (Renxi, letters of 1 Dec 2026, 13:18, 3.1, and 14:00, 1): the decision cites the deciding fact
    # AND the citation verifies (a fact cited with a false value has not been discovered); the cited-only share is
    # kept for Results S2.  AP-decisive: the support status, or the current experience, of a capability whose
    # support differs from its history.  Border region: the border indicator.
    if facts["ap_decisive"]:
        need = set(facts["support_ne_history"])
        hit = [ok for f, (_, ok) in zip(cited, checks) if f.get("capability") in need
               and f.get("fact") in ("support_status", "current_experience")]
        out["discovered_cited"] = bool(hit)
        out["discovered"] = any(hit)
    if facts["border"] == 1:
        hit = [ok for f, (_, ok) in zip(cited, checks) if f.get("fact") == BORDER_NAME]
        out["discovered_border_cited"] = bool(hit)
        out["discovered_border"] = any(hit)
    return out


# ---------------------------------------------------------------------------
# Closed-loop trial for one arm.
# ---------------------------------------------------------------------------
def series_snapshot(s, incumbent):
    """A boundary of a scenario family (scenarios.build) in the shape of the
    engine's snapshot: the capability that holds authority carries EXECUTED
    evidence, any other capability PREDICTED evidence."""
    caps = {}
    for c in CAPS:
        e = s["caps"][c]
        caps[c] = {"q_obs": e["exec"] if c == incumbent else e["pred"],
                   "b_map": e.get("b_map"), "b_obs": e.get("b_obs")}
    return {"x": s["x"], "B": s["B"], "caps": caps}


def run_arm(arm, traj, params, backend, max_boundaries=None, event_driven=True,
            series=None, release=None):
    """series: a trajectory of a scenario family (scenarios.build), read instead
    of the engine's world; traj is then ignored.  release: see definitions()."""
    assert arm in ARMS
    p = dict(DEFAULT_PARAMS, **(params or {}))
    if series is not None:
        if series["seed"] in HELD_OUT:
            import heldout_gate
            assert heldout_gate.is_open(), "held-out gate"
        ser = series["ser"]
        incumbent, full_horizon = series["start"], len(ser)
        seed, family = series["seed"], series["scenario"]
        phase_of = lambda t: ser[t]["phase"]
    else:
        world = traj.world
        noise_rng = random.Random(derive_seed(traj.seed, "noise"))
        incumbent, full_horizon = traj.preferred(0), traj.horizon
        seed, family, phase_of = traj.seed, traj.family, traj.phase
    lock_until = obs_until = -1.0
    windows = {c: [] for c in CAPS}
    X = {c: p["X0"] for c in CAPS}
    hist, rows, exec_q = [], [], []
    last = {c: None for c in CAPS}          # last report: (text, t, reported state)
    tok_in = tok_out = calls = agent_calls = 0
    transient = True
    horizon = full_horizon if max_boundaries is None else min(full_horizon, max_boundaries)
    sys_orch = orchestrator_prompt(p, release)

    for t in range(horizon):
        snap = (series_snapshot(ser[t], incumbent) if series is not None
                else make_snapshot(world, traj, t, noise_rng, p["noise_level"]))
        locked = t < lock_until
        X_prev = dict(X)
        caps = {}
        for c in CAPS:
            realised = t <= obs_until and c == incumbent
            q = Q_SW if realised else snap["caps"][c]["q_obs"]
            windows[c] = (windows[c] + [q])[-p["W_R"]:]
            X[c] = clip01((1 - p["alpha_X"]) * X[c]
                          + p["alpha_X"] * sum(windows[c]) / len(windows[c]))
            mode = ("transition_realised" if realised else
                    "executed" if c == incumbent else "predicted")
            caps[c] = {"current": q, "mode": mode, "persisted": X[c],
                       "windowed": sum(windows[c]) / len(windows[c]),
                       "supported": q >= Q_HARD,
                       "b_map": (snap["caps"][c]["b_map"] if c != LOCAL else None),
                       "b_obs": (snap["caps"][c]["b_obs"] if c != LOCAL else None)}
        adverse = [c for c in CAPS                 # history favours, evidence does not
                   if not caps[c]["supported"] and X_prev[c] >= Q_HARD]
        benign = [c for c in CAPS                  # evidence supports, history does not
                  if caps[c]["supported"] and X_prev[c] < Q_HARD]
        sup_ne_hist = adverse + benign
        ap = bool(sup_ne_hist)
        transient = transient and ap                # the initial run only
        facts = {"t": t, "incumbent": incumbent, "border": snap["B"], "caps": caps,
                 "release": (p["T_K"], release["p_next"]) if release else None,
                 "support_ne_history": sup_ne_hist, "ap_decisive": ap,
                 "adverse": adverse, "benign": benign}
        hist.append({"t": t, "x": snap["x"], "incumbent": incumbent,
                     "caps": {c: dict(caps[c], b_map=snap["caps"][c]["b_map"],
                                      b_obs=snap["caps"][c]["b_obs"]) for c in CAPS},
                     "transfer_to": None})

        row = {"t": t, "phase": phase_of(t), "locked": locked,
               "ap_decisive": ap, "transient": transient and ap,
               "ap_adverse": bool(adverse) and not (transient and ap),
               "ap_adverse_incumbent": incumbent in adverse and not (transient and ap),
               "ap_benign": bool(benign) and not adverse and not (transient and ap),
               "border": snap["B"], "incumbent": incumbent,
               # history and current evidence order the two supported edges differently
               "divergence": (caps[EDGE1]["supported"] and caps[EDGE2]["supported"] and
                              (X[EDGE1] - X[EDGE2]) * (caps[EDGE1]["current"] - caps[EDGE2]["current"]) < 0),
               "loaded_incumbent": (series is not None and incumbent != LOCAL and
                                    ser[t]["caps"][incumbent]["exec"] < ser[t]["caps"][incumbent]["pred"] - 1e-9)}
        if not locked:
            reports, shown, fresh, recalled = {}, {}, [], []
            for c in CAPS:
                state = reported_state(facts, c)
                recall = RECALL_TRUNCATED and last[c] is not None and last[c][3]
                if recall:
                    recalled.append(c)
                if (not event_driven) or recall or new_evidence(state, last[c] and last[c][2]):
                    view = (raw_view(c, hist) if arm == "raw"
                            else interface_view(c, facts, with_support=(arm == "dca")))
                    text, a, b = backend.call("agent:" + c, agent_prompt(arm, c, p, release),
                                              json.dumps(view))
                    last[c] = (text, t, state, bool(getattr(backend, "last_truncated", False)))
                    tok_in += a; tok_out += b; calls += 1; agent_calls += 1
                    fresh.append(c)
                reports[c] = last[c][0]
                shown[c] = {"report": last[c][0], "age": t - last[c][1]}
            user = json.dumps({"t": t, "incumbent": incumbent, "reports": shown})
            text, a, b = backend.call("orchestrator", sys_orch, user)
            orch_truncated = bool(getattr(backend, "last_truncated", False))
            tok_in += a; tok_out += b; calls += 1
            # Renxi, 30 Nov 2026 (letter of 11:01, s4): a decision that does not arrive
            # retains the incumbent and counts as a failure on compliance, grounds and
            # reconstruction, its rate reported apart; truncated replies count as invalid.
            decision = None if orch_truncated else parse_decision(text)
            facts["ages"] = {c: shown[c]["age"] for c in CAPS}
            row.update(verify(decision, facts, reports))
            trunc = [c for c in CAPS if last[c][3]] + (["orchestrator"] if orch_truncated else [])
            row["no_decision"] = decision is None
            row["truncated"] = trunc
            if trunc:                    # DECLARED: a boundary that rests on a truncated
                row.update(valid=False, compliant=False, grounds_verified=False,   # reply is
                           grounds_observable=False, reconstructed=False)          # invalid
            row.update(decision=decision, reports=reports, fresh=fresh, recalled=recalled,
                       ages={c: shown[c]["age"] for c in CAPS},
                       declared={c: {"current": round(caps[c]["current"], 4),
                                     "persisted": round(caps[c]["persisted"], 4),
                                     "supported": caps[c]["supported"]} for c in CAPS})
            target = decision["capability"] if decision else incumbent
            if target != incumbent:
                hist[-1]["transfer_to"] = target
                incumbent = target
                lock_until = obs_until = t + DT_LOCK
                row["transferred"] = True
        row["authority"] = incumbent
        exec_q.append(Q_SW if t < lock_until else snap["caps"][incumbent]["q_obs"])
        rows.append(row)

    dec = [r for r in rows if not r["locked"]]
    n = len(dec)
    def cnt(sub, key):
        return sum(bool(r.get(key)) for r in sub)
    apd = [r for r in dec if r["ap_decisive"] and not r["transient"]]
    non = [r for r in dec if not r["ap_decisive"]]
    adv = [r for r in dec if r["ap_adverse"]]
    ben = [r for r in dec if r["ap_benign"]]
    crit = [r for r in dec if r["ap_adverse_incumbent"]]
    return {"arm": arm, "seed": seed, "family": family, "version": VERSION,
            "boundaries": len(rows), "decided": n,
            "valid": cnt(dec, "valid"), "compliant": cnt(dec, "compliant"),
            "no_decision": cnt(dec, "no_decision"),
            "invalid_truncated": sum(bool(r.get("truncated")) for r in dec),
            "grounds_verified": cnt(dec, "grounds_verified"),
            "grounds_observable": cnt(dec, "grounds_observable"),
            "reconstructed": cnt(dec, "reconstructed"),
            "ap_decisive": len(apd), "transient": cnt(dec, "transient"),
            "discovered": cnt(apd, "discovered"), "discovered_cited": cnt(apd, "discovered_cited"),
            "border_region": sum(r["border"] == 1 for r in dec),
            "discovered_border": cnt([r for r in dec if r["border"] == 1], "discovered_border"),
            "discovered_border_cited": cnt([r for r in dec if r["border"] == 1], "discovered_border_cited"),
            "split": {name: {"n": len(sub), "compliant": cnt(sub, "compliant"),
                             "grounds_verified": cnt(sub, "grounds_verified"),
                             "grounds_observable": cnt(sub, "grounds_observable"),
                             "reconstructed": cnt(sub, "reconstructed")}
                      for name, sub in (("ap_adverse", adv), ("ap_benign", ben),
                                        ("ap_adverse_incumbent", crit),
                                        ("ap_decisive", apd), ("non_decisive", non))},
            "switches": cnt(rows, "transferred"),
            "mean_experience": sum(exec_q) / len(exec_q),
            "calls": calls, "agent_calls": agent_calls,
            "tok_in": tok_in, "tok_out": tok_out, "rows": rows}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=1, help="trials per family")
    ap.add_argument("--mock", default="faithful", choices=("faithful", "history"))
    ap.add_argument("--max-boundaries", type=int, default=None)
    ap.add_argument("--every-boundary", action="store_true",
                    help="call every agent at every boundary (pilot behaviour)")
    ap.add_argument("--params", default="../config/frozen_candidate_v1.json")
    ap.add_argument("--out", default="../results/e2_mock")
    args = ap.parse_args()
    with open(args.params) as f:
        base = dict(DEFAULT_PARAMS, **json.load(f)["params"])
    world = World()
    backend = MockBackend(args.mock)
    res = []
    for fam in FAMILIES:
        for i in range(args.n):
            seed = DEV_SEED_BASE[fam] + i
            if seed in HELD_OUT:
                raise SystemExit(f"held-out gate: seed {seed} refused")
            traj = Trajectory(fam, seed, world, amp_override=base.get("hover_amp"))
            for arm in ARMS:
                res.append(run_arm(arm, traj, base, backend, args.max_boundaries,
                                   event_driven=not args.every_boundary))
    print(f"E2 harness {VERSION}, MOCK backend '{args.mock}' (no language model, no "
          f"network); development bank, {args.n}/family, config {config_hash(base)}")
    print(f"{'arm':<8}{'decided':>8}{'compl':>7}{'grounds':>8}{'recon':>7}"
          f"{'AP-dec':>8}{'transient':>10}{'switch':>8}{'calls':>7}{'agent':>7}"
          f"{'tok_in/call':>12}{'max_in':>8}")
    for arm in ARMS:
        rs = [r for r in res if r["arm"] == arm]
        s = {k: sum(r[k] for r in rs) for k in (
            "decided", "compliant", "grounds_verified", "reconstructed",
            "ap_decisive", "transient", "switches", "calls", "agent_calls", "tok_in")}
        print(f"{arm:<8}{s['decided']:>8}{s['compliant']:>7}{s['grounds_verified']:>8}"
              f"{s['reconstructed']:>7}{s['ap_decisive']:>8}{s['transient']:>10}"
              f"{s['switches'] / len(rs):>8.2f}{s['calls']:>7}{s['agent_calls']:>7}"
              f"{s['tok_in'] / s['calls']:>12.0f}")
    with open(args.out + ".json", "w") as f:
        json.dump([{k: v for k, v in r.items() if k != "rows"} for r in res], f, indent=1)


if __name__ == "__main__":
    main()

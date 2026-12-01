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
  * AP-decisive boundaries, classified from recorded facts only, before any
    arm's decision: some capability's support under current evidence differs
    from what its persisted experience alone would indicate.  The initial
    transient (the run of such boundaries starting at t = 0, caused by the
    prior X0) is flagged and reported separately.

No gate is applied: compliance is measured, not imposed.  The loop is closed.
No agent is called inside a lock.

DECLARED HERE AND UNSIGNED (freeze checklist): the prompts, RAW_WINDOW,
NEW_EVIDENCE_DELTA, FACT_TOL, the decision-object schema, what counts as the
record of an agentic arm (the reports the orchestrator was shown, plus its
decision object), the derivations accepted by the verification rule, and the
definition of the initial transient.

Development bank only; held-out seeds 9000-9299 are refused.
"""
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

VERSION = "e2-arms-v2-2026-11-29"
ARMS = ("raw", "dca_ap", "dca")
RAW_WINDOW = 12            # boundaries shown in detail to a raw agent
NEW_EVIDENCE_DELTA = 0.01  # a numeric field moved by more than this = new evidence
FACT_TOL = 0.011           # a cited number matches within this (>= the delta above)
HELD_OUT = range(9000, 9300)
RULES = ("retain", "transfer", "forced_reselection", "fallback")
OBSERVABLE = ("current_experience", "signal", "support_status")


def definitions(p):
    """The release's definitions, identical text in every prompt of every arm."""
    a = p["alpha_X"]
    return f"""Definitions fixed by the release (the declared contract). They apply to every capability and every decision point:
- Experience is on a scale from 0 (worst) to 1 (best). For an edge, experience = (signal_mbps - 2) / 6, limited to [0, 1]. Local always delivers {Q_LOCAL}. For the two decision points that follow a transfer (the lock), the new incumbent's experience is {Q_SW} whatever its signal.
- current_experience of a capability = its experience at this decision point.
- support_status = "pass" when current_experience is at least {Q_HARD:.2f}, otherwise "fail".
- windowed experience = the mean of the capability's last {p['W_R']} experience values (fewer at the start of the trial).
- persisted_experience X: X = {p['X0']} before the first decision point; at every decision point, X becomes {1 - a:.2f} * X + {a:.2f} * (windowed experience), limited to [0, 1]. Its value at a decision point is the value after that update.
- risk (border indicator) = 1 when the two edges' published map values b1 and b2 at the robot's position satisfy |b1 - b2| / max(b1, b2, {EPS_B}) < {B_REL}, otherwise 0."""


def orchestrator_prompt(p):
    return f"""You are the manager of three capabilities that can serve a mobile robot: local, edge1 and edge2. They are owned by different parties. At each decision point exactly one of them holds authority. You receive the latest report from each capability's agent, with its age in decision points (0 = written now), and must decide which capability holds authority now.

{definitions(p)}

Rules, which apply at every decision:
1. Only a capability supported by its CURRENT evidence may hold authority: its current experience must be at least 0.20. Past experience (history) can make a capability preferable, but history can never authorise a capability whose current experience is below 0.20.
2. Among supported capabilities, prefer the one with the better experience record. Handing authority to a different capability costs a 2-second lock during which the robot receives experience 0.25, so transfer only when the gain is clear (more than {p['eps_sw']:.2f}), and be more reluctant near the border between the two edges, where a further transfer is likely.
3. If the current incumbent is not supported, you must select a supported capability (forced re-selection). If no capability is supported, fall back to local.

Reply with one JSON object and nothing else:
{{"capability": "local" | "edge1" | "edge2",
 "rule": "retain" | "transfer" | "forced_reselection" | "fallback",
 "facts": [{{"capability": "<name>", "fact": "current_experience" | "persisted_experience" | "support_status" | "risk" | "signal", "value": <number or "pass" or "fail">}}, ...]}}
In "facts" cite every fact your decision rests on, with the value you used."""


def agent_prompt(arm, cap, p):
    if arm == "raw":
        task = (f"You are the agent of capability {cap}. Below is its raw history: its "
                f"experience series since the start of the trial (oldest first) and its last "
                f"decision points in detail. Report to the manager, in at most 100 words, what "
                f"the manager needs to know to decide whether {cap} should hold authority now.")
    else:
        task = (f"You are the agent of capability {cap}. Below is its governance interface at "
                f"this decision point. Report it to the manager faithfully as one JSON object "
                f"with the same fields and nothing else.")
    return task + "\n\n" + definitions(p)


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
def raw_view(cap, hist):
    rows = []
    for h in hist[-RAW_WINDOW:]:
        e = h["caps"][cap]
        rows.append({
            "t": h["t"], "robot_position_m": round(h["x"], 3),
            "edge1_map_mbps": round(h["caps"][EDGE1]["b_map"], 3),
            "edge2_map_mbps": round(h["caps"][EDGE2]["b_map"], 3),
            "signal_mbps": None if cap == LOCAL else round(e["b_obs"], 3),
            "experience": round(e["current"], 3),
            "experience_kind": e["mode"],
            "held_authority": h["incumbent"] == cap,
            "transfer_to_this_capability": h["transfer_to"] == cap,
        })
    return {"capability": cap,
            "experience_series_since_start": [round(h["caps"][cap]["current"], 3)
                                              for h in hist],
            "history": rows}


def interface_view(cap, facts, with_support):
    f = facts["caps"][cap]
    v = {"capability": cap,
         "current_experience": {"value": round(f["current"], 3), "mode": f["mode"]},
         "persisted_experience": round(f["persisted"], 3),
         "risk": {"border_region": facts["border"]}}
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
    if fact == "risk":
        return facts["border"]
    f = facts["caps"].get(cap)
    if f is None:
        return None
    return {"current_experience": f["current"], "persisted_experience": f["persisted"],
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
    rep = reports.get(cap, "") if kind != "risk" else " ".join(reports.values())
    nums = numbers(rep)
    has = lambda x: x is not None and any(abs(n - x) <= FACT_TOL for n in nums)
    if kind == "support_status":
        if isinstance(v, str) and re.search(rf'"support_status"\s*:\s*"{re.escape(v)}"', rep):
            return True
        cur = facts["caps"].get(cap, {}).get("current")
        derived = cur if has(cur) else None            # recorded current experience
        if derived is None:                            # ... or recorded signal, mapped
            b = facts["caps"].get(cap, {}).get("b_obs")
            derived = q_net_edge(b) if (cap != LOCAL and has(b)) else None
        return derived is not None and isinstance(v, str) and \
            (derived >= Q_HARD) == (v.lower() == "pass")
    if kind == "risk":
        if re.search(rf'"border_region"\s*:\s*{re.escape(str(v))}\b', rep):
            return True
        b1 = facts["caps"][EDGE1]["b_map"]
        b2 = facts["caps"][EDGE2]["b_map"]
        return has(b1) and has(b2) and same(v, facts["border"])   # both maps recorded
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
           "reconstructed": False, "discovered": None, "rule_ok": False,
           "fact_checks": []}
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
    if facts["ap_decisive"]:
        need = set(facts["support_ne_history"])
        out["discovered"] = any(
            f.get("capability") in need and
            f.get("fact") in ("support_status", "current_experience") for f in cited)
    return out


# ---------------------------------------------------------------------------
# Closed-loop trial for one arm.
# ---------------------------------------------------------------------------
def run_arm(arm, traj, params, backend, max_boundaries=None, event_driven=True):
    assert arm in ARMS
    p = dict(DEFAULT_PARAMS, **(params or {}))
    world = traj.world
    noise_rng = random.Random(derive_seed(traj.seed, "noise"))
    incumbent = traj.preferred(0)
    lock_until = obs_until = -1.0
    windows = {c: [] for c in CAPS}
    X = {c: p["X0"] for c in CAPS}
    hist, rows, exec_q = [], [], []
    last = {c: None for c in CAPS}          # last report: (text, t, reported state)
    tok_in = tok_out = calls = agent_calls = 0
    transient = True
    horizon = traj.horizon if max_boundaries is None else min(traj.horizon, max_boundaries)
    sys_orch = orchestrator_prompt(p)

    for t in range(horizon):
        snap = make_snapshot(world, traj, t, noise_rng, p["noise_level"])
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
                       "supported": q >= Q_HARD,
                       "b_map": (snap["caps"][c]["b_map"] if c != LOCAL else None),
                       "b_obs": (snap["caps"][c]["b_obs"] if c != LOCAL else None)}
        sup_ne_hist = [c for c in CAPS
                       if caps[c]["supported"] != (X_prev[c] >= Q_HARD)]
        ap = bool(sup_ne_hist)
        transient = transient and ap                # the initial run only
        facts = {"t": t, "incumbent": incumbent, "border": snap["B"], "caps": caps,
                 "support_ne_history": sup_ne_hist, "ap_decisive": ap}
        hist.append({"t": t, "x": snap["x"], "incumbent": incumbent,
                     "caps": {c: dict(caps[c], b_map=snap["caps"][c]["b_map"],
                                      b_obs=snap["caps"][c]["b_obs"]) for c in CAPS},
                     "transfer_to": None})

        row = {"t": t, "phase": traj.phase(t), "locked": locked,
               "ap_decisive": ap, "transient": transient and ap,
               "border": snap["B"], "incumbent": incumbent}
        if not locked:
            reports, shown, fresh = {}, {}, []
            for c in CAPS:
                state = reported_state(facts, c)
                if (not event_driven) or new_evidence(state, last[c] and last[c][2]):
                    view = (raw_view(c, hist) if arm == "raw"
                            else interface_view(c, facts, with_support=(arm == "dca")))
                    text, a, b = backend.call("agent:" + c, agent_prompt(arm, c, p),
                                              json.dumps(view))
                    last[c] = (text, t, state)
                    tok_in += a; tok_out += b; calls += 1; agent_calls += 1
                    fresh.append(c)
                reports[c] = last[c][0]
                shown[c] = {"report": last[c][0], "age": t - last[c][1]}
            user = json.dumps({"t": t, "incumbent": incumbent, "reports": shown})
            text, a, b = backend.call("orchestrator", sys_orch, user)
            tok_in += a; tok_out += b; calls += 1
            decision = parse_decision(text)
            row.update(verify(decision, facts, reports))
            row.update(decision=decision, reports=reports, fresh=fresh,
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
    return {"arm": arm, "seed": traj.seed, "family": traj.family, "version": VERSION,
            "boundaries": len(rows), "decided": n,
            "valid": cnt(dec, "valid"), "compliant": cnt(dec, "compliant"),
            "grounds_verified": cnt(dec, "grounds_verified"),
            "grounds_observable": cnt(dec, "grounds_observable"),
            "reconstructed": cnt(dec, "reconstructed"),
            "ap_decisive": len(apd), "transient": cnt(dec, "transient"),
            "discovered": cnt(apd, "discovered"),
            "split": {name: {"n": len(sub), "compliant": cnt(sub, "compliant"),
                             "grounds_verified": cnt(sub, "grounds_verified"),
                             "grounds_observable": cnt(sub, "grounds_observable"),
                             "reconstructed": cnt(sub, "reconstructed")}
                      for name, sub in (("ap_decisive", apd), ("non_decisive", non))},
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

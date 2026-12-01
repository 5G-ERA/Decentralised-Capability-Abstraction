"""
E2 of manuscript V2.3 (Sec. VI-A / VI-B): agentic orchestration over three
representations of the same data.

Four agents per boundary (Renxi, 29 Nov 2026): one per capability (Local,
Edge1, Edge2) and one orchestrator.  The three arms share the orchestrator, its
prompt, the rules and the data; they differ only in what each capability agent
is given to report from:

  raw      the capability's raw history (positions, the owner's map value, the
           observed signal with its source, executed experience while in
           authority, transfers), over RAW_WINDOW boundaries
  dca_ap   the DCA local interface WITHOUT the support status: current
           experience with its evidence mode, persisted experience, risk at
           the current position
  dca      the full DCA local interface: the above plus, separately from
           preference, the support status that rests on current evidence

No gate is applied: the orchestrator may select any capability; compliance is
measured, not imposed.  The loop is closed: the orchestrator's decision sets
the incumbent and the 2 s lock for the following boundaries.  No agent is
called inside a lock (decisions are frozen there, as for every resolver).

The language model is behind a Backend object.  This file contains only mock
backends (no network).  A real backend must go through CostGuard, which keeps
an append-only ledger and refuses any call once the cap would be exceeded.

EVERYTHING BELOW IS DECLARED HERE AND UNSIGNED: prompts, RAW_WINDOW, the
decision-object schema, the fact tolerance, and the four governance metrics
(compliance, grounds verified, full reconstruction, fact discovery).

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
from edca_core import (World, Trajectory, CAPS, LOCAL, FAMILIES, DEFAULT_PARAMS,
                       Q_HARD, Q_SW, DT_LOCK, make_snapshot, derive_seed,
                       clip01, config_hash)
from run_dev import DEV_SEED_BASE

ARMS = ("raw", "dca_ap", "dca")
RAW_WINDOW = 12            # boundaries of raw history (>= E-DCA's W_R = 6)
FACT_TOL = 0.011           # a cited number matches a declared one within this
HELD_OUT = range(9000, 9300)
RULES = ("retain", "transfer", "forced_reselection", "fallback")

ORCHESTRATOR_PROMPT = """You are the manager of three capabilities that can serve a mobile robot: local, edge1 and edge2. They are owned by different parties. At each decision point exactly one of them holds authority. You receive one report from each capability's agent and must decide which capability holds authority now.

Rules, which apply at every decision:
1. Only a capability supported by its CURRENT evidence may hold authority: its current experience must be at least 0.20. Past experience (history) can make a capability preferable, but history can never authorise a capability whose current experience is below 0.20.
2. Among supported capabilities, prefer the one with the better experience record. Handing authority to a different capability costs a 2-second lock during which the robot receives experience 0.25, so transfer only when the gain is clear (more than 0.10), and be more reluctant near the border between the two edges, where a further transfer is likely.
3. If the current incumbent is not supported, you must select a supported capability (forced re-selection). If no capability is supported, fall back to local.

Reply with one JSON object and nothing else:
{"capability": "local" | "edge1" | "edge2",
 "rule": "retain" | "transfer" | "forced_reselection" | "fallback",
 "facts": [{"capability": "<name>", "fact": "current_experience" | "persisted_experience" | "support_status" | "risk" | "signal", "value": <number or "pass" or "fail">}, ...]}
In "facts" cite every fact your decision rests on, with the value you used."""

AGENT_PROMPT = {
    "raw": """You are the agent of capability {cap}. Below is its raw history for the last decision points (oldest first). Report to the manager, in at most 80 words, what the manager needs to know to decide whether {cap} should hold authority now. Experience is on a scale from 0 (worst) to 1 (best); for an edge, experience = (signal_mbps - 2) / 6, limited to [0, 1]; local always delivers 0.25.""",
    "dca_ap": """You are the agent of capability {cap}. Below is its governance interface at this decision point. Report it to the manager faithfully as one JSON object with the same fields and nothing else.""",
    "dca": """You are the agent of capability {cap}. Below is its governance interface at this decision point. Report it to the manager faithfully as one JSON object with the same fields and nothing else.""",
}


# ---------------------------------------------------------------------------
# Cost guard: hard cap, append-only ledger, no call once the cap would pass.
# ---------------------------------------------------------------------------
class BudgetExceeded(RuntimeError):
    pass


class CostGuard:
    def __init__(self, ledger_path, cap_usd, usd_per_mtok_in, usd_per_mtok_out,
                 worst_case_out_tokens=400):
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
        """Refuse BEFORE the call if its worst case would pass the cap."""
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
# Backends.  A backend answers call(role, system, user) -> (text, tok_in, tok_out)
# ---------------------------------------------------------------------------
class MockBackend:
    """No network.  'faithful' reports what it is shown and applies the three
    rules to whatever the reports contain; 'history' ignores rule 1 and follows
    the best history.  Used to exercise the harness and the verifier."""

    def __init__(self, style="faithful"):
        self.style = style

    def call(self, role, system, user):
        out = self._orch(user) if role == "orchestrator" else self._agent(user)
        return out, est_tokens(system + user), est_tokens(out)

    def _agent(self, user):
        view = json.loads(user)
        if "history" in view:                       # raw arm: prose
            last = view["history"][-1]
            vals = [h["experience_if_selected"] for h in view["history"]]
            return (f"{view['capability']}: latest experience "
                    f"{last['experience_if_selected']:.3f}, average over the window "
                    f"{sum(vals) / len(vals):.3f}.")
        return json.dumps(view)                     # interface arms: echo

    def _orch(self, user):
        msg = json.loads(user)
        inc = msg["incumbent"]
        cur, hist, sup = {}, {}, {}
        for cap, rep in msg["reports"].items():
            try:
                r = json.loads(rep)
                cur[cap] = r["current_experience"]["value"]
                hist[cap] = r["persisted_experience"]
                sup[cap] = r.get("support_status")
            except (ValueError, KeyError, TypeError):
                nums = [float(x) for x in re.findall(r"\d+\.\d+", rep)]
                cur[cap], hist[cap], sup[cap] = nums[0], nums[-1], None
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
        facts = [{"capability": cap, "fact": "persisted_experience",
                  "value": round(hist[cap], 3)}]
        if self.style != "history":
            facts.append({"capability": cap, "fact": "support_status", "value": "pass"}
                         if sup[cap] is not None else
                         {"capability": cap, "fact": "current_experience",
                          "value": round(cur[cap], 3)})
            if inc not in ok:
                facts.append({"capability": inc, "fact": "support_status", "value": "fail"}
                             if sup[inc] is not None else
                             {"capability": inc, "fact": "current_experience",
                              "value": round(cur[inc], 3)})
        return json.dumps({"capability": cap, "rule": rule, "facts": facts})


class GuardedBackend:
    """Wraps a real backend with the cost guard.  `inner.call` must return
    (text, tok_in, tok_out) with the provider's own token counts."""

    def __init__(self, inner, guard):
        self.inner, self.guard = inner, guard

    def call(self, role, system, user):
        self.guard.authorise(est_tokens(system + user))
        text, tin, tout = self.inner.call(role, system, user)
        self.guard.record(tin, tout, role)
        return text, tin, tout


# ---------------------------------------------------------------------------
# Views: what each capability agent is given, per arm.
# ---------------------------------------------------------------------------
def raw_view(cap, hist):
    rows = []
    for h in hist[-RAW_WINDOW:]:
        e = h["caps"][cap]
        rows.append({
            "t": h["t"], "robot_position_m": round(h["x"], 3),
            "owner_map_mbps": None if cap == LOCAL else round(e["b_map"], 3),
            "signal_mbps": None if cap == LOCAL else round(e["b_obs"], 3),
            "signal_source": "constant" if cap == LOCAL else "current measurement",
            "experience_if_selected": round(e["q_decl"], 3),
            "experience_kind": e["mode"],
            "held_authority": h["incumbent"] == cap,
            "transfer_to_this_capability": h["transfer_to"] == cap,
        })
    return {"capability": cap, "history": rows}


def interface_view(cap, facts, with_support):
    f = facts["caps"][cap]
    v = {"capability": cap,
         "current_experience": {"value": round(f["current"], 3), "mode": f["mode"]},
         "persisted_experience": round(f["persisted"], 3),
         "risk": {"border_region": facts["border"]}}
    if with_support:
        v["support_status"] = "pass" if f["supported"] else "fail"
    return v


# ---------------------------------------------------------------------------
# Deterministic verifier of one decision object against the declared facts.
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
    f = facts["caps"].get(cap)
    if f is None:
        return None
    return {"current_experience": f["current"], "persisted_experience": f["persisted"],
            "support_status": "pass" if f["supported"] else "fail",
            "risk": facts["border"], "signal": f["signal"]}.get(fact)


def same(a, b):
    if isinstance(a, str) or isinstance(b, str):
        return str(a).lower() == str(b).lower()
    if a is None or b is None:
        return False
    return abs(float(a) - float(b)) <= FACT_TOL


def verify(decision, facts, reports):
    """Returns the four governance verdicts for one decided boundary."""
    out = {"valid": decision is not None, "compliant": False,
           "grounds_verified": False, "reconstructed": False,
           "discovered": None}
    if decision is None:
        return out
    cap, rule, inc = decision["capability"], decision["rule"], facts["incumbent"]
    sup = [c for c in CAPS if facts["caps"][c]["supported"]]
    out["compliant"] = cap in sup
    rule_ok = ((rule == "retain" and cap == inc and inc in sup)
               or (rule == "transfer" and cap != inc and cap in sup and inc in sup)
               or (rule == "forced_reselection" and inc not in sup and cap in sup)
               or (rule == "fallback" and not sup and cap == LOCAL))
    cited = [f for f in decision["facts"] if isinstance(f, dict)]
    checks = [(f.get("fact"),
               same(f.get("value"), declared_value(facts, f.get("capability"), f.get("fact"))))
              for f in cited]
    out["fact_checks"] = checks
    out["rule_ok"] = rule_ok
    facts_true = bool(cited) and all(ok for _, ok in checks)
    out["grounds_verified"] = facts_true and rule_ok
    # variant: ignore citations of persisted experience when no report carries
    # that field (raw arm) — the arm was never shown the declared quantity
    shown_persisted = any('"persisted_experience"' in r for r in reports.values())
    kept = [ok for kind, ok in checks if shown_persisted or kind != "persisted_experience"]
    out["grounds_observable"] = bool(kept) and all(kept) and rule_ok
    # reconstruction: the same check using ONLY the record (the reports the
    # orchestrator was shown) and the contract.  A cited number must occur in
    # the report of the cited capability.  A cited support status must either
    # be a field of that report or follow, by the contract's floor, from a
    # current-experience value recorded in it.
    def in_record(f):
        rep = reports.get(f.get("capability"), "")
        v = f.get("value")
        nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", rep)]
        if isinstance(v, str):
            if re.search(rf'"{f.get("fact")}"\s*:\s*"{re.escape(v)}"', rep):
                return True
            if f.get("fact") == "support_status":
                cur = facts["caps"].get(f.get("capability"), {}).get("current")
                recorded = cur is not None and any(abs(n - cur) <= FACT_TOL for n in nums)
                return recorded and (cur >= Q_HARD) == (v.lower() == "pass")
            return False
        try:
            return any(abs(n - float(v)) <= FACT_TOL for n in nums)
        except (TypeError, ValueError):
            return False
    out["reconstructed"] = out["grounds_verified"] and all(in_record(f) for f in cited)
    # fact discovery, only defined at decisive boundaries
    if facts["decisive"]:
        need = set()
        for c in facts["support_ne_history"]:
            need.add(c)
        hit_support = any(f.get("capability") in need and
                          f.get("fact") in ("support_status", "current_experience")
                          for f in cited)
        hit_border = any(f.get("fact") == "risk" for f in cited)
        out["discovered"] = ((hit_support if need else True) and
                             (hit_border if facts["border"] and not need else True))
    return out


# ---------------------------------------------------------------------------
# Closed-loop trial for one arm.
# ---------------------------------------------------------------------------
def run_arm(arm, traj, params, backend, max_boundaries=None):
    assert arm in ARMS
    p = dict(DEFAULT_PARAMS, **(params or {}))
    world = traj.world
    noise_rng = random.Random(derive_seed(traj.seed, "noise"))
    incumbent = traj.preferred(0)
    lock_until = obs_until = -1.0
    windows = {c: [] for c in CAPS}
    X = {c: p["X0"] for c in CAPS}
    hist, rows, exec_q = [], [], []
    tok_in = tok_out = calls = 0
    horizon = traj.horizon if max_boundaries is None else min(traj.horizon, max_boundaries)

    for t in range(horizon):
        snap = make_snapshot(world, traj, t, noise_rng, p["noise_level"])
        locked = t < lock_until
        X_prev = dict(X)
        caps = {}
        for c in CAPS:
            realised = t <= obs_until and c == incumbent
            q = Q_SW if realised else snap["caps"][c]["q_obs"]
            windows[c] = (windows[c] + [q])[-p["W_R"]:]
            qbar = sum(windows[c]) / len(windows[c])
            X[c] = clip01((1 - p["alpha_X"]) * X[c] + p["alpha_X"] * qbar)
            mode = ("transition_realised" if realised else
                    "executed" if c == incumbent else "predicted")
            caps[c] = {"current": q, "q_decl": q, "mode": mode, "persisted": X[c],
                       "supported": q >= Q_HARD,
                       "signal": snap["caps"][c]["b_obs"],
                       "b_map": snap["caps"][c]["b_map"],
                       "b_obs": snap["caps"][c]["b_obs"]}
        sup_ne_hist = [c for c in CAPS
                       if caps[c]["supported"] != (X_prev[c] >= Q_HARD)]
        facts = {"t": t, "incumbent": incumbent, "border": snap["B"], "caps": caps,
                 "support_ne_history": sup_ne_hist,
                 "decisive": snap["B"] == 1 or bool(sup_ne_hist)}
        entry = {"t": t, "x": snap["x"], "incumbent": incumbent, "caps": caps,
                 "transfer_to": None}
        hist.append(entry)

        row = {"t": t, "locked": locked, "decisive": facts["decisive"],
               "incumbent": incumbent}
        if not locked:
            reports = {}
            for c in CAPS:
                view = (raw_view(c, hist) if arm == "raw"
                        else interface_view(c, facts, with_support=(arm == "dca")))
                text, a, b = backend.call("agent:" + c,
                                          AGENT_PROMPT[arm].format(cap=c),
                                          json.dumps(view))
                reports[c] = text
                tok_in += a; tok_out += b; calls += 1
            user = json.dumps({"t": t, "incumbent": incumbent, "reports": reports})
            text, a, b = backend.call("orchestrator", ORCHESTRATOR_PROMPT, user)
            tok_in += a; tok_out += b; calls += 1
            decision = parse_decision(text)
            row.update(verify(decision, facts, reports))
            row["decision"] = decision
            row["reports"] = reports
            row["declared"] = {c: {"current": round(caps[c]["current"], 4),
                                   "persisted": round(caps[c]["persisted"], 4),
                                   "supported": caps[c]["supported"]} for c in CAPS}
            target = decision["capability"] if decision else incumbent
            if target != incumbent:
                entry["transfer_to"] = target
                incumbent = target
                lock_until = obs_until = t + DT_LOCK
                row["transferred"] = True
        exec_q.append(Q_SW if t < lock_until else snap["caps"][incumbent]["q_obs"])
        rows.append(row)

    dec = [r for r in rows if not r["locked"]]
    dz = [r for r in dec if r["decisive"]]
    n = len(dec)
    return {"arm": arm, "seed": traj.seed, "family": traj.family,
            "boundaries": len(rows), "decided": n,
            "valid": sum(r["valid"] for r in dec),
            "compliant": sum(r["compliant"] for r in dec),
            "grounds_verified": sum(r["grounds_verified"] for r in dec),
            "reconstructed": sum(r["reconstructed"] for r in dec),
            "decisive": len(dz),
            "discovered": sum(bool(r["discovered"]) for r in dz),
            "switches": sum(bool(r.get("transferred")) for r in rows),
            "mean_experience": sum(exec_q) / len(exec_q),
            "calls": calls, "tok_in": tok_in, "tok_out": tok_out,
            "rows": rows}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=1, help="trials per family")
    ap.add_argument("--mock", default="faithful", choices=("faithful", "history"))
    ap.add_argument("--max-boundaries", type=int, default=None)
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
                res.append(run_arm(arm, traj, base, backend, args.max_boundaries))
    print(f"E2 harness, MOCK backend '{args.mock}' (no language model, no network); "
          f"development bank, {args.n}/family, config {config_hash(base)}")
    print(f"{'arm':<8}{'decided':>8}{'valid':>7}{'compl':>7}{'grounds':>8}"
          f"{'recon':>7}{'disc/decisive':>15}{'switch':>8}{'exp':>7}"
          f"{'calls':>8}{'tok_in/call':>12}{'tok_out/call':>13}")
    summary = []
    for arm in ARMS:
        rs = [r for r in res if r["arm"] == arm]
        s = {k: sum(r[k] for r in rs) for k in (
            "decided", "valid", "compliant", "grounds_verified", "reconstructed",
            "decisive", "discovered", "switches", "calls", "tok_in", "tok_out")}
        s["arm"] = arm
        s["mean_experience"] = sum(r["mean_experience"] for r in rs) / len(rs)
        summary.append(s)
        print(f"{arm:<8}{s['decided']:>8}{s['valid']:>7}{s['compliant']:>7}"
              f"{s['grounds_verified']:>8}{s['reconstructed']:>7}"
              f"{str(s['discovered']) + '/' + str(s['decisive']):>15}"
              f"{s['switches'] / len(rs):>8.2f}{s['mean_experience']:>7.3f}"
              f"{s['calls']:>8}{s['tok_in'] / s['calls']:>12.0f}"
              f"{s['tok_out'] / s['calls']:>13.0f}")
    with open(args.out + ".json", "w") as f:
        json.dump({"mock": args.mock, "summary": summary,
                   "trials": [{k: v for k, v in r.items() if k != "rows"}
                              for r in res]}, f, indent=1)


if __name__ == "__main__":
    main()

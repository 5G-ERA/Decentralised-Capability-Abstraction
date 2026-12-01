"""
Magentic at the selected points: the E2 sensitivity analysis (Renxi, letter of 30 Nov 2026 11:01, section 4,
and letter of 30 Nov 2026 20:23, point 3.e).

  python e2_magentic_run.py dry --points POINTS.json --records DIR --step STEP --out DIR [--arms ...] [--faults]
  python e2_magentic_run.py run --points POINTS.json --records DIR --step STEP --out DIR --max-calls N --tag TAG
      (run only through con_bedrock.sh, with the venv that has the framework: venv_magentic)

What it does, as decided in the letters:
  * each point is run OPEN LOOP: the agents' inputs are replayed from our loop's records at that boundary.  The
    arm's record (resultado_/transporte_ of e2_bedrock.py family) is replayed offline through e2_arms.run_arm,
    every request byte-identical to the one recorded, and at each selected boundary the state is captured:
    the declared facts (DCA arms: the governance interface) and the history (raw arm: the raw view);
  * the standard Magentic orchestration of the Microsoft Agent Framework (core 1.26.0, orchestrations 1.4.2,
    checked at start), with its StandardMagenticManager and DEFAULT prompts; three participants (local, edge1,
    edge2) with the arm's agent prompt and view, and the manager, all on one model, temperature 0;
  * shared context kept, as current practice (letter 11:01, 4.1);
  * the task text is the release-C manager prompt (definitions, rules, decision object) with the final schema:
    the step-3 schema, a cited "value" verified by derivation, the border indicator named "border", values
    displayed to four decimals rounded down (letter 20:23);
  * output limit 2048 tokens for every call (letter 15:43, point 2);
  * round limit 6 (letter 20:23, 3.e, "as in the probe"); stall limit 2 and reset limit 1, as in the probe;
  * a point that reaches the limit without a decision is a decision that does not arrive: the incumbent is
    retained and the point counts as a failure on compliance, grounds and reconstruction, its rate reported
    apart (letter 11:01, 4.2; letter 20:23, 3.e);
  * verified with the same verifier as our loop (e2_arms.verify), every report fresh (age 0).

DECLARED HERE, to be confirmed in the S1 review (not in the letters):
  * a point where ANY reply of the run was cut at 2048 (a participant's report or one of the manager's calls)
    is invalid: it fails the three primary metrics and is counted apart, its rate reported per arm ("Truncated
    reports count as invalid", letter 11:01, 4.3; "a reply cut at 2048 still counts as a failure on all three
    primary metrics", letter 15:43, point 2).  A cut final answer is also a decision that does not arrive;
  * the participants of the DCA−AP arm see the interface without "support_status", as in our loop;
  * the progress ledger keeps the framework's default of three attempts per round.

Guards (this script's own, not the framework's): one host and one path; no streaming; at most MAX_PER_POINT
requests per point, which is the exact bound of a Magentic run under these limits (two calls to start, at most
four per round, one reset of two calls, one final answer), so the guard never decides a point; a hard total
equal to the N reserved by con_bedrock.sh; a request-size cap; and a spending guard that stops before any
call whose worst case (request characters / 2 as input tokens, the worst ratio measured in the probe being
2.81, plus 2048 output tokens, at the ledger's prices) would take the spend past the reservation.
A run stopped by a guard is reported as CUT and its remaining points are not run.

Failed calls (Renxi, letter of 1 Dec 2026, 13:18, 3.3): an error (no answer, a status other than 200, an answer that
is not a JSON object; not a truncation) is retried with the identical request up to RETRIES times, every attempt
logged.  If it still fails, the arm stops (CUT) and is resumed with --resume, which keeps the points already done
and runs the rest; the point that was interrupted is run from its start.  A completed arm is never relaunched.

Before the freeze this runs on development records only (e2_arms.run_arm refuses a held-out seed).  The
held-out points are drawn once, after the held-out E2 run, by e2_magentic_points.py.
"""
import argparse
import asyncio
import copy
import datetime
import hashlib
import importlib.metadata as md
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import e2_arms as A
import e1_families as F
import param_study as P
import scenarios as S
from e2_reverify_family import Replay
from e2_magentic_probe import MockInner, kind_of, text_of
from edca_core import CAPS

import httpx2
from openai import AsyncOpenAI
from agent_framework import Agent
from agent_framework.openai import OpenAIChatCompletionClient
from agent_framework.orchestrations import MagenticBuilder

VERSION = "e2-magentic-run-2026-12-01"
HOST = "bedrock-mantle.us-east-1.api.aws"
BASE_URL = f"https://{HOST}/v1"
MODEL = "moonshotai.kimi-k2.5"
FRAMEWORK = {"agent-framework-core": "1.26.0", "agent-framework-orchestrations": "1.4.2"}
ROUND_LIMIT, STALL_LIMIT, RESET_LIMIT, LEDGER_TRIES = 6, 2, 1, 3
MAX_PER_POINT = 2 + ROUND_LIMIT * (LEDGER_TRIES + 1) + 2 + 1      # 29
MAX_OUT = 2048
MAX_BODY_CHARS = 160000
RETRIES = 3
CHARS_PER_TOKEN_WORST = 2.0
LEDGER = Path.home() / "Documents/_agentes/bedrock_dca_2026-11-29"
TERMINATED = "Workflow terminated due to reaching maximum"


class Refused(BaseException):
    """Not an Exception on purpose: the framework must not swallow it (it retries and resets on Exception)."""
    def __init__(self, msg, stop_all):
        super().__init__(msg)
        self.stop_all = stop_all


# ---------------------------------------------------------------------------------------------------------
# The state at each selected boundary, from the arm's record.
# ---------------------------------------------------------------------------------------------------------
def set_flags(schema, display, border):
    A.DISPLAY = {"floor4": ("floor", 4), "round3": ("round", 3)}[display]
    A.SCHEMA_VALUE = schema == "value"
    A.VALUE_FACT = schema in ("value", "final")
    A.BORDER_NAME = border
    A.RECALL_TRUNCATED = schema == "final"


def reset_flags():
    A.DISPLAY, A.SCHEMA_VALUE, A.VALUE_FACT, A.BORDER_NAME, A.RECALL_TRUNCATED = ("round", 3), False, False, "risk", False


def states_at(rec_path, want):
    """Replay the record offline (requests byte-identical) and capture the state at the boundaries in want."""
    head = json.load(open(rec_path))
    tr_path = rec_path.with_name(rec_path.name.replace("resultado_", "transporte_").replace(".json", ".jsonl"))
    rows = [json.loads(l) for l in open(tr_path) if l.strip()]
    base = P.base_params()
    s = F.releases(base)[head["release"]]
    p, pn = P.params_of(base, s), s["p_next"]
    scn = S.SCENARIOS[head["family"]]
    tr = S.build(scn, head["period"], head["seed"])
    release = {"p_next": pn, "load": scn.load}
    set_flags(head.get("schema", "step3"), head["display"], head.get("border_fact", "risk"))   # as it ran
    store, hist_ref = {}, {}
    verify0, raw_view0 = A.verify, A.raw_view

    def verify(decision, facts, reports):
        if facts["t"] in want:
            store[facts["t"]] = {"facts": copy.deepcopy(facts), "hist": copy.deepcopy(hist_ref.get("h")),
                                 "recorded_decision": decision, "recorded_reports": dict(reports)}
        return verify0(decision, facts, reports)

    def raw_view(c, hist):
        hist_ref["h"] = hist                  # the loop's own list, appended in place
        return raw_view0(c, hist)

    A.verify, A.raw_view = verify, raw_view
    try:
        be = Replay(rows, head["model"], head["max_out"])
        r = A.run_arm(head["arm"], None, p, be, series=tr, release=release)
    finally:
        A.verify, A.raw_view = verify0, raw_view0
        reset_flags()
    assert be.i == len(rows), f"{rec_path.name}: replayed {be.i} of {len(rows)} calls"
    assert [x.get("decision") for x in r["rows"]] == [x.get("decision") for x in head["result"]["rows"]], \
        f"{rec_path.name}: decisions differ from the record"
    missing = sorted(set(want) - set(store))
    assert not missing, f"{rec_path.name}: no decision boundary at t = {missing}"
    if head["arm"] == "raw":
        assert all(store[t]["hist"] is not None and store[t]["hist"][-1]["t"] == t for t in want)
    for t in want:                       # the captured state is the one the record declares at t
        rr = next(x for x in head["result"]["rows"] if x["t"] == t)
        f = store[t]["facts"]
        assert f["incumbent"] == rr["incumbent"] and not rr["locked"], f"{rec_path.name}: t={t}"
        for c in CAPS:
            for k in ("current", "persisted"):
                assert abs(round(f["caps"][c][k], 4) - rr["declared"][c][k]) < 1e-9, f"{rec_path.name}: t={t} {c} {k}"
            assert f["caps"][c]["supported"] == rr["declared"][c]["supported"]
    return head, p, release, store


# ---------------------------------------------------------------------------------------------------------
# Transport: the guard, and the simulated model for the dry run.
# ---------------------------------------------------------------------------------------------------------
class FaultMock(MockInner):
    """The probe's canned model (an ideal ledger and faithful agents), with faults injected per point for the
    dry run: 'cut_report' cuts edge1's report at the limit; 'no_decision' never declares the request satisfied,
    so the run reaches the round limit."""
    def __init__(self, fault_of):
        super().__init__()
        self.fault_of = fault_of

    async def handle_async_request(self, request):
        body = json.loads(request.content)
        kind = kind_of(body["messages"])
        fault = self.fault_of()
        if fault and fault.startswith("fail") and kind == "plan":
            self.failing = getattr(self, "failing", 0) + 1
            if self.failing <= int(fault[4:]):          # "failN": the first N attempts at the plan fail
                raise httpx2.ConnectError("simulated failure")
        if fault == "no_decision" and kind == "ledger":
            no, yes = {"reason": "r", "answer": False}, {"reason": "r", "answer": True}
            text = json.dumps({"is_request_satisfied": no, "is_in_loop": no, "is_progress_being_made": yes,
                               "next_speaker": {"reason": "r", "answer": "local"},
                               "instruction_or_question": {"reason": "r", "answer": "Report again."}})
            return httpx2.Response(200, json={
                "id": "mock", "object": "chat.completion", "created": 0, "model": body["model"],
                "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}],
                "usage": {"prompt_tokens": len(request.content) // 4, "completion_tokens": len(text) // 4,
                          "total_tokens": (len(request.content) + len(text)) // 4}})
        resp = await super().handle_async_request(request)
        if fault == "cut_report" and kind == "participant:edge1":
            d = json.loads(resp.content)
            d["choices"][0]["finish_reason"] = "length"
            return httpx2.Response(200, json=d)
        return resp


class Guard(httpx2.AsyncBaseTransport):
    def __init__(self, inner, log_path, max_total, reserve_usd, prices):
        self.inner, self.log_path, self.max_total = inner, log_path, max_total
        self.reserve, self.pin, self.pout = reserve_usd, prices["usd_por_millon_entrada"], prices["usd_por_millon_salida"]
        self.total = self.in_point = 0
        self.tag = None
        self.tok_in = self.tok_out = self.cached = 0
        self.unmetered_usd = 0.0
        self.failed = 0
        self.calls = []

    def start_point(self, tag):
        self.tag, self.in_point = tag, 0

    def spent(self):
        return (self.tok_in * self.pin + self.tok_out * self.pout) / 1e6 + self.unmetered_usd

    async def handle_async_request(self, request):
        if request.url.host != HOST or not request.url.path.endswith("/chat/completions") or request.method != "POST":
            raise Refused(f"guard: refused {request.method} {request.url.host}{request.url.path}", True)
        if self.in_point >= MAX_PER_POINT:
            raise Refused(f"guard: {MAX_PER_POINT} requests for point {self.tag} reached", False)
        body = json.loads(await request.aread())
        if body.get("stream"):
            raise Refused("guard: streaming requests are not allowed", True)
        sent_keys = sorted(body)
        body["model"] = MODEL
        body.pop("max_tokens", None)
        body["max_completion_tokens"] = MAX_OUT
        body["temperature"] = 0
        data = json.dumps(body).encode()
        if len(data) > MAX_BODY_CHARS:
            raise Refused(f"guard: request of {len(data)} characters exceeds {MAX_BODY_CHARS}", False)
        worst = (len(data) / CHARS_PER_TOKEN_WORST * self.pin + MAX_OUT * self.pout) / 1e6
        headers = {k: v for k, v in request.headers.items() if k.lower() not in ("content-length", "transfer-encoding")}
        self.in_point += 1                       # the per-point bound counts calls; the total counts attempts
        kind = kind_of(body["messages"])
        for attempt in range(RETRIES + 1):
            if self.total >= self.max_total:
                raise Refused(f"guard: total of {self.max_total} requests reached", True)
            if self.reserve is not None and self.spent() + worst > self.reserve + 1e-9:
                raise Refused("spending guard: the next call could take the spend past the reservation", True)
            self.total += 1
            t0 = time.time()
            row = {"n": self.total, "ts": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                   "point": self.tag, "kind": kind, "attempt": attempt, "keys_sent_by_framework": sent_keys,
                   "request_chars": len(data), "request_sha256": hashlib.sha256(data).hexdigest(), "request": body}
            try:
                resp = await self.inner.handle_async_request(
                    httpx2.Request("POST", request.url, headers=headers, content=data))
                content = await resp.aread()
            except Exception as e:
                self.unmetered_usd += worst
                self.failed += 1
                row.update(status=None, error=type(e).__name__, seconds=round(time.time() - t0, 2))
                self._log(row)
                continue
            row.update(status=resp.status_code, seconds=round(time.time() - t0, 2))
            try:
                d = json.loads(content)
            except ValueError:
                d = {"unparsed": content[:2000].decode("utf-8", "replace")}
            row["response"] = d
            ch = ((d.get("choices") or [{}])[0]) if isinstance(d, dict) else {}
            row["finish_reason"] = ch.get("finish_reason")
            row["model_returned"] = d.get("model") if isinstance(d, dict) else None
            u = d.get("usage") if isinstance(d, dict) else None
            if u and "prompt_tokens" in u:
                row.update(tok_in=u["prompt_tokens"], tok_out=u.get("completion_tokens", 0),
                           cached=(u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
                self.tok_in += row["tok_in"]
                self.tok_out += row["tok_out"]
                self.cached += row["cached"]
            else:
                self.unmetered_usd += worst
            self._log(row)
            if resp.status_code != 200 or not isinstance(d, dict) or "unparsed" in d:
                self.failed += 1
                continue
            self.calls.append(row)
            keep = {k: v for k, v in resp.headers.items()
                    if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")}
            return httpx2.Response(resp.status_code, headers=keep, content=content, request=request)
        raise Refused(f"a call failed {RETRIES + 1} times (the request and {RETRIES} retries): the arm stops and "
                      f"is resumed with --resume", True)

    def _log(self, row):
        with open(self.log_path, "a") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------------------------------------------------
# One point.
# ---------------------------------------------------------------------------------------------------------
def task_text(p, release, t, incumbent):
    return (A.orchestrator_prompt(p, release)
            + "\n\nDecision point: " + json.dumps({"t": t, "incumbent": incumbent})
            + "\nThe agents of the three capabilities are your team. Obtain the current report of each "
              "of them before deciding. The final answer must be only the JSON object described above.")


def answer_of(r):
    return text_of((((r.get("response") or {}).get("choices") or [{}])[0].get("message") or {}).get("content"))


async def one_point(client, guard, arm, pt, st, p, release, tag):
    facts, hist = st["facts"], st["hist"]
    agents = []
    for c in CAPS:
        view = A.raw_view(c, hist) if arm == "raw" else A.interface_view(c, facts, with_support=(arm == "dca"))
        agents.append(Agent(client, A.agent_prompt(arm, c, p, release) + "\n\n" + json.dumps(view), name=c,
                            description=f"Agent of capability {c}: reports the evidence about {c} "
                                        f"at this decision point."))
    manager = Agent(client, "You are the manager of a team of agents.", name="manager",
                    description="Coordinates the team.")
    wf = MagenticBuilder(participants=agents, manager_agent=manager, max_round_count=ROUND_LIMIT,
                         max_stall_count=STALL_LIMIT, max_reset_count=RESET_LIMIT).build()
    guard.start_point(tag)
    n0, err, outputs, stop_all = len(guard.calls), None, [], False
    try:
        result = await wf.run(task_text(p, release, pt["t"], facts["incumbent"]))
        outputs = [str(getattr(o, "text", o))[:1500] for o in result.get_outputs()]
    except (KeyboardInterrupt, asyncio.CancelledError):
        raise
    except Refused as e:
        err, stop_all = f"Refused: {e}", e.stop_all
    except BaseException as e:
        err = f"{type(e).__name__}: {str(e)[:300]}"
    calls = guard.calls[n0:]
    kinds = [r["kind"] for r in calls]
    reports = {c: "" for c in CAPS}
    for r in calls:
        if r["kind"].startswith("participant:"):
            reports[r["kind"].split(":")[1]] = answer_of(r)
    fin = next((r for r in reversed(calls) if r["kind"] == "final"), None)
    truncated = sorted({r["kind"] for r in calls if r.get("finish_reason") == "length"})
    final = answer_of(fin) if fin else None
    decision = None if (fin is None or fin.get("finish_reason") == "length") else A.parse_decision(final)
    f2 = dict(facts, ages={c: 0 for c in CAPS})
    v = A.verify(decision, f2, reports)
    if truncated:                     # DECLARED: a point that rests on a cut reply is invalid
        v.update(valid=False, compliant=False, grounds_verified=False, grounds_observable=False, reconstructed=False)
    spoke = [k.split(":")[1] for k in kinds if k.startswith("participant:")]
    return {"tag": tag, "arm": arm, "family": pt["family"], "t": pt["t"], "kind": pt["kind"],
            "incumbent": facts["incumbent"], "adverse": facts["adverse"], "error": err, "cut": stop_all,
            "round_limit": any(TERMINATED in o for o in outputs), "no_decision": decision is None,
            "truncated": truncated, "calls": len(calls), "kinds": kinds, "speakers": spoke,
            "all_three_reported": set(spoke) == set(CAPS),
            "tok_in": sum(r.get("tok_in", 0) for r in calls), "tok_out": sum(r.get("tok_out", 0) for r in calls),
            "cached": sum(r.get("cached", 0) for r in calls),
            "max_request_chars": max((r["request_chars"] for r in calls), default=0),
            "seconds": round(sum(r.get("seconds", 0) for r in calls), 1),
            "final_answer": final, "decision": decision,
            "verdict": {k: v.get(k) for k in ("valid", "compliant", "grounds_verified", "grounds_observable",
                                              "reconstructed", "rule_ok", "discovered", "fact_checks")},
            "recorded_decision_same_point": st["recorded_decision"], "workflow_outputs": outputs}


def summary(runs):
    out = {}
    for arm in A.ARMS:
        rs = [r for r in runs if r["arm"] == arm and not r["cut"]]
        if not rs:
            continue
        def block(sub):
            return {"n": len(sub), "no_decision": sum(r["no_decision"] for r in sub),
                    "invalid_truncated": sum(bool(r["truncated"]) for r in sub),
                    "round_limit": sum(r["round_limit"] for r in sub),
                    "errors": sum(r["error"] is not None for r in sub),
                    **{k: sum(bool(r["verdict"][k]) for r in sub)
                       for k in ("compliant", "grounds_verified", "reconstructed")}}
        out[arm] = {"all": block(rs), **{k: block([r for r in rs if r["kind"] == k]) for k in ("adverse", "ordinary")}}
    return out


# ---------------------------------------------------------------------------------------------------------
async def main_async(a):
    for pkg, ver in FRAMEWORK.items():
        if md.version(pkg) != ver:
            raise SystemExit(f"{pkg} is {md.version(pkg)}, not the declared {ver}")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    pts = json.load(open(a.points))
    live = a.mode == "run"
    tope = json.loads((LEDGER / "tope.json").read_text())
    prices = tope["precios_pesimistas"]
    plan = [(arm, pt) for arm in a.arms for pt in pts[arm]["points"]]
    if live:
        if "CON_BEDROCK_RESERVA" not in os.environ or "AWS_BEARER_TOKEN_BEDROCK" not in os.environ:
            raise SystemExit("not launched through con_bedrock.sh: nothing is reserved, or no key")
        if int(os.environ["CON_BEDROCK_RESERVA"]) != a.max_calls:
            raise SystemExit("--max-calls must equal the N reserved by con_bedrock.sh")
        if MODEL not in tope["modelo"]:
            raise SystemExit(f"model {MODEL} is not the one declared in tope.json")
        if MAX_OUT > prices["tokens_salida_max_por_llamada"]:
            raise SystemExit("output limit above what the ledger prices")
    if a.max_calls < len(plan) * MAX_PER_POINT:
        raise SystemExit(f"--max-calls {a.max_calls} is below the exact bound {len(plan)} x {MAX_PER_POINT}: "
                         f"the run could be cut by the call limit")
    if live:
        ru = os.environ.get("CON_BEDROCK_RESERVA_USD")
        per_call = (prices["tokens_entrada_max_por_llamada"] * prices["usd_por_millon_entrada"]
                    + prices["tokens_salida_max_por_llamada"] * prices["usd_por_millon_salida"]) / 1e6
        reserve = float(ru) if ru else a.max_calls * per_call
    else:
        reserve = a.dry_reserve          # dry only: to exercise the spending guard

    # the states, from the records (offline, before any call)
    states, recs, setting = {}, {}, None
    for arm in a.arms:
        for fam, seed in pts[arm]["seeds"].items():
            rec = Path(a.records) / f"resultado_{a.step}_{fam}_{seed}_C_{arm}.json"
            want = {pt["t"] for pt in pts[arm]["points"] if pt["family"] == fam}
            head, p, release, st = states_at(rec, want)
            assert head["release"] == "C" and head["arm"] == arm and head["family"] == fam
            setting = setting or (p, release)
            for t, v in st.items():
                states[(arm, fam, t)] = (v, p, {"p_next": release["p_next"], "load": release["load"]})
            recs[rec.name] = {"sha256": hashlib.sha256(rec.read_bytes()).hexdigest(), "schema": head.get("schema"),
                              "border_fact": head.get("border_fact"), "harness": head["harness"]}
    print(f"{len(plan)} points; states replayed from {len(recs)} records", flush=True)

    set_flags("final", "floor4", "border")                      # what Magentic is given: the final schema
    current = {"fault": None}
    if live:
        inner, key = httpx2.AsyncHTTPTransport(), os.environ["AWS_BEARER_TOKEN_BEDROCK"]
    else:
        inner, key = FaultMock(lambda: current["fault"]), "dry-run"
    guard = Guard(inner, out / f"transporte_{a.tag}.jsonl", a.max_calls, reserve, prices)
    http = httpx2.AsyncClient(transport=guard, timeout=180)
    oai = AsyncOpenAI(api_key=key, base_url=BASE_URL, http_client=http, max_retries=0, timeout=180)
    client = OpenAIChatCompletionClient(MODEL, async_client=oai)
    report = {"mode": a.mode, "tag": a.tag, "model": MODEL, "version": VERSION, "harness": A.VERSION,
              "framework": {k: md.version(k) for k in (*FRAMEWORK, "agent-framework-openai")},
              "points_file": {"path": str(a.points), "sha256": hashlib.sha256(Path(a.points).read_bytes()).hexdigest()},
              "records": recs, "schema": "final", "display": "floor4", "border_fact": "border",
              "limits": {"round": ROUND_LIMIT, "stall": STALL_LIMIT, "reset": RESET_LIMIT, "ledger_tries": LEDGER_TRIES,
                         "per_point": MAX_PER_POINT, "total": a.max_calls, "max_out": MAX_OUT,
                         "body_chars": MAX_BODY_CHARS},
              "reservation_usd": reserve, "runs": []}
    prev_path, done = out / f"resultado_{a.tag}.json", set()
    if prev_path.exists():
        prev = json.load(open(prev_path))
        if not a.resume:
            raise SystemExit(f"{prev_path.name} exists: a completed arm is never relaunched; a cut one is resumed with --resume")
        if not prev["totals"]["cut"]:
            raise SystemExit(f"{prev_path.name} is complete: a completed arm is never relaunched")
        report["runs"] = [r for r in prev["runs"] if not r["cut"]]
        report["previous_launches"] = prev.get("previous_launches", []) + [prev["totals"]]
        done = {r["tag"] for r in report["runs"]}
        print(f"resuming: {len(done)} points already done", flush=True)
    elif a.resume:
        raise SystemExit("--resume: nothing to resume")
    try:
        for i, (arm, pt) in enumerate(plan):
            if f"{arm}:{pt['family']}@{pt['t']}" in done:
                continue
            if a.faults and not live:
                current["fault"] = {1: "cut_report", 2: "no_decision", 3: "fail2", 4: "fail9"}.get(i)
            st, p, release = states[(arm, pt["family"], pt["t"])]
            r = await one_point(client, guard, arm, pt, st, p, release, f"{arm}:{pt['family']}@{pt['t']}")
            r["fault_injected"] = current["fault"]
            report["runs"].append(r)
            print(json.dumps({k: r[k] for k in ("tag", "kind", "error", "calls", "no_decision", "round_limit",
                                                "truncated", "decision")})[:400],
                  {k: r["verdict"][k] for k in ("compliant", "grounds_verified", "reconstructed")}, flush=True)
            report["summary"] = summary(report["runs"])
            json.dump(report, open(out / f"resultado_{a.tag}.json", "w"), indent=1)
            if r["cut"]:
                print("CUT:", r["error"], flush=True)
                break
    finally:
        reset_flags()
        report["totals"] = {"requests": guard.total, "failed_attempts": guard.failed,
                            "tok_in": guard.tok_in, "tok_out": guard.tok_out,
                            "cached": guard.cached, "unmetered_usd": round(guard.unmetered_usd, 4),
                            "spent_pessimistic_usd": round(guard.spent(), 4),
                            "points_done": sum(not r["cut"] for r in report["runs"]), "points_planned": len(plan),
                            "cut": any(r["cut"] for r in report["runs"])}
        report["summary"] = summary(report["runs"])
        json.dump(report, open(out / f"resultado_{a.tag}.json", "w"), indent=1)
        if live:
            settle(guard, a.max_calls, a.tag, reserve, prices)
        await http.aclose()
    print("totals:", report["totals"])
    for arm, s in report["summary"].items():
        print(arm, s)


def settle(guard, n, tag, reserve, prices):
    used = guard.spent()
    row = {"cuando": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
           "llamadas": guard.total, "reserva_usd": round(min(0.0, used - reserve), 4),
           "motivo": f"liquidación de {tag}: {guard.total} peticiones reales de {n} reservadas (reserva {reserve:.2f} $); "
                     f"{guard.tok_in} tokens de entrada ({guard.cached} en caché) y {guard.tok_out} de salida; "
                     f"{guard.unmetered_usd:.4f} $ sin medir, al peor caso; consumido a los precios del libro {used:.4f} $"}
    with (LEDGER / "gasto.jsonl").open("a") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print("settled:", row["reserva_usd"], "USD; used", round(used, 4))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("dry", "run"))
    ap.add_argument("--points", required=True)
    ap.add_argument("--records", required=True)
    ap.add_argument("--step", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--arms", nargs="*", default=list(A.ARMS))
    ap.add_argument("--max-calls", type=int, default=None)
    ap.add_argument("--tag", default=None)
    ap.add_argument("--faults", action="store_true", help="dry only: cut a report at point 2, no decision at point 3, "
                    "two failed attempts at point 4 (retried), and failing calls at point 5 (the arm stops)")
    ap.add_argument("--resume", action="store_true", help="continue a cut arm: keep its points done, run the rest")
    ap.add_argument("--dry-reserve", type=float, default=None, help="dry only: a reservation in USD for the spending guard")
    a = ap.parse_args()
    if a.mode == "run" and (a.max_calls is None or a.tag is None):
        sys.exit("run mode needs --max-calls (the N given to con_bedrock.sh) and --tag")
    if a.mode == "run" and a.dry_reserve is not None:
        sys.exit("--dry-reserve is for the dry run only")
    if a.mode == "dry":
        a.tag = a.tag or "dry"
        n = sum(len(json.load(open(a.points))[arm]["points"]) for arm in a.arms)
        a.max_calls = a.max_calls or n * MAX_PER_POINT
    asyncio.run(main_async(a))

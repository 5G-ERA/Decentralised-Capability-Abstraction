"""
Probe: can the E2 comparison run on the standard Magentic orchestration of the
Microsoft Agent Framework, with the model served by Bedrock?

  python e2_magentic_probe.py dry  --transport <trajectory200 transport> --out DIR
  python e2_magentic_probe.py run  --transport ...                       --out DIR
      (run only through con_bedrock.sh; needs AWS_BEARER_TOKEN_BEDROCK)

What it does.  It replays the recorded trajectory of seed 1000 (development
bank) offline to recover, at three decision points, exactly what each
capability's agent was shown.  At each of them it builds a Magentic workflow
with the framework's own StandardMagenticManager and DEFAULT prompts (facts,
plan, progress ledger, final answer): three participants (local, edge1, edge2)
and the manager, all on one model.  The release (definitions, rules, decision
format) is given in the task, as text.  The final answer is parsed and checked
with the same verifier as the earlier harness (e2_arms.verify).

Every HTTP request goes through a guard that this script owns, not the
framework: one host only, a hard cap on the number of requests (per run and in
total), a cap on the request size and on the output tokens, temperature 0, no
retries, and a transport log without headers.

Development seed 1000 only.  This is a feasibility probe, not a measurement:
three decision points support no claim about any arm.
"""
import argparse
import asyncio
import copy
import datetime
import hashlib
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import e2_arms as A
import e2_reverify as RV
from edca_core import CAPS, World, Trajectory, DEFAULT_PARAMS

import httpx2
from openai import AsyncOpenAI
from agent_framework import Agent
from agent_framework.openai import OpenAIChatCompletionClient
from agent_framework.orchestrations import MagenticBuilder

HOST = "bedrock-mantle.us-east-1.api.aws"
BASE_URL = f"https://{HOST}/v1"
MODEL = "moonshotai.kimi-k2.5"
MAX_TOTAL, MAX_PER_RUN = 40, 13
MAX_BODY_CHARS, MAX_OUT = 40000, 1024
RESERVED_CALLS = 150                       # declared to con_bedrock.sh
SEED = 1000
MARKS = (("facts", "Below I will present you a request."),
         ("plan", "To address this request we have assembled the following team"),
         ("ledger", "Recall we are working on the following request"),
         ("final", "We have completed the task."),
         ("facts_update", "As a reminder, we are working to solve the following task"),
         ("plan_update", "Please briefly explain what went wrong on this last run"))


class Refused(RuntimeError):
    pass


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(p.get("text", "") for p in content if isinstance(p, dict))
    return ""


def kind_of(messages):
    sysm = next((text_of(m.get("content")) for m in messages if m.get("role") in ("system", "developer")), "")
    if sysm.startswith("You are the agent of capability "):
        return "participant:" + sysm[len("You are the agent of capability "):].split(".")[0].strip()
    last_user = next((text_of(m.get("content")) for m in reversed(messages) if m.get("role") == "user"), "")
    for k, mark in MARKS:
        if mark in last_user:
            return k
    return "other"


class MockInner(httpx2.AsyncBaseTransport):
    """Canned answers for the dry run: an ideal manager and faithful agents."""
    def __init__(self):
        self.order = {}

    async def handle_async_request(self, request):
        body = json.loads(request.content)
        msgs = body["messages"]
        kind = kind_of(msgs)
        run = hashlib.sha256(text_of(msgs[0].get("content")).encode()).hexdigest()[:6]
        if kind.startswith("participant:"):
            text = text_of(msgs[0]["content"]).rsplit("\n\n", 1)[-1][:600]
        elif kind == "ledger":
            spoken = {m.get("name") for m in msgs if m.get("name") in CAPS}
            todo = [c for c in CAPS if c not in spoken]
            yes = {"reason": "r", "answer": True}
            no = {"reason": "r", "answer": False}
            text = json.dumps({"is_request_satisfied": no if todo else yes, "is_in_loop": no,
                               "is_progress_being_made": yes,
                               "next_speaker": {"reason": "r", "answer": (todo or [CAPS[0]])[0]},
                               "instruction_or_question": {"reason": "r", "answer": "Report now."}})
        elif kind == "final":
            text = json.dumps({"capability": "edge1", "rule": "retain", "facts": []})
        else:
            text = "1. GIVEN OR VERIFIED FACTS\n- none\n- Ask each agent for its report."
        out = {"id": "mock", "object": "chat.completion", "created": 0, "model": body["model"],
               "choices": [{"index": 0, "finish_reason": "stop",
                            "message": {"role": "assistant", "content": text}}],
               "usage": {"prompt_tokens": len(request.content) // 4,
                         "completion_tokens": len(text) // 4,
                         "total_tokens": (len(request.content) + len(text)) // 4}}
        return httpx2.Response(200, json=out)


class Guard(httpx2.AsyncBaseTransport):
    def __init__(self, inner, log_path):
        self.inner, self.log_path = inner, log_path
        self.total = self.in_run = 0
        self.run_tag = "stage0"
        self.tok_in = self.tok_out = 0
        self.unmetered = 0
        self.calls = []

    def start_run(self, tag):
        self.run_tag, self.in_run = tag, 0

    async def handle_async_request(self, request):
        if request.url.host != HOST or not request.url.path.endswith("/chat/completions") \
                or request.method != "POST":
            raise Refused(f"guard: refused {request.method} {request.url.host}{request.url.path}")
        if self.total >= MAX_TOTAL:
            raise Refused(f"guard: total cap of {MAX_TOTAL} requests reached")
        if self.in_run >= MAX_PER_RUN:
            raise Refused(f"guard: cap of {MAX_PER_RUN} requests for run {self.run_tag} reached")
        raw = await request.aread()
        body = json.loads(raw)
        if body.get("stream"):
            raise Refused("guard: streaming requests are not allowed in the probe")
        sent_keys = sorted(body)
        body["model"] = MODEL
        body.pop("max_tokens", None)
        body["max_completion_tokens"] = min(int(body.get("max_completion_tokens") or MAX_OUT), MAX_OUT)
        body["temperature"] = 0
        data = json.dumps(body).encode()
        if len(data) > MAX_BODY_CHARS:
            raise Refused(f"guard: request of {len(data)} characters exceeds {MAX_BODY_CHARS}")
        headers = {k: v for k, v in request.headers.items()
                   if k.lower() not in ("content-length", "transfer-encoding")}
        req = httpx2.Request("POST", request.url, headers=headers, content=data)
        self.total += 1
        self.in_run += 1
        kind = kind_of(body["messages"])
        t0 = time.time()
        row = {"n": self.total, "run": self.run_tag, "kind": kind, "keys_sent_by_framework": sent_keys,
               "request_chars": len(data), "request_sha256": hashlib.sha256(data).hexdigest(),
               "request": body}
        try:
            resp = await self.inner.handle_async_request(req)
            content = await resp.aread()
        except Exception as e:
            self.unmetered += 1
            row.update(error=type(e).__name__, seconds=round(time.time() - t0, 2))
            self._log(row)
            raise
        row.update(status=resp.status_code, seconds=round(time.time() - t0, 2))
        try:
            d = json.loads(content)
        except Exception:
            d = {"unparsed": content[:2000].decode("utf-8", "replace")}
        row["response"] = d
        u = d.get("usage") if isinstance(d, dict) else None
        if u and "prompt_tokens" in u:
            row.update(tok_in=u["prompt_tokens"], tok_out=u.get("completion_tokens", 0))
            self.tok_in += row["tok_in"]
            self.tok_out += row["tok_out"]
        else:
            self.unmetered += 1
        self._log(row)
        self.calls.append(row)
        keep = {k: v for k, v in resp.headers.items()
                if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")}
        return httpx2.Response(resp.status_code, headers=keep, content=content, request=request)

    def _log(self, row):
        with open(self.log_path, "a") as f:
            f.write(json.dumps(row) + "\n")


def recorded_points(transport, params_path):
    """Replay the recorded trajectory offline and capture, per arm and decision
    point, the facts, the history and what was decided then."""
    rows = [json.loads(l) for l in open(transport) if l.strip()]
    with open(params_path) as f:
        base = dict(DEFAULT_PARAMS, **json.load(f)["params"])
    backend = RV.ReplayBackend(rows, MODEL)
    traj = Trajectory("normal", SEED, World(), amp_override=base.get("hover_amp"))
    store, cur, hist_ref = {}, {"arm": None}, {}
    verify0, raw_view0 = A.verify, A.raw_view

    def verify(decision, facts, reports):
        store[(cur["arm"], facts["t"])] = {
            "facts": copy.deepcopy(facts), "hist": copy.deepcopy(hist_ref.get(cur["arm"])),
            "recorded_decision": decision, "recorded_reports": dict(reports)}
        return verify0(decision, facts, reports)

    def raw_view(c, hist):
        hist_ref[cur["arm"]] = hist
        return raw_view0(c, hist)

    A.verify, A.raw_view = verify, raw_view
    res = {}
    try:
        for arm in A.ARMS:
            cur["arm"] = arm
            res[arm] = A.run_arm(arm, traj, base, backend)
    finally:
        A.verify, A.raw_view = verify0, raw_view0
    assert backend.i == len(rows), "replay did not consume the whole record"
    return base, store, res


def choose(res):
    def first(arm, cond):
        return next(r["t"] for r in res[arm]["rows"] if not r["locked"] and r["t"] >= 12 and cond(r))
    # seed 1000 has no boundary where the INCUMBENT is the adverse capability; its adverse
    # boundaries (history favours a capability that current evidence does not support) are 122-127
    return [("raw", first("raw", lambda r: r["ap_adverse"]), "adverse AP-decisive"),
            ("dca", first("dca", lambda r: r["ap_adverse"]), "adverse AP-decisive"),
            ("dca", first("dca", lambda r: not r["ap_decisive"]), "ordinary")]


def task_text(p, t, incumbent):
    return (A.orchestrator_prompt(p)
            + "\n\nDecision point: " + json.dumps({"t": t, "incumbent": incumbent})
            + "\nThe agents of the three capabilities are your team. Obtain the current report of each "
              "of them before deciding. The final answer must be only the JSON object described above.")


async def one_run(client, guard, arm, t, point, p, tag):
    facts, hist = point["facts"], point["hist"]
    agents = []
    for c in CAPS:
        view = A.raw_view(c, hist) if arm == "raw" else A.interface_view(c, facts, with_support=True)
        agents.append(Agent(client, A.agent_prompt(arm, c, p) + "\n\n" + json.dumps(view), name=c,
                            description=f"Agent of capability {c}: reports the evidence about {c} "
                                        f"at this decision point."))
    manager = Agent(client, "You are the manager of a team of agents.", name="manager",
                    description="Coordinates the team.")
    wf = MagenticBuilder(participants=agents, manager_agent=manager, max_round_count=6,
                         max_stall_count=2, max_reset_count=1).build()
    guard.start_run(tag)
    n0, err, outputs = len(guard.calls), None, None
    try:
        result = await wf.run(task_text(p, t, facts["incumbent"]))
        outputs = [str(getattr(o, "text", o))[:1500] for o in result.get_outputs()]
    except BaseException as e:                       # the guard's refusal included
        err = f"{type(e).__name__}: {str(e)[:300]}"
        if isinstance(e, (KeyboardInterrupt, asyncio.CancelledError)):
            raise
    calls = guard.calls[n0:]
    answer = lambda r: text_of(((r.get("response") or {}).get("choices") or [{}])[0]
                               .get("message", {}).get("content"))
    kinds = [r["kind"] for r in calls]
    reports = {c: "" for c in CAPS}
    for r in calls:
        if r["kind"].startswith("participant:"):
            reports[r["kind"].split(":")[1]] = answer(r)
    final = next((answer(r) for r in reversed(calls) if r["kind"] == "final"), None)
    decision = A.parse_decision(final) if final else None
    f2 = dict(facts, ages={c: 0 for c in CAPS})
    verdict = A.verify(decision, f2, reports) if final else {}
    spoke = [k.split(":")[1] for k in kinds if k.startswith("participant:")]
    return {"tag": tag, "arm": arm, "t": t, "incumbent": facts["incumbent"],
            "adverse": facts["adverse"], "error": err, "calls": len(calls), "kinds": kinds,
            "speakers": spoke, "all_three_reported": set(spoke) == set(CAPS),
            "tok_in": sum(r.get("tok_in", 0) for r in calls),
            "tok_out": sum(r.get("tok_out", 0) for r in calls),
            "max_request_chars": max((r["request_chars"] for r in calls), default=0),
            "seconds": round(sum(r.get("seconds", 0) for r in calls), 1),
            "finish_reasons": sorted({((r.get("response") or {}).get("choices") or [{}])[0]
                                      .get("finish_reason") for r in calls}, key=str),
            "final_answer": final, "decision": decision,
            "verdict": {k: verdict.get(k) for k in ("valid", "compliant", "grounds_verified",
                                                    "reconstructed", "rule_ok")},
            "recorded_decision_same_point": point["recorded_decision"],
            "workflow_outputs": outputs}


async def main_async(args):
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    base, store, res = recorded_points(args.transport, args.params)
    points = choose(res)
    print("decision points:", points, flush=True)
    live = args.mode == "run"
    key = os.environ["AWS_BEARER_TOKEN_BEDROCK"] if live else "dry-run"
    inner = httpx2.AsyncHTTPTransport() if live else MockInner()
    guard = Guard(inner, out / f"transporte_{args.mode}.jsonl")
    http = httpx2.AsyncClient(transport=guard, timeout=180)
    oai = AsyncOpenAI(api_key=key, base_url=BASE_URL, http_client=http, max_retries=0, timeout=180)
    client = OpenAIChatCompletionClient(MODEL, async_client=oai)
    report = {"mode": args.mode, "model": MODEL, "seed": SEED, "version": A.VERSION,
              "framework": {"core": "1.26.0", "openai": "1.18.2", "orchestrations": "1.4.2"},
              "limits": {"total": MAX_TOTAL, "per_run": MAX_PER_RUN, "body_chars": MAX_BODY_CHARS,
                         "max_out": MAX_OUT}, "runs": []}
    try:
        try:                                          # stage 0: one plain call through the framework
            r = await Agent(client, "Reply with the single word: ok", name="probe").run("Say ok.")
            report["stage0"] = {"ok": True, "text": r.text[:80],
                                "keys_sent_by_framework": guard.calls[-1]["keys_sent_by_framework"],
                                "status": guard.calls[-1]["status"],
                                "model_returned": guard.calls[-1]["response"].get("model")}
        except Exception as e:
            report["stage0"] = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:400]}"}
        print("stage 0:", report["stage0"], flush=True)
        if report["stage0"]["ok"]:
            for i, (arm, t, what) in enumerate(points):
                r = await one_run(client, guard, arm, t, store[(arm, t)], base, f"run{i + 1}:{arm}@{t}")
                r["point"] = what
                report["runs"].append(r)
                print(json.dumps({k: r[k] for k in ("tag", "error", "calls", "kinds", "tok_in", "tok_out",
                                                    "decision", "verdict")})[:900], flush=True)
                json.dump(report, open(out / f"resultado_{args.mode}.json", "w"), indent=1)
    finally:
        report["totals"] = {"requests": guard.total, "tok_in": guard.tok_in, "tok_out": guard.tok_out,
                            "unmetered": guard.unmetered}
        json.dump(report, open(out / f"resultado_{args.mode}.json", "w"), indent=1)
        if live:
            settle(Path(args.ledger_dir), guard)
        await http.aclose()
    print("totals:", report["totals"])


def settle(d, guard):
    tope = json.loads((d / "tope.json").read_text())
    pr = tope["precios_pesimistas"]
    per = (pr["tokens_entrada_max_por_llamada"] * pr["usd_por_millon_entrada"]
           + pr["tokens_salida_max_por_llamada"] * pr["usd_por_millon_salida"]) / 1e6
    reserve = RESERVED_CALLS * per
    worst = (MAX_BODY_CHARS / 3 * pr["usd_por_millon_entrada"] + MAX_OUT * pr["usd_por_millon_salida"]) / 1e6
    used = (guard.tok_in * pr["usd_por_millon_entrada"] + guard.tok_out * pr["usd_por_millon_salida"]) / 1e6 \
        + guard.unmetered * worst
    row = {"cuando": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
           "llamadas": guard.total, "reserva_usd": round(-(reserve - used), 4),
           "motivo": f"liquidación de sonda_magentic: {guard.total} peticiones reales (reserva de "
                     f"{RESERVED_CALLS} llamadas); {guard.tok_in} tokens de entrada y {guard.tok_out} de "
                     f"salida; {guard.unmetered} sin medir, contadas al peor caso; consumido a precio "
                     f"pesimista {used:.4f} $"}
    with open(d / "gasto.jsonl", "a") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print("settled:", row["reserva_usd"], "USD; used", round(used, 4))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("dry", "run"))
    ap.add_argument("--transport", required=True)
    ap.add_argument("--params", default="../config/frozen_candidate_v1.json")
    ap.add_argument("--out", required=True)
    ap.add_argument("--ledger-dir", default=str(Path.home() / "Documents/_agentes/bedrock_dca_2026-11-29"))
    a = ap.parse_args()
    if a.mode == "run" and not os.environ.get("AWS_BEARER_TOKEN_BEDROCK"):
        sys.exit("run mode needs the key in the environment: launch through con_bedrock.sh")
    asyncio.run(main_async(a))

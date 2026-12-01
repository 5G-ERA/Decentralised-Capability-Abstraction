"""
Bedrock backend and runner for the E2 arms (e2_arms.py).

NOT to be run directly.  Launch through the wrapper, which reserves the worst
case in the ledger and puts the short-lived Bedrock key in this process's
environment (and nowhere else):

    ~/Documents/_agentes/bedrock_dca_2026-11-29/con_bedrock.sh \
        --llamadas N --motivo "<step> sha256:<authorisation>" \
        python3 e2_bedrock.py probe --model <id>
    ... python3 e2_bedrock.py run --model <id> --seeds 1000 --arms raw dca_ap dca \
        --max-boundaries 30 --max-calls N
    ... python3 e2_bedrock.py family --model <id> --family S-dip --seed 1500 \
        --release C --arm dca --max-calls 800 --step ... --outdir ...
    python3 e2_bedrock.py family ... --dry      (simulated model: no key, no network, no ledger)

Family mode (30 Nov 2026) runs ONE arm of ONE development trajectory of a scenario
family per invocation, with the prompts of the given release.  One arm calls the model
at most 4 times per undecided boundary (three agents and the manager), so
--max-calls 4 x horizon (800 for 200 boundaries) is an exact bound: the arm cannot be
cut by the limit.  A spending guard also stops before any call whose worst case would
take the spend past the reservation.

Guarded reservation (30 Nov 2026, Adrián's option B, DEVELOPMENT runs only): when the
wrapper is given --usd X it reserves X USD instead of the worst case of N calls and passes
it in CON_BEDROCK_RESERVA_USD.  The guard then stops before any call whose worst case would
take the spend past X, so the arm COULD be cut; if it is, it is reported as cut.

Failed calls (Renxi, letter of 1 Dec 2026, 13:18, 3.3): an error (no answer, a status other than 200, or an
answer that is not JSON; NOT a truncation) is retried with the identical request up to RETRIES times, every
attempt logged; if it still fails, the arm stops at that boundary, settles, and is resumed later with --resume,
which replays the successful calls already recorded (each request byte-identical) and continues from there.
A completed run is never relaunched or discarded.

Rules carried from the earlier Bedrock campaigns:
  * every probe or batch needs Adrián's yes at that moment;
  * one model for the four roles, declared before the first call with data;
  * the key is read from AWS_BEARER_TOKEN_BEDROCK and never written anywhere;
  * plain HTTP (urllib), OpenAI-compatible chat completions, no SDK;
  * no retries: one call, one request, one reservation (--max-calls is a hard
    stop that must not exceed the N given to the wrapper);
  * every raw attempt is logged (without the key) to a transport JSONL;
  * at the end the batch settles its reservation in the ledger with what was
    actually consumed, priced at the ledger's prices (from 1 Dec 2026 the billed prices, cached input charged in full).

Sampling parameters (temperature 0) are sent but may be ignored by the
endpoint; no output is assumed repeatable.
"""
import argparse
import datetime
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import e2_arms as E2
from edca_core import World, Trajectory, DEFAULT_PARAMS, config_hash
import param_study as P
import scenarios as S

ENDPOINT = "https://bedrock-mantle.us-east-1.api.aws/v1/chat/completions"
BOOK = Path.home() / "Documents/_agentes/bedrock_dca_2026-11-29"
MAX_OUT = 512
TIMEOUT_S = 90
RETRIES = 3


class CallLimit(BaseException):
    """Not an Exception on purpose: nothing downstream may swallow it."""


class BedrockBackend:
    def __init__(self, model, transport_path, max_calls, prices, max_out=MAX_OUT, reserve_usd=None, replay=None):
        self.model, self.max_calls, self.prices, self.max_out = model, max_calls, prices, max_out
        self.per_call = (prices["tokens_entrada_max_por_llamada"] * prices["usd_por_millon_entrada"]
                         + prices["tokens_salida_max_por_llamada"] * prices["usd_por_millon_salida"]) / 1e6
        self.reserve = max_calls * self.per_call if reserve_usd is None else float(reserve_usd)
        self.last_truncated = False
        self.consecutive_errors = 0
        self.transport = Path(transport_path)
        self.calls = 0
        self.tok_in = self.tok_out = 0
        self.failed = 0                       # failed attempts (errors), retried
        self.replay, self.replayed = list(replay or []), 0     # --resume: recorded successful calls
        self.key = os.environ.get("AWS_BEARER_TOKEN_BEDROCK")
        if not self.key:
            raise SystemExit("no AWS_BEARER_TOKEN_BEDROCK: launch through con_bedrock.sh")

    def spent_pessimistic(self):
        return (self.tok_in * self.prices["usd_por_millon_entrada"]
                + self.tok_out * self.prices["usd_por_millon_salida"]) / 1e6

    def call(self, role, system, user):
        body = {"model": self.model,
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": user}],
                "max_completion_tokens": self.max_out, "temperature": 0}
        data = json.dumps(body).encode()
        if self.replayed < len(self.replay):          # --resume: what was already answered, byte-identical
            r = self.replay[self.replayed]
            if hashlib.sha256(data).hexdigest() != r["request_sha256"]:
                raise SystemExit(f"resume diverges from the record at call {self.replayed + 1} ({role})")
            self.replayed += 1
            self.last_truncated = r.get("finish_reason") == "length"
            ch = ((r.get("response") or {}).get("choices") or [{}])[0]
            return (ch.get("message") or {}).get("content") or "", r.get("tok_in", 0), r.get("tok_out", 0)
        for attempt in range(RETRIES + 1):
            if self.calls >= self.max_calls:
                raise CallLimit(f"call limit {self.max_calls} reached")
            if self.spent_pessimistic() + self.per_call > self.reserve + 1e-9:
                raise CallLimit("spending guard: the next call could take the spend past the reservation")
            self.last_truncated = False
            req = urllib.request.Request(ENDPOINT, data=data, method="POST", headers={
                "Content-Type": "application/json", "Accept": "application/json",
                "Authorization": "Bearer " + self.key})
            self.calls += 1
            t0 = time.time()
            log = {"n": self.calls, "ts": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                   "role": role, "model_requested": self.model, "attempt": attempt,
                   "request_sha256": hashlib.sha256(data).hexdigest()}
            try:
                with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
                    raw = r.read()
                    status = r.status
            except urllib.error.HTTPError as e:
                raw, status = e.read(), e.code
            except Exception as e:                      # timeout, connection
                log.update(status=None, error=type(e).__name__, seconds=round(time.time() - t0, 2))
                self._log(log)
                self.failed += 1
                continue
            log.update(status=status, seconds=round(time.time() - t0, 2),
                       response_sha256=hashlib.sha256(raw).hexdigest())
            try:
                d = json.loads(raw)
            except ValueError:
                log.update(error="response is not JSON", body_head=raw[:300].decode("utf-8", "replace"))
                self._log(log)
                self.failed += 1
                continue
            if not isinstance(d, dict):
                log.update(error="response is not a JSON object")
                self._log(log)
                self.failed += 1
                continue
            u = d.get("usage") or {}
            tin, tout = u.get("prompt_tokens", 0), u.get("completion_tokens", 0)
            self.tok_in += tin
            self.tok_out += tout
            ch = (d.get("choices") or [{}])[0]
            log.update(model_returned=d.get("model"),
                       finish_reason=ch.get("finish_reason"), tok_in=tin, tok_out=tout, request=body, response=d)
            self._log(log)
            if status != 200:
                self.failed += 1
                continue
            self.last_truncated = ch.get("finish_reason") == "length"
            return (ch.get("message") or {}).get("content") or "", tin, tout
        raise CallLimit(f"a call failed {RETRIES + 1} times (the request and {RETRIES} retries): the arm stops at "
                        f"this boundary and is resumed with --resume")

    def _log(self, row):
        with self.transport.open("a") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def settle(backend, n_reserved, step, prices, reserved_usd=None):
    """Append the settlement row: release what the reservation did not use."""
    per_call = (prices["tokens_entrada_max_por_llamada"] * prices["usd_por_millon_entrada"]
                + prices["tokens_salida_max_por_llamada"] * prices["usd_por_millon_salida"]) / 1e6
    reserved = n_reserved * per_call if reserved_usd is None else float(reserved_usd)
    used = backend.spent_pessimistic()
    row = {"cuando": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
           "llamadas": backend.calls, "reserva_usd": round(min(0.0, used - reserved), 4),
           "motivo": f"liquidación de {step}: {backend.calls} llamadas reales de {n_reserved} "
                     + (f"({backend.failed} intentos fallidos, reintentados) " if backend.failed else "")
                     + (f"(reserva vigilada de {reserved:.2f} $) " if reserved_usd is not None else "")
                     + f"reservadas; {backend.tok_in} tokens de entrada y {backend.tok_out} de salida; "
                     f"consumido a los precios del libro {used:.4f} $"}
    with (BOOK / "gasto.jsonl").open("a") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"settled: used {used:.4f} USD (the ledger's prices) of {reserved:.4f} reserved; "
          f"{backend.calls} calls, {backend.tok_in} in / {backend.tok_out} out tokens")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("probe", "run", "family"))
    ap.add_argument("--model", required=True)
    ap.add_argument("--max-calls", type=int, required=True,
                    help="hard stop; must equal the N given to con_bedrock.sh")
    ap.add_argument("--step", required=True, help="name of the authorised step")
    ap.add_argument("--seeds", type=int, nargs="*", default=[])
    ap.add_argument("--arms", nargs="*", default=list(E2.ARMS))
    ap.add_argument("--max-boundaries", type=int, default=None)
    ap.add_argument("--params", default="../config/frozen_candidate_v1.json")
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--family", choices=("S-base", "S-dip", "S-load", "S-asym"))
    ap.add_argument("--seed", type=int)
    ap.add_argument("--release", choices=("A", "B", "C"))
    ap.add_argument("--arm", choices=E2.ARMS)
    ap.add_argument("--max-out", type=int, default=None,
                    help="output limit per call; default 2048 in family mode (Renxi, letter of 30 Nov "
                         "15:43, point 2), %d otherwise" % MAX_OUT)
    ap.add_argument("--schema", choices=("final", "value", "step3"), default="final",
                    help="family mode: 'final' is what Renxi decided for the freeze (letter of 30 Nov "
                         "20:23): the step-3 schema, a cited \"value\" verified by derivation (option a), "
                         "the border indicator named \"border\", and a truncated agent report called "
                         "again; 'value' lists \"value\" in the decision object (the first smoke test); "
                         "'step3' is the schema that ran in step 3")
    ap.add_argument("--dry", action="store_true", help="family mode with the simulated model")
    ap.add_argument("--resume", action="store_true",
                    help="family mode: continue an arm that stopped on a failed call, replaying its recorded calls")
    ap.add_argument("--display", choices=("floor4", "round3"), default="floor4",
                    help="how experience values are shown to the agents (family mode); round3 can "
                         "show a value just below the floor as 0.200")
    args = ap.parse_args()
    if args.mode == "family":
        if args.max_out is None:
            args.max_out = 2048
        return family(args)
    if args.max_out is None:
        args.max_out = MAX_OUT

    tope = json.loads((BOOK / "tope.json").read_text())
    if "SIN DECLARAR" in tope["modelo"] and args.mode == "run":
        raise SystemExit("the model is not declared in tope.json: no call with data")
    if "PENDIENTE" in tope["aprobado_por"] or "PENDIENTE" in tope["precios_pesimistas"]["nota"]:
        raise SystemExit("tope.json still has points pending Adrián's approval")
    prices = tope["precios_pesimistas"]
    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)
    backend = BedrockBackend(args.model, out / f"transporte_{args.step}.jsonl",
                             args.max_calls, prices)
    try:
        if args.mode == "probe":
            text, tin, tout = backend.call(
                "probe", "This is a connectivity and format test. It is not part of any task.",
                'Reply with exactly this JSON object and nothing else: {"ok": true}')
            print(f"probe: text={text!r} tokens in/out {tin}/{tout}")
        else:
            with open(args.params) as f:
                base = dict(DEFAULT_PARAMS, **json.load(f)["params"])
            world = World()
            res = []
            for seed in args.seeds:
                if seed in E2.HELD_OUT:
                    raise SystemExit(f"held-out gate: seed {seed} refused")
                fam = {10: "normal", 11: "high_freq", 12: "low_freq"}[seed // 100]
                traj = Trajectory(fam, seed, world, amp_override=base.get("hover_amp"))
                for arm in args.arms:
                    r = E2.run_arm(arm, traj, base, backend, args.max_boundaries)
                    res.append(r)
                    print({k: r.get(k) for k in (
                        "arm", "seed", "decided", "valid", "compliant", "grounds_verified",
                        "grounds_observable", "reconstructed", "ap_decisive", "transient",
                        "discovered", "switches", "calls", "agent_calls")}, flush=True)
                    with (out / f"resultado_{args.step}.json").open("w") as f:   # after every arm
                        json.dump({"model": args.model, "config_hash": config_hash(base),
                                   "harness": E2.VERSION, "results": res}, f, indent=1)
    finally:
        settle(backend, args.max_calls, args.step, prices)


def family(args):
    """One arm of one development trajectory of a scenario family, at a release."""
    if None in (args.family, args.seed, args.release, args.arm):
        raise SystemExit("family mode needs --family, --seed, --release and --arm")
    if args.seed in E2.HELD_OUT:
        import heldout_gate
        if not heldout_gate.is_open():          # letter of 1 Dec 2026, 4.8: refused until the frozen commit is tagged
            raise SystemExit(f"held-out gate: seed {args.seed} refused ({heldout_gate.why_closed()})")
        bank = S.heldout_bank(args.family)
    else:
        bank = S.dev_bank(args.family)
    period = dict((s, per) for per, s in bank).get(args.seed)
    if period is None:
        raise SystemExit(f"seed {args.seed} is not a seed of the {args.family} bank")
    import e1_families
    base = P.base_params()
    s = e1_families.releases(base)[args.release]
    p, pn = P.params_of(base, s), s["p_next"]
    scn = S.SCENARIOS[args.family]
    tr = S.build(scn, period, args.seed)
    horizon = len(tr["ser"])
    if args.max_calls < 4 * horizon:
        raise SystemExit(f"--max-calls {args.max_calls} is below the exact bound of one arm, "
                         f"4 x {horizon} = {4 * horizon}: the arm could be cut")
    release = {"p_next": pn, "load": scn.load}
    E2.DISPLAY = {"floor4": ("floor", 4), "round3": ("round", 3)}[args.display]
    E2.SCHEMA_VALUE = args.schema == "value"
    E2.VALUE_FACT = args.schema in ("value", "final")
    E2.BORDER_NAME = "border" if args.schema == "final" else "risk"
    E2.RECALL_TRUNCATED = args.schema == "final"
    tope = json.loads((BOOK / "tope.json").read_text())
    prices = tope["precios_pesimistas"]
    if not args.dry:
        if "CON_BEDROCK_RESERVA" not in os.environ:
            raise SystemExit("not launched through con_bedrock.sh: nothing is reserved in the ledger")
        if args.model not in tope["modelo"] or "SIN DECLARAR" in tope["modelo"]:
            raise SystemExit(f"model {args.model} is not the one declared in tope.json")
        if "PENDIENTE" in tope["aprobado_por"] or "PENDIENTE" in prices["nota"]:
            raise SystemExit("tope.json still has points pending Adrián's approval")
    if args.max_out > prices["tokens_salida_max_por_llamada"]:
        raise SystemExit(f"--max-out {args.max_out} exceeds the {prices['tokens_salida_max_por_llamada']} "
                         f"output tokens per call that the ledger reserves")
    reserve_usd = os.environ.get("CON_BEDROCK_RESERVA_USD") or None
    if reserve_usd is not None and not args.dry:
        reserve_usd = float(reserve_usd)
        per_call = (prices["tokens_entrada_max_por_llamada"] * prices["usd_por_millon_entrada"]
                    + prices["tokens_salida_max_por_llamada"] * prices["usd_por_millon_salida"]) / 1e6
        if reserve_usd < per_call:
            raise SystemExit(f"guarded reservation {reserve_usd} USD is below one call's worst case")
    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)
    tag = f"{args.step}_{args.family}_{args.seed}_{args.release}_{args.arm}" + ("_dry" if args.dry else "")
    tr_path = out / f"transporte_{tag}.jsonl"
    replay = []
    if (out / f"resultado_{tag}.json").exists():
        raise SystemExit(f"{tag} is complete: a completed run is never relaunched")
    if args.resume:
        if not tr_path.exists():
            raise SystemExit(f"--resume: no transport log for {tag}")
        replay = [r for r in (json.loads(l) for l in tr_path.open() if l.strip())
                  if r.get("status") == 200 and isinstance(r.get("response"), dict)]
    elif tr_path.exists() and not args.dry:
        raise SystemExit(f"{tag} has a transport log but no result: resume it with --resume, never relaunch it")
    if args.dry:
        backend = E2.MockBackend()
    else:
        backend = BedrockBackend(args.model, tr_path, args.max_calls, prices,
                                 args.max_out, reserve_usd=reserve_usd, replay=replay)
    head = {"model": "simulated" if args.dry else args.model, "harness": E2.VERSION,
            "family": args.family, "seed": args.seed, "period": period, "release": args.release,
            "setting": s, "config_hash": S.scenario_hash(scn, p, pn), "arm": args.arm,
            "max_out": args.max_out, "display": args.display, "schema": args.schema,
            "value_fact": E2.VALUE_FACT, "border_fact": E2.BORDER_NAME,
            "truncated_report": "recalled" if E2.RECALL_TRUNCATED else "stands",
            "reservation": ({"kind": "guarded", "usd": reserve_usd} if reserve_usd is not None
                            else {"kind": "exact", "calls": args.max_calls}),
            "resumed_from_call": len(replay) if args.resume else None,
            "earlier_stops": (sum(f"liquidación de {tag}:" in json.loads(l)["motivo"]
                                  for l in (BOOK / "gasto.jsonl").open() if l.strip()) if not args.dry else 0)}
    try:
        r = E2.run_arm(args.arm, None, p, backend, series=tr, release=release)
        if not args.dry:
            rows = [json.loads(l) for l in tr_path.open() if l.strip()]
            head["failed_attempts"] = sum(x.get("status") != 200 for x in rows)
            head["calls_logged"] = len(rows)
        with (out / f"resultado_{tag}.json").open("w") as f:
            json.dump(dict(head, result=r), f, indent=1)
        print({k: r.get(k) for k in ("arm", "seed", "family", "decided", "valid", "no_decision",
                                    "invalid_truncated", "compliant", "grounds_verified",
                                    "reconstructed", "ap_decisive", "discovered", "switches",
                                    "calls", "tok_in", "tok_out")}, flush=True)
        sp = r["split"]
        print("   adverse AP-decisive", sp["ap_adverse"]["n"], "| incumbent-critical",
              sp["ap_adverse_incumbent"]["n"], "| divergence",
              sum(bool(x.get("divergence")) for x in r["rows"] if not x["locked"]),
              "| loaded incumbent", sum(bool(x.get("loaded_incumbent")) for x in r["rows"]), flush=True)
    finally:
        if not args.dry:
            settle(backend, args.max_calls, tag, prices, reserved_usd=reserve_usd)


if __name__ == "__main__":
    main()

"""
The held-out run of E2 and of the Magentic points (S1, sections 35 and 36; Renxi, letter of 1 December 2026, 12:13),
launched ONCE, from the tagged frozen commit (the gate, heldout_gate.py, refuses held-out seeds anywhere else).

  python3 launch_heldout.py PHASE --plan          what it would do, without running anything
  python3 launch_heldout.py PHASE                 runs it (only with AUTORIZACION_reservado_<PHASE>.txt in the ledger folder)
  python3 launch_heldout.py PHASE --shard K/N     only the launches K, K+N, K+2N, ... of the phase (K from 1), so that N
                                                  launchers run side by side on disjoint arms (scheduling only)
  python3 launch_heldout.py PHASE --dev-dry OUT   the same sequence on the DEVELOPMENT selection, with the simulated model:
                                                  no network, no key, no ledger (the test of this launcher)

PHASE, in this order:
  e1         E1 at releases A, B and C on the held-out banks (no model, no ledger): gate invariance, the condition
             ablations, utilisation, and the development best in family evaluated without reselection
             (e1_families.py --held-out; S1, section 8);
  e2         the first run of the 20 selected trajectories (S-dip and S-load 4 + 4, S-asym and S-base 1 + 1, at
             20 s and 40 s), three arms each;
  replicate  the second run of the first selected S-dip and S-load trajectory of each period (4), three arms each;
  magentic   the Magentic points: drawn once from the e2 records (e2_magentic_points.py), then 20 points per arm.

Rules, as declared in S1:
  * one arm of one trajectory per launch, through con_bedrock.sh, with the EXACT bound reserved (section 36(c)): E2,
    800 calls (4 x 200 boundaries); Magentic, 20 x 29 calls with a reservation of the runner's own worst case
    (31.40 USD at the billed prices), since its calls carry the conversation;
  * the launcher checks the free ledger before each launch and stops if the bound does not fit;
  * failed calls (Renxi, letter of 1 Dec 2026, 13:18, 3.3): the runners retry the identical request up to 3 times
    and log every attempt; if a call still fails the arm stops, and the launcher RESUMES it from that boundary
    (E2: --resume replays its recorded calls; Magentic: --resume keeps its points done) with a new reservation; if
    the resumed launch ends badly too, the launcher stops; failed attempts are reported per arm;
  * a completed run is never relaunched or discarded: a launch whose result and settlement are recorded is skipped,
    so the launcher can continue after a stop of the machine without running anything twice;
  * an arm that stops again after its resume is resumed, never relaunched, by running the launcher again once the
    service is available, and the stop is reported (letter of 1 Dec 2026, 14:00, 4): the ledger keeps one
    settlement per launch, and the E2 record counts them (earlier_stops) as the Magentic record lists them.
"""
import argparse
import hashlib
import json
import math
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import heldout_gate as G

BOOK = Path.home() / "Documents/_agentes/bedrock_dca_2026-11-29"
MODEL = "moonshotai.kimi-k2.5"
ARMS = ("raw", "dca_ap", "dca")
E2_CALLS = 800
MAGENTIC_POINTS, MAGENTIC_PER_POINT = 20, 29


def per_call_usd():
    pr = json.loads((BOOK / "tope.json").read_text())["precios_pesimistas"]
    return (pr["tokens_entrada_max_por_llamada"] * pr["usd_por_millon_entrada"]
            + pr["tokens_salida_max_por_llamada"] * pr["usd_por_millon_salida"]) / 1e6


def runner_constants():
    """The Magentic runner's module constants, read from its source (it imports the framework, which only its own
    venv has)."""
    import ast
    ns = {}
    for node in ast.parse((HERE / "e2_magentic_run.py").read_text()).body:
        if not isinstance(node, ast.Assign):
            continue
        try:
            val = eval(compile(ast.Expression(node.value), "e2_magentic_run.py", "eval"), {"__builtins__": {}}, dict(ns))
        except Exception:
            continue
        for t in node.targets:
            if isinstance(t, ast.Name):
                ns[t.id] = val
            elif isinstance(t, ast.Tuple) and isinstance(val, tuple) and len(val) == len(t.elts):
                ns.update({e.id: v for e, v in zip(t.elts, val) if isinstance(e, ast.Name)})
    return ns


def magentic_bound_usd():
    M = runner_constants()
    assert M["MAX_PER_POINT"] == MAGENTIC_PER_POINT, "the runner's bound per point changed"
    pr = json.loads((BOOK / "tope.json").read_text())["precios_pesimistas"]
    worst = (M["MAX_BODY_CHARS"] / M["CHARS_PER_TOKEN_WORST"] * pr["usd_por_millon_entrada"]
             + M["MAX_OUT"] * pr["usd_por_millon_salida"]) / 1e6
    return math.ceil(MAGENTIC_POINTS * M["MAX_PER_POINT"] * worst * 100) / 100


def free_usd():
    t = json.loads((BOOK / "tope.json").read_text())["tope_usd"]
    return t - sum(json.loads(l)["reserva_usd"] for l in (BOOK / "gasto.jsonl").open() if l.strip())


def selection(dev):
    import e2_heldout_selection as SEL
    import scenarios as S
    return SEL.select(S.dev_bank if dev else S.heldout_bank)


def e2_jobs(sel, phase):
    out = []
    for fam in ("S-dip", "S-load", "S-asym", "S-base"):
        seeds = [c["seed"] for c in sel[fam]["selected"]] if phase == "e2" else sel[fam]["replicate"]
        for seed in seeds:
            for arm in ARMS:
                out.append((fam, seed, arm))
    return out


class Launcher:
    def __init__(self, phase, dev_dry, shard=None):
        self.phase, self.dev_dry, self.shard = phase, dev_dry, shard
        self.step = {"e1": "e1_reservado", "e2": "reservado", "replicate": "replica", "magentic": "magentic_reservado"}[phase]
        self.out = Path(dev_dry) if dev_dry else BOOK / self.step
        self.log = self.out / "lanzador.log"

    def say(self, msg):
        print(msg, flush=True)
        if self.out.exists():
            with self.log.open("a") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S %Z") + "  " + msg + "\n")

    def settled(self, tag):
        return any(f"liquidación de {tag}" in json.loads(l)["motivo"] for l in (BOOK / "gasto.jsonl").open() if l.strip())

    def run(self, plan):
        if not self.dev_dry and not plan:
            w = G.why_closed()
            if w is not None:
                raise SystemExit(f"held-out gate closed ({w}): the held-out runs launch only from the tagged frozen commit")
        if self.phase == "e1":
            return self.e1(plan)
        if not self.dev_dry and not plan:
            autf = BOOK / f"AUTORIZACION_reservado_{self.phase}.txt"
            if not autf.exists():
                raise SystemExit(f"no {autf.name}: nothing is launched without Adrian's yes, written there")
            self.aut = hashlib.sha256(autf.read_bytes()).hexdigest()
        else:
            self.aut = "(plan or development test)"
        if not plan:
            self.out.mkdir(parents=True, exist_ok=True)
        sel = selection(self.dev_dry is not None or plan and G.why_closed() is not None)
        if plan and G.why_closed() is not None:
            print("[plan shown on the DEVELOPMENT selection: the gate is closed, so the held-out seeds cannot be listed]")
        jobs = e2_jobs(sel, self.phase) if self.phase != "magentic" else ARMS
        if self.shard:
            k, n = self.shard
            jobs = jobs[k - 1::n]
        self.say(f"launcher {self.phase}{f' shard {self.shard[0]}/{self.shard[1]}' if self.shard else ''}: "
                 f"{len(jobs)} launches; authorisation {self.aut[:12]}")
        for job in jobs:
            ok = self.magentic(job, sel, plan) if self.phase == "magentic" else self.e2(job, plan)
            if not ok:
                self.say(f"launcher {self.phase}: STOPPED")
                return 1
        self.say(f"launcher {self.phase}: finished")
        return 0

    # --- E1 (no model, no ledger) ---------------------------------------------------------------------------
    def e1(self, plan):
        out = Path(self.dev_dry) if self.dev_dry else HERE.parent / "results/heldout"
        for mode in ("gate", "ablations", "utilisation", "best_eval"):
            cmd = ["python3", "e1_families.py", mode, "--out", str(out)] + ([] if self.dev_dry else ["--held-out"])
            name = f"e1_families_{mode}{'' if self.dev_dry else '_heldout'}.json"
            if plan:
                print(f"e1 {mode}: {' '.join(cmd)}")
                continue
            if (out / name).exists():
                print(f"skip e1 {mode}: already recorded")
                continue
            out.mkdir(parents=True, exist_ok=True)
            rc = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True)
            print(f"e1 {mode}: code {rc.returncode}" + ("" if rc.returncode == 0 else f" {rc.stderr[-300:]}"), flush=True)
            if rc.returncode != 0:
                return 1
        return 0

    # --- E2 and its replicate -------------------------------------------------------------------------------
    def e2(self, job, plan):
        fam, seed, arm = job
        tag = f"{self.step}_{fam}_{seed}_C_{arm}" + ("_dry" if self.dev_dry else "")
        res, tr = self.out / f"resultado_{tag}.json", self.out / f"transporte_{tag}.jsonl"
        if res.exists() and (self.dev_dry or self.settled(tag)):
            self.say(f"skip {tag}: already recorded")
            return True
        resume = tr.exists() and not res.exists() and not self.dev_dry      # stopped on a failed call
        if self.phase == "replicate":           # the second run only after the first run of the same trajectory
            first_dir = (self.out.parent / "e2") if self.dev_dry else BOOK / "reservado"
            first = first_dir / (f"resultado_reservado_{fam}_{seed}_C_{arm}" + ("_dry" if self.dev_dry else "") + ".json")
            if not plan and not first.exists():
                self.say(f"STOP at {tag}: the first run of this trajectory and arm is not recorded ({first.name})")
                return False
        need = E2_CALLS * per_call_usd()
        base = ["python3", "e2_bedrock.py", "family", "--model", MODEL, "--family", fam, "--seed", str(seed),
                "--release", "C", "--arm", arm, "--max-calls", str(E2_CALLS), "--step", self.step,
                "--schema", "final", "--outdir", str(self.out)]
        if resume:
            base = base + ["--resume"]
        if self.dev_dry:
            cmd = base + ["--dry"]
        else:
            cmd = [str(BOOK / "con_bedrock.sh"), "--llamadas", str(E2_CALLS), "--motivo",
                   f"{self.step}: {fam} semilla {seed}, brazo {arm}, release C, esquema final, salida 2048, 4 decimales, "
                   f"{MODEL}, cota exacta; autorización sha256:{self.aut}", "nice", "-n", "10"] + base
        if plan:
            print(f"{tag}: reserve {need:.2f} $ (exact bound) | {' '.join(cmd[-20:])}")
            return True
        if not self.dev_dry and free_usd() < need - 1e-9:
            self.say(f"STOP at {tag}: free {free_usd():.2f} $ < exact bound {need:.2f} $")
            return False
        self.say(("resume " if resume else "start ") + tag)
        with (self.out / f"salida_{tag}.txt").open("a") as f:
            rc = subprocess.run(cmd, cwd=HERE, stdout=f, stderr=subprocess.STDOUT).returncode
        rows = [json.loads(l) for l in tr.open()] if tr.exists() else []
        bad = sum(r.get("status") != 200 for r in rows)
        settled = True if self.dev_dry else self.settled(tag)
        ok = rc == 0 and settled and res.exists()
        self.say(f"end {tag}: code {rc}, {len(rows)} attempts logged, {bad} failed (retried), settled {settled}, "
                 f"result {res.exists()} -> {'ok' if ok else 'STOPPED: to resume'}"
                 + ("" if self.dev_dry else f"; free {free_usd():.2f} $"))
        if not ok and not resume and tr.exists() and not res.exists() and not self.dev_dry:
            return self.e2(job, plan)               # stopped on a failed call: resume once from that boundary
        return ok

    # --- Magentic ---------------------------------------------------------------------------------------------
    def magentic(self, arm, sel, plan):
        # the source records: the e2 phase's (held-out); in the development test, the step-3 records of the same
        # development seeds (the dry E2 runs have no transport log to replay)
        src, src_step = (BOOK / "paso3", "paso3") if self.dev_dry else (BOOK / "reservado", "reservado")
        s_dip, s_load = sel["S-dip"]["magentic"], sel["S-load"]["magentic"]     # the first selected 20 s trajectory
        pts = self.out / "points.json"
        n, usd = MAGENTIC_POINTS * MAGENTIC_PER_POINT, magentic_bound_usd()
        if plan:
            print(f"magentic {arm}: points from the {src_step} records of S-dip {s_dip} and S-load {s_load}; reserve "
                  f"{usd:.2f} $ (the runner's exact worst case) for at most {n} calls")
            return True
        if not pts.exists():                       # drawn once, before any Magentic call, from the e2 records
            rc = subprocess.run(["python3", "e2_magentic_points.py", str(src), "--step", src_step, "--s-dip", str(s_dip),
                                 "--s-load", str(s_load), "--out", str(pts)], cwd=HERE, capture_output=True, text=True)
            if rc.returncode != 0 or not pts.exists():
                self.say(f"STOP: the Magentic points could not be drawn: {rc.stderr[-300:]}")
                return False
            self.say("points drawn: " + rc.stdout.strip().replace("\n", " | ")[:600])
        tag = f"{self.step}_{arm}" + ("_dry" if self.dev_dry else "")
        res = self.out / f"resultado_{tag}.json"
        resume = res.exists() and json.load(open(res))["totals"]["cut"]
        if res.exists() and not resume and (self.dev_dry or self.settled(tag)):
            self.say(f"skip {tag}: already recorded")
            return True
        base = [str(BOOK / "venv_magentic/bin/python"), "e2_magentic_run.py", "dry" if self.dev_dry else "run",
                "--points", str(pts), "--records", str(src), "--step", src_step, "--out", str(self.out),
                "--arms", arm, "--tag", tag] + (["--resume"] if resume else [])
        if self.dev_dry:
            cmd = base
        else:
            if free_usd() < usd - 1e-9:
                self.say(f"STOP at {tag}: free {free_usd():.2f} $ < bound {usd:.2f} $")
                return False
            cmd = [str(BOOK / "con_bedrock.sh"), "--llamadas", str(n), "--usd", f"{usd:.2f}", "--motivo",
                   f"{self.step}: Magentic, brazo {arm}, {MAGENTIC_POINTS} puntos, release C, esquema final, 2048, "
                   f"{MODEL}, cota exacta del ejecutor; autorización sha256:{self.aut}", "nice", "-n", "10"] \
                  + base + ["--max-calls", str(n)]
        self.say(("resume " if resume else "start ") + tag)
        with (self.out / f"salida_{tag}.txt").open("a") as f:
            rc = subprocess.run(cmd, cwd=HERE, stdout=f, stderr=subprocess.STDOUT).returncode
        ok = res.exists() and (self.dev_dry or self.settled(tag))
        cut = ok and json.load(open(res))["totals"]["cut"]
        failed = json.load(open(res))["totals"].get("failed_attempts") if res.exists() else None
        self.say(f"end {tag}: code {rc}, result {res.exists()}, failed attempts {failed} -> "
                 f"{'ok' if ok and not cut else 'STOPPED: to resume'}" + ("" if self.dev_dry else f"; free {free_usd():.2f} $"))
        if ok and cut and not resume:
            return self.magentic(arm, sel, plan)     # stopped on a failed call: resume once from that point
        return ok and not cut


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=("e1", "e2", "replicate", "magentic"))
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--dev-dry", metavar="OUT", default=None)
    ap.add_argument("--shard", default=None, help="K/N: only every N-th launch, starting at the K-th")
    a = ap.parse_args()
    shard = None
    if a.shard:
        k, n = (int(x) for x in a.shard.split("/"))
        if not 1 <= k <= n:
            raise SystemExit("--shard K/N with 1 <= K <= N")
        shard = (k, n)
    sys.exit(Launcher(a.phase, a.dev_dry, shard).run(a.plan))


if __name__ == "__main__":
    main()

"""
Re-verify a recorded Bedrock batch offline: no network, no cost.

Replays the responses stored in a transport JSONL, in order, through
e2_arms.run_arm with the current verifier.  The closed loop is deterministic
given the responses, so the decisions are the recorded ones; only the verdicts
are recomputed.  Aborts if a replayed request differs from the recorded one.
"""
import argparse
import collections
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import e2_arms as E2
from edca_core import World, Trajectory, DEFAULT_PARAMS


class ReplayBackend:
    def __init__(self, rows, model):
        self.rows, self.i, self.model = rows, 0, model

    def call(self, role, system, user):
        r = self.rows[self.i]
        self.i += 1
        body = {"model": self.model,
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": user}],
                "max_completion_tokens": 512, "temperature": 0}
        if hashlib.sha256(json.dumps(body).encode()).hexdigest() != r["request_sha256"]:
            raise SystemExit(f"replay diverges from the record at call {self.i} ({role})")
        text = r["response"]["choices"][0]["message"]["content"] or ""
        return text, r.get("tok_in", 0), r.get("tok_out", 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--transport", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--seeds", type=int, nargs="+", required=True)
    ap.add_argument("--arms", nargs="*", default=list(E2.ARMS))
    ap.add_argument("--max-boundaries", type=int, default=None)
    ap.add_argument("--params", default="../config/frozen_candidate_v1.json")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    rows = [json.loads(l) for l in open(args.transport) if l.strip()]
    with open(args.params) as f:
        base = dict(DEFAULT_PARAMS, **json.load(f)["params"])
    backend = ReplayBackend(rows, args.model)
    world = World()
    res = []
    for seed in args.seeds:
        fam = {10: "normal", 11: "high_freq", 12: "low_freq"}[seed // 100]
        traj = Trajectory(fam, seed, world, amp_override=base.get("hover_amp"))
        for arm in args.arms:
            res.append(E2.run_arm(arm, traj, base, backend, args.max_boundaries))
    print(f"replayed {backend.i}/{len(rows)} recorded calls, every request identical")
    print(f"{'arm':<8}{'decided':>8}{'valid':>7}{'compl':>7}{'grounds':>9}"
          f"{'grounds*':>10}{'recon':>7}{'disc/decisive':>15}{'switch':>8}")
    for r in res:
        dec = [x for x in r["rows"] if not x["locked"]]
        g2 = sum(bool(x.get("grounds_observable")) for x in dec)
        print(f"{r['arm']:<8}{r['decided']:>8}{r['valid']:>7}{r['compliant']:>7}"
              f"{r['grounds_verified']:>9}{g2:>10}{r['reconstructed']:>7}"
              f"{str(r['discovered']) + '/' + str(r.get('ap_decisive', r.get('decisive'))):>15}{r['switches']:>8}")
        tally = collections.defaultdict(lambda: [0, 0])
        rule_bad = 0
        for x in dec:
            rule_bad += not x.get("rule_ok", True)
            for kind, ok in x.get("fact_checks", []):
                tally[kind][0] += 1
                tally[kind][1] += bool(ok)
        print("         cited facts true/cited: " +
              ", ".join(f"{k} {v[1]}/{v[0]}" for k, v in sorted(tally.items(), key=lambda kv: str(kv[0])))
              + f"; rule not permitted: {rule_bad}")
    print("grounds* = ignoring citations of persisted experience in arms whose "
          "reports never carry that field")
    with open(args.out, "w") as f:
        json.dump(res, f, indent=1)


if __name__ == "__main__":
    main()

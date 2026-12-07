"""
Is DCA's grounds-verified rate driven by the verifier's strictness?  Three answers from the held-out E2 records,
asked by Renxi on 7 Dec 2026.  No model, no network.  Written after the freeze, outside the tagged commit.

  python3 e2_grounds_sensitivity.py --code CODE --records DIR [--step reservado] [--out FILE]

CODE is section_vi_v4/scripts of a checkout of the tag dca-v2.3-freeze (its held-out gate must be open).  DIR holds
the run's records (resultado_* and transporte_*).

Every arm of every trajectory is replayed offline exactly as e2_reverify_family.py (in the tag) replays it: each
recorded response is fed back through e2_arms.run_arm, every request must be byte-identical to the recorded one
(sha256), the decisions and the verdicts must equal the recorded ones.  During the replay this script only listens:
at each decided boundary it keeps the decision, the declared facts and the reports the verifier received.

1. The declared sensitivity measure (S1, section 3): grounds restricted to observable facts (current experience,
   signal, support status).  It is the verifier's own field `grounds_observable`, computed during the run; this
   script recomputes it in the replay and checks it against the record.  Per arm, pooled and as the mean of the
   per-trajectory rates, and Delta1 = DCA - raw over trajectories with the exact sign-flip test of H1 (one-sided).
2. False citations: for every cited fact that the verifier marked false, the absolute error between the cited value
   and the declared value (the release's function of the data), by fact type, and the share within 0.02, 0.05 and
   0.10.  Support status is pass/fail: it is reported as a count, not an error.
3. Post hoc, descriptive: grounds verified with the tolerance for a cited number set to 0.05 instead of the declared
   0.011 (e2_arms.FACT_TOL), everything else unchanged.
"""
import argparse
import bisect
import copy
import json
import os
import sys
from collections import Counter, defaultdict
from fractions import Fraction
from math import lcm
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--code", required=True)
ap.add_argument("--records", required=True)
ap.add_argument("--step", default="reservado")
ap.add_argument("--out")
ap.add_argument("--tol", type=float, default=0.05)
a = ap.parse_args()
a.records, a.out = str(Path(a.records).resolve()), (str(Path(a.out).resolve()) if a.out else None)
sys.path.insert(0, str(Path(a.code).resolve()))
os.chdir(Path(a.code).resolve())            # the released code reads ../config relative to its own directory
import heldout_gate
assert heldout_gate.is_open(), f"held-out gate: {heldout_gate.why_closed()}"
import e2_arms as A
import e2_reverify_family as RV
import param_study as P
import scenarios as S
import e1_families as F

ARMS = ("raw", "dca_ap", "dca")
D = Path(a.records)
base = P.base_params()
DECLARED_TOL = A.FACT_TOL
BINS = (0.02, 0.05, 0.10)


def sign_flip_exact(d):
    """Exact one-sided sign-flip p: share of the 2^n sign patterns with sum >= observed (as e2_tests_exacto.py)."""
    n = len(d)
    den = lcm(*[x.denominator for x in d]) if d else 1
    v = [int(x * den) for x in d]
    obs, h = sum(v), n // 2

    def sums(w):
        s = [0]
        for x in w:
            s = [y + x for y in s] + [y - x for y in s]
        return s
    left, right = sums(v[:h]), sorted(sums(v[h:]))
    return Fraction(sum(len(right) - bisect.bisect_left(right, obs - L) for L in left), 1 << n)


def num(x):
    if isinstance(x, bool):
        return float(x)
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


heads = {}
for f in sorted(D.glob(f"resultado_{a.step}_*_C_*.json")):
    h = json.load(open(f))
    heads[(h["family"], h["seed"], h["arm"])] = (f, h)
trs = sorted({(fa, se) for fa, se, _ in heads if all((fa, se, x) in heads for x in ARMS)})

per = {}                                   # (family, seed, arm) -> counts
false_cites = {arm: [] for arm in ARMS}    # (fact type, cited, declared, error or None)
cited_all = {arm: Counter() for arm in ARMS}
verify0 = A.verify
for fa, se in trs:
    for arm in ARMS:
        f, head = heads[(fa, se, arm)]
        rows = [json.loads(l) for l in open(str(f).replace("resultado_", "transporte_").replace(".json", ".jsonl"))
                if l.strip()]
        rows = [r for r in rows if r.get("status") == 200]   # a failed attempt was retried with the identical request
        s = F.releases(base)[head["release"]]
        p, pn = P.params_of(base, s), s["p_next"]
        scn = S.SCENARIOS[head["family"]]
        tr = S.build(scn, head["period"], head["seed"])
        A.DISPLAY = {"floor4": ("floor", 4), "round3": ("round", 3)}[head["display"]]
        A.SCHEMA_VALUE = head["schema"] == "value"
        A.BORDER_NAME = head["border_fact"]
        A.RECALL_TRUNCATED = head["truncated_report"] == "recalled"
        A.VALUE_FACT = head["value_fact"]
        seen = []

        def verify(decision, facts, reports):
            v = verify0(decision, facts, reports)
            seen.append((copy.deepcopy(decision), copy.deepcopy(facts), dict(reports)))
            return v
        A.verify = verify
        be = RV.Replay(rows, head["model"], head["max_out"])
        r = A.run_arm(arm, None, p, be, series=tr, release={"p_next": pn, "load": scn.load})
        A.verify = verify0
        rec = head["result"]
        assert be.i == len(rows), f"{f.name}: replayed {be.i} of {len(rows)} calls"
        assert [x.get("decision") for x in r["rows"]] == [x.get("decision") for x in rec["rows"]], f.name
        for k in ("decided", "compliant", "grounds_verified", "grounds_observable", "reconstructed"):
            assert r[k] == rec[k], f"{f.name}: {k} {r[k]} != recorded {rec[k]}"
        dec = [x for x in r["rows"] if not x["locked"]]
        assert len(dec) == len(seen), f.name
        c = Counter(decided=len(dec), grounds=r["grounds_verified"], observable=r["grounds_observable"])
        for row, (decision, facts, reports) in zip(dec, seen):
            # post hoc tolerance: the same verifier, FACT_TOL changed, the truncation rule of run_arm kept
            A.FACT_TOL = a.tol
            v = verify0(decision, facts, reports)
            A.FACT_TOL = DECLARED_TOL
            c["grounds_tol"] += bool(v["grounds_verified"]) and not row.get("truncated")
            if decision is None or row.get("truncated"):
                continue
            cited = [x for x in decision["facts"] if isinstance(x, dict)]
            obs = [x for x in cited if x.get("fact") in A.OBSERVABLE]
            c["valid_decisions"] += 1
            c["no_observable_cited"] += not obs
            c["rule_ok"] += bool(row["rule_ok"])
            bad_kinds = set()
            for x, (kind, ok) in zip(cited, row["fact_checks"]):
                cited_all[arm][kind] += 1
                if ok:
                    continue
                bad_kinds.add(kind)
                dv = A.declared_value(facts, x.get("capability"), kind)
                cv = x.get("value")
                binary = kind in ("support_status", A.BORDER_NAME)
                err = abs(num(cv) - num(dv)) if (not binary and num(cv) is not None and num(dv) is not None
                                                 and not isinstance(dv, str)) else None
                why = (None if err is not None else "binary" if binary else
                       "no declared value" if dv is None else "cited value not a number")
                false_cites[arm].append({"fact": kind, "cited": cv, "declared": dv, "error": err, "why": why,
                                         "capability": x.get("capability")})
            # why a valid decision is not grounds-verified (first reason that applies, in this order)
            if row["grounds_verified"]:
                c["why_verified"] += 1
            elif not row["rule_ok"]:
                c["why_rule"] += 1
            elif bad_kinds & set(A.OBSERVABLE):
                c["why_observable_false"] += 1
            else:
                c["why_only_non_observable_false"] += 1
                if bad_kinds <= {"persisted_experience"}:
                    c["why_only_persisted_false"] += 1
        per[(fa, se, arm)] = c
A.DISPLAY, A.SCHEMA_VALUE, A.BORDER_NAME, A.RECALL_TRUNCATED, A.VALUE_FACT = ("round", 3), False, "risk", False, False

out = {"trajectories": [f"{fa}:{se}" for fa, se in trs], "declared_tolerance": DECLARED_TOL, "post_hoc_tolerance": a.tol,
       "replay": f"{3 * len(trs)} arms replayed, every request byte-identical, decisions and verdicts as recorded"}
L = [f"E2 held-out, {len(trs)} trajectories with all three arms; {out['replay']}.", ""]


def rates(key):
    return {arm: [Fraction(per[(fa, se, arm)][key], per[(fa, se, arm)]["decided"]) for fa, se in trs] for arm in ARMS}


def block(key, label, test):
    rt = rates(key)
    res = {}
    for arm in ARMS:
        tot = sum(per[(fa, se, arm)][key] for fa, se in trs)
        n = sum(per[(fa, se, arm)]["decided"] for fa, se in trs)
        res[arm] = {"pooled": [tot, n, tot / n], "mean_of_trajectories": float(sum(rt[arm]) / len(rt[arm])),
                    "per_trajectory": [float(x) for x in rt[arm]]}
    d = [x - y for x, y in zip(rt["dca"], rt["raw"])]
    res["delta1"] = {"mean": float(sum(d) / len(d)), "signs": [sum(x > 0 for x in d), sum(x == 0 for x in d),
                                                               sum(x < 0 for x in d)]}
    if test:
        pv = sign_flip_exact(d)
        res["delta1"].update(p_one_sided=float(pv), p_fraction=f"{pv.numerator}/{pv.denominator}")
    dap = [x - y for x, y in zip(rt["dca_ap"], rt["raw"])]
    res["dca_ap_minus_raw"] = {"mean": float(sum(dap) / len(dap))}
    L.append(label)
    for arm in ARMS:
        t, n, q = res[arm]["pooled"]
        L.append(f"  {arm:<7} pooled {t}/{n} = {q:.4f}; mean of trajectory rates {res[arm]['mean_of_trajectories']:.4f}")
    x = res["delta1"]
    L.append(f"  Delta1 (DCA - raw) mean {x['mean']:+.4f} over {len(d)} trajectories ({x['signs'][0]} +, "
             f"{x['signs'][1]} 0, {x['signs'][2]} -)" + (f"; exact one-sided sign-flip p {x['p_one_sided']:.3g} "
                                                         f"(= {x['p_fraction']})" if test else "")
             + f"; DCA-AP - raw {res['dca_ap_minus_raw']['mean']:+.4f}")
    return res


out["grounds_verified_declared"] = block("grounds", "1a. Grounds verified, as declared (tolerance 0.011, all cited facts):", True)
out["grounds_observable"] = block("observable", "1b. Sensitivity measure, S1 section 3: grounds restricted to observable facts "
                                  "(current experience, signal, support status):", True)
L.append("  Decisions citing no observable fact (they count as not verified under 1b):")
for arm in ARMS:
    v = sum(per[(fa, se, arm)]["valid_decisions"] for fa, se in trs)
    z = sum(per[(fa, se, arm)]["no_observable_cited"] for fa, se in trs)
    L.append(f"    {arm:<7} {z} of {v} valid decisions")
    out["grounds_observable"][arm]["no_observable_cited"] = [z, v]
L.append("  Why a valid decision is not grounds-verified (declared tolerance; first reason that applies):")
out["why_not_verified"] = {}
for arm in ARMS:
    g = lambda k: sum(per[(fa, se, arm)][k] for fa, se in trs)
    v = g("valid_decisions")
    w = {k: g(k) for k in ("why_verified", "why_rule", "why_observable_false", "why_only_non_observable_false",
                           "why_only_persisted_false")}
    out["why_not_verified"][arm] = dict(w, valid=v)
    L.append(f"    {arm:<7} of {v} valid decisions: verified {w['why_verified']}; cited rule does not permit the decision "
             f"{w['why_rule']}; an observable fact false {w['why_observable_false']}; only non-observable facts false "
             f"{w['why_only_non_observable_false']} (of which only persisted experience {w['why_only_persisted_false']})")
L.append("")

L.append("2. False citations: absolute error against the declared value, by fact type "
         "(share within 0.02 / 0.05 / 0.10; every false number is beyond 0.011 by construction)")
out["false_citations"] = {}
for arm in ARMS:
    fc = false_cites[arm]
    tot_cited = sum(cited_all[arm].values())
    L.append(f"  {arm}: {len(fc)} false of {tot_cited} cited facts")
    by = defaultdict(list)
    for x in fc:
        by[x["fact"]].append(x)
    out["false_citations"][arm] = {"false": len(fc), "cited": tot_cited, "by_fact": {}}
    for kind in sorted(by, key=lambda k: -len(by[k])):
        xs = by[kind]
        errs = sorted(x["error"] for x in xs if x["error"] is not None)
        entry = {"false": len(xs), "cited": cited_all[arm][kind]}
        rest = Counter(("not a declared fact" if x["declared"] is None and kind not in A.OBSERVABLE + (
                            "persisted_experience", "windowed_experience", "value", "age", A.BORDER_NAME)
                        else f"cited {x['cited']} for {x['declared']}" if x["why"] == "binary"
                        else f"{x['why']} ({x['capability']})" if x["why"] == "no declared value"
                        else x["why"]) for x in xs if x["error"] is None)
        if errs:
            within = [sum(e <= b + 1e-12 for e in errs) for b in BINS]
            entry.update(numeric=len(errs), within={str(b): w for b, w in zip(BINS, within)},
                         median_error=errs[len(errs) // 2], max_error=errs[-1])
            txt = " / ".join(f"{w / len(errs):.3f}" for w in within)
            unit = " Mbps" if kind == "signal" else ""
            L.append(f"    {str(kind):<22} {len(xs):>4} false of {cited_all[arm][kind]:>5} cited | numeric {len(errs)}: "
                     f"within {txt}{unit} | median error {errs[len(errs) // 2]:.4f}{unit}, max {errs[-1]:.4f}{unit}")
            if kind == "signal":                       # the same errors on the experience scale, (b - 2) / 6
                we = [sum(e / 6 <= b + 1e-12 for e in errs) for b in BINS]
                entry["within_experience_scale"] = {str(b): w for b, w in zip(BINS, we)}
                L.append(f"    {'':<22}      on the experience scale (error / 6): within "
                         + " / ".join(f"{w / len(errs):.3f}" for w in we))
        else:
            L.append(f"    {str(kind):<22} {len(xs):>4} false of {cited_all[arm][kind]:>5} cited")
        if rest:
            entry["not_numeric"] = dict(rest)
            L.append(f"    {'':<22}      " + ", ".join(f"{k}: {v}" for k, v in rest.most_common()))
        out["false_citations"][arm]["by_fact"][str(kind)] = entry
    allerr = sorted(x["error"] for x in fc if x["error"] is not None and x["fact"] != "signal")
    if allerr:
        within = [sum(e <= b + 1e-12 for e in allerr) for b in BINS]
        L.append(f"    {'experience-scale facts':<22} {len(allerr):>4}        | within "
                 + " / ".join(f"{w / len(allerr):.3f}" for w in within))
        out["false_citations"][arm]["all_numeric"] = {"n": len(allerr), "within": {str(b): w for b, w in zip(BINS, within)}}
L.append("")
out["grounds_verified_post_hoc_tolerance"] = block(
    "grounds_tol", f"3. Post hoc, descriptive: grounds verified with tolerance {a.tol} (declared 0.011), all else unchanged:",
    False)

if a.out:
    json.dump(out, open(a.out, "w"), indent=1)
    Path(a.out).with_suffix(".txt").write_text("\n".join(L) + "\n")
print("\n".join(L))

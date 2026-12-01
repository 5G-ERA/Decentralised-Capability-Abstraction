"""
The selection rule over all scenario families together (Renxi's letter of
29 Nov 2026, 17:37, section 5).  Development trajectories, full E-DCA, no
language model.

  python3 select_families.py smoke      two settings, to check the pipeline
  python3 select_families.py run        frozen + the 3 % setting + the same
                                        200 Latin-hypercube points as before
  python3 select_families.py baselines  tune QoE-Max and Fixed Utility over the same families
  python3 select_families.py select     apply the rule to the stored results
  python3 select_families.py final      criteria 1-4 of every family at the selected setting,
                                        with the tuned baselines (the one permitted iteration)

Run for selection on 29 Nov 2026 after S-load passed criteria 1-4 with its single
declared change (letter of 21:53, item 4).  S_cal is the EPISODE-level measure of that
letter (item 3); the one-step value is stored beside it.

Baselines ("with the same budget over the same families"): Fixed Utility over the window
and T_K of the same 200 Latin-hypercube points plus its two earlier settings; QoE-Max over
all nine windows (it has no other parameter).  Same rule: lowest pooled median regret
among the settings with pooled median reversals at most 1.

Rule: minimise median regret against the clairvoyant bound, subject to
  1 compliance and full reconstruction equal to 1 (every family);
  2 median reversals at most 1 per trajectory;
  3 the activation criterion of section 4 in every new family;
  4 S_cal > 0 in at least two families.
D_auth is reported beside each candidate and is not a constraint.  Ties go to
the setting closest to the 3 % setting (window 2 s, half-life 6.7 s, margin
0.028, T_K 6.9 s, p_next 0.26).

Two readings that the letter does not fix (DECLARED HERE, both reported):
  * "median regret ... over all families together" is taken as the median over
    all 180 development trajectories pooled (90 of them are S-base); the mean
    of the four family medians is reported next to it;
  * "median reversals at most 1" is required pooled and shown per family.
"""
import collections
import json
import statistics as st
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import edca_core as E
import param_study as P
import replay_s as RS
import scenarios as S

FAMILIES = ("S-base", "S-dip", "S-load", "S-asym")
REF = {"T_R": 2, "half_life": 6.7, "eps_sw": 0.028, "T_K": 6.9, "p_next": 0.26}
OUT = Path("../results/select_families.json")


def prepare():
    bank = {}
    for name in FAMILIES:
        scn, rows = S.SCENARIOS[name], []
        for period, seed in S.dev_bank(name):
            tr = S.build(scn, period, seed)
            rows.append({"period": period, "tr": tr, "tr0": S.build(scn, period, seed, noise=False),
                         "clair": S.clairvoyant(tr)["mean"]})
        bank[name] = rows
    return bank


def evaluate(base, s, bank):
    p, pn = P.params_of(base, s), s["p_next"]
    out = {"setting": s, "families": {}}
    regrets, reversals = [], []
    with P.p_next(pn):
        for name in FAMILIES:
            K = S.contract_of(S.SCENARIOS[name], p, pn)
            c = collections.Counter()
            per = collections.defaultdict(collections.Counter)
            reg, rev, dau, sw, pref, crit = [], [], [], [], [], []
            n_rec = clean = 0
            for b in bank[name]:
                o = S.run(E.FullEDCA, b["tr"], p, pn, facts=True, trace=True, states=True)
                epi = S.episode_sensitivity(b["tr"], p, pn, o)
                for k in ("cal", "loc"):
                    c["epi_" + k] += epi[k][0]
                    c["epi_n_" + k] += epi[k][1]
                o0 = S.run(E.FullEDCA, b["tr0"], p, pn)
                n_rec += len(o["records"])
                clean += len(o["records"]) if not RS.replay(o["records"], K) else 0
                c.update(o["facts"])
                per[b["period"]].update(o["facts"])
                reg.append(b["clair"] - o["mean"])
                rev.append(o["reversals"])
                sw.append(o["switches"])
                pref.append(o["by_preference"])
                crit.append(o["facts"]["critical"])
                dau.append(sum(x != y for x, y in zip(o["auth"], o0["auth"])) / len(o["auth"]))
            regrets += reg
            reversals += rev
            key = {"S-dip": "adverse", "S-load": "divergence", "S-asym": "divergence"}.get(name)
            act = {str(k): v[key] / v["n"] for k, v in per.items()} if key else {}
            ok_act = all(v >= 0.03 for v in act.values()) if key else True
            if name == "S-dip":
                ok_act = ok_act and st.median(crit) >= 5
            out["families"][name] = {
                "records": n_rec, "reconstructed": clean, "boundaries": c["n"],
                "compliant": c["compliant"], "median_regret": st.median(reg),
                "median_reversals": st.median(rev), "mean_switches": st.mean(sw),
                "mean_by_preference": st.mean(pref), "mean_d_auth": st.mean(dau),
                "activation": act, "critical_median": st.median(crit), "activation_ok": ok_act,
                "s_ap": [c["s_ap"], c["act_ap"]], "s_cal": [c["epi_cal"], c["epi_n_cal"]],
                "s_loc": [c["epi_loc"], c["epi_n_loc"]],
                "s_cal_one_step": [c["s_cal"], c["act_cal"]],
                "s_loc_one_step": [c["s_loc"], c["act_loc"]]}
    out["pooled_median_regret"] = st.median(regrets)
    out["mean_of_family_medians"] = st.mean(f["median_regret"] for f in out["families"].values())
    out["pooled_median_reversals"] = st.median(reversals)
    out["distance_to_ref"] = P.distance(s, REF)
    return out


def evaluate_baseline(mcls, params, bank):
    out, regrets, reversals = {"families": {}}, [], []
    for name in FAMILIES:
        reg, rev, dau, sw = [], [], [], []
        for b in bank[name]:
            o = S.run(mcls, b["tr"], params, P.FROZEN_PNEXT)
            o0 = S.run(mcls, b["tr0"], params, P.FROZEN_PNEXT)
            reg.append(b["clair"] - o["mean"])
            rev.append(o["reversals"])
            sw.append(o["switches"])
            dau.append(sum(x != y for x, y in zip(o["auth"], o0["auth"])) / len(o["auth"]))
        regrets += reg
        reversals += rev
        out["families"][name] = {"median_regret": st.median(reg), "median_reversals": st.median(rev),
                                 "mean_switches": st.mean(sw), "mean_d_auth": st.mean(dau)}
    out["pooled_median_regret"] = st.median(regrets)
    out["mean_of_family_medians"] = st.mean(f["median_regret"] for f in out["families"].values())
    out["pooled_median_reversals"] = st.median(reversals)
    return out


def feasible(r):
    f = r["families"]
    return (all(x["compliant"] == x["boundaries"] and x["reconstructed"] == x["records"]
                for x in f.values())
            and r["pooled_median_reversals"] <= 1
            and all(f[n]["activation_ok"] for n in ("S-dip", "S-load", "S-asym"))
            and sum(x["s_cal"][0] > 0 for x in f.values()) >= 2)


def show(tag, r):
    s, f = r["setting"], r["families"]
    print(f"{tag:<22} window {s['T_R']:>2} half-life {s['half_life']:>5.1f} margin {s['eps_sw']:.3f} "
          f"T_K {s['T_K']:.2f} p_next {s['p_next']:.2f} | pooled median regret "
          f"{r['pooled_median_regret']:.4f} (mean of family medians "
          f"{r['mean_of_family_medians']:.4f}) | pooled median reversals "
          f"{r['pooled_median_reversals']} | feasible {feasible(r)}")
    for n in FAMILIES:
        x = f[n]
        print(f"   {n:<7} recon {x['reconstructed']}/{x['records']} compliant "
              f"{x['compliant']}/{x['boundaries']} regret {x['median_regret']:.4f} "
              f"reversals {x['median_reversals']} D_auth {x['mean_d_auth']:.4f} activation "
              f"{ {k: round(v, 3) for k, v in x['activation'].items()} } critical "
              f"{x['critical_median']} ok {x['activation_ok']} S_cal {x['s_cal']} "
              f"S_AP {x['s_ap']} S_loc {x['s_loc']}")


def main():
    mode = sys.argv[1]
    base = P.base_params()
    if mode in ("smoke", "run"):
        bank = prepare()
        pts = [dict(P.frozen_setting(base), id="frozen_candidate_v1"), dict(REF, id="3 % setting")]
        if mode == "run":
            pts += [dict(s, id=f"lhs{i:03d}") for i, s in enumerate(P.lhs(P.LHS_N, P.LHS_SEED))]
        rows, t0 = [], time.time()
        for k, s in enumerate(pts):
            rows.append(evaluate(base, s, bank))
            if k % 20 == 0:
                print(f"  {k}/{len(pts)}  {time.time() - t0:.0f} s", flush=True)
        if mode == "smoke":
            for r in rows:
                show(r["setting"]["id"], r)
            print(f"smoke: {len(rows)} settings in {time.time() - t0:.1f} s; nothing stored, "
                  f"no selection made")
        else:
            json.dump(rows, open(OUT, "w"), indent=1)
            print("wrote", len(rows))
    elif mode == "baselines":
        bank = prepare()
        rows = []
        for w in range(2, 11):
            rows.append({"resolver": "qoe_max", "W_R": w, "T_K": None,
                         **evaluate_baseline(E.QoEMax, dict(base, W_R=w), bank)})
        pts = [(base["W_R"], base["T_K"]), (4, 5.0)] + [(s["T_R"], s["T_K"])
                                                         for s in P.lhs(P.LHS_N, P.LHS_SEED)]
        for w, tk in pts:
            rows.append({"resolver": "fixed_utility", "W_R": w, "T_K": tk,
                         **evaluate_baseline(E.FixedUtility, dict(base, W_R=w, T_K=tk), bank)})
        json.dump(rows, open("../results/select_families_baselines.json", "w"), indent=1)
        for name in ("qoe_max", "fixed_utility"):
            rs = [r for r in rows if r["resolver"] == name]
            ok = [r for r in rs if r["pooled_median_reversals"] <= 1]
            print(f"{name}: {len(rs)} settings, {len(ok)} with pooled median reversals <= 1")
            for tag, r in (("first listed", rs[0]), ("S-base tuning", rs[1] if name != "qoe_max" else rs[3]),
                           ("best by the rule", min(ok or rs, key=lambda r: r["pooled_median_regret"]))):
                print(f"   {tag:<17} window {r['W_R']} T_K {r['T_K']} | pooled median regret "
                      f"{r['pooled_median_regret']:.4f} (mean of family medians "
                      f"{r['mean_of_family_medians']:.4f}) reversals {r['pooled_median_reversals']} | "
                      + " ".join(f"{n} {f['median_regret']:.4f}/rev {f['median_reversals']}"
                                 for n, f in r["families"].items()))
    elif mode == "select":
        rows = json.load(open(OUT))
        ok = [r for r in rows if feasible(r)]
        print(f"{len(rows)} settings; feasible {len(ok)}")
        f_ = lambda r: r["families"]
        print("  constraint 1 (compliance and reconstruction):",
              sum(all(x["compliant"] == x["boundaries"] and x["reconstructed"] == x["records"]
                      for x in f_(r).values()) for r in rows))
        print("  constraint 2 (pooled median reversals <= 1):",
              sum(r["pooled_median_reversals"] <= 1 for r in rows))
        print("  constraint 3 (activation in every new family):",
              sum(all(f_(r)[n]["activation_ok"] for n in ("S-dip", "S-load", "S-asym")) for r in rows),
              "| per family:", {n: sum(f_(r)[n]["activation_ok"] for r in rows)
                                for n in ("S-dip", "S-load", "S-asym")})
        print("  constraint 4 (episode S_cal > 0 in at least two families):",
              sum(sum(x["s_cal"][0] > 0 for x in f_(r).values()) >= 2 for r in rows))
        show("frozen_candidate_v1", rows[0])
        show("3 % setting", rows[1])
        reg = sorted(r["pooled_median_regret"] for r in ok)
        if reg:
            print(f"  feasible settings: pooled median regret from {reg[0]:.4f} to {reg[-1]:.4f}, "
                  f"median {st.median(reg):.4f}")
        if ok:
            best = min(ok, key=lambda r: (round(r["pooled_median_regret"], 6), r["distance_to_ref"]))
            show("selected by the rule", best)
            alt = min(ok, key=lambda r: (round(r["mean_of_family_medians"], 6), r["distance_to_ref"]))
            show("by family-balanced regret", alt)
    elif mode == "final":
        rows = json.load(open(OUT))
        ok = [r for r in rows if feasible(r)]
        best = min(ok, key=lambda r: (round(r["pooled_median_regret"], 6), r["distance_to_ref"]))
        bl = json.load(open("../results/select_families_baselines.json"))
        pick = lambda name: min([r for r in bl if r["resolver"] == name and r["pooled_median_reversals"] <= 1]
                                or [r for r in bl if r["resolver"] == name],
                                key=lambda r: r["pooled_median_regret"])
        q, f = pick("qoe_max"), pick("fixed_utility")
        S.BASELINE.update(qoe_W=q["W_R"], fu_W=f["W_R"], fu_TK=f["T_K"])
        s = {k: best["setting"][k] for k in ("T_R", "half_life", "eps_sw", "T_K", "p_next")}
        tag = (f"selected setting (window {s['T_R']} s, half-life {s['half_life']:.2f} s, margin "
               f"{s['eps_sw']:.4f}, T_K {s['T_K']:.2f} s, p_next {s['p_next']:.3f}); baselines: QoE-Max "
               f"window {q['W_R']}, Fixed Utility window {f['W_R']} T_K {f['T_K']:.2f}")
        out, summary = [], {}
        for name in ("S-dip", "S-load", "S-asym", "S-base"):
            text, v = S.report(name, S.check_family(name, base, s), tag)
            out += [text, ""]
            summary[name] = v
        per = lambda r: {n: r["families"][n]["median_reversals"] for n in FAMILIES}
        out.append(f"settings with median reversals <= 1 in EVERY family: "
                   f"{sum(all(v <= 1 for v in per(r).values()) for r in rows)}/{len(rows)}; "
                   f"S-load's median reversals over the {len(rows)} settings: from "
                   f"{min(per(r)['S-load'] for r in rows)} to {max(per(r)['S-load'] for r in rows)}")
        text = "\n".join(out)
        Path("../results/scenario_criteria_selected.txt").write_text(text + "\n")
        json.dump({"setting": s, "id": best["setting"].get("id"), "baselines": dict(S.BASELINE),
                   "criteria": summary}, open("../results/selected_setting.json", "w"), indent=1)
        print(text)


if __name__ == "__main__":
    main()

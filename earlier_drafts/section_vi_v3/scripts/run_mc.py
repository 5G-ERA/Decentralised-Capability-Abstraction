"""Sequential Monte Carlo over the synthetic bank (protocol s17.1) plus the
acceptance checklist (s14) and a regression test for each defect the v3
protocol claims to have resolved (s20).

  python3 run_mc.py --bank eval            # frozen evaluation run
  python3 run_mc.py --bank dev --calibrate # parameter sweep on the dev bank
"""
import argparse
import json
import math
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dca_v3 import CLOUD, EDGE, Params, make_policies, metrics, qoe, run_episode
import scenarios as S

ORDINARY = ["QoE", "DCA-S", "DCA-C"]
ALL = ORDINARY + ["Utility", "Utility+Risk", "RTA-Veto"]
Z = 1.96


def paired_ci(diffs):
    n = len(diffs)
    if n < 2:
        return 0.0, float("inf")
    m = statistics.mean(diffs)
    sd = statistics.stdev(diffs)
    return m, Z * sd / math.sqrt(n)


def run_bank(seeds, p, scenario):
    """One episode per seed; every method sees the identical trajectory."""
    out = []
    for s in seeds:
        traj = {"crossing": S.crossing, "hover": S.hover,
                "hover_depart": S.hover_depart}[scenario](s, p)
        r = run_episode(traj, p, make_policies(p))
        row = {"seed": s, "scenario": scenario,
               "context_occupancy": r["context_occupancy"],
               "context_entries": r["context_entries"],
               "dual_outage_rate": r["dual_outage_rate"]}
        for name, tr in r["policies"].items():
            row[name] = metrics(tr, p)
        out.append(row)
    return out


def sequential_mc(p, scenario, bank, n0=60, batch=20, nmax=300):
    """s17.1: start at 60 shared trajectories, +20 per batch, stop when the
    predeclared paired precision is met (dQoE < 0.01, dSwitch < 0.25)."""
    seeds = list(bank)
    rows, n = [], 0
    while True:
        take = n0 if n == 0 else batch
        chunk = seeds[n:n + take]
        if not chunk:
            break
        rows += run_bank(chunk, p, scenario)
        n += len(chunk)
        pairs = [("DCA-C", "DCA-S"), ("DCA-S", "QoE")]
        ok = True
        prec = {}
        for a, b in pairs:
            dq = [r[a]["mean_qoe"] - r[b]["mean_qoe"] for r in rows]
            ds = [r[a]["ordinary_switches"] - r[b]["ordinary_switches"] for r in rows]
            mq, hq = paired_ci(dq)
            ms, hs = paired_ci(ds)
            prec[f"{a}-{b}"] = {"dQoE": mq, "hw_qoe": hq, "dSwitch": ms, "hw_switch": hs}
            if hq >= 0.01 or hs >= 0.25:
                ok = False
        if ok or n >= nmax:
            return rows, n, prec, ok
    return rows, n, prec, False


def agg(rows, key, field):
    v = [r[key][field] for r in rows if r[key][field] is not None]
    return statistics.mean(v) if v else float("nan")


def acceptance(rows, scenario):
    """s14 scenario acceptance criteria."""
    c = {}
    occ = [r["context_occupancy"] for r in rows]
    if scenario in ("hover", "hover_depart"):
        c["context activation P(occ>0) > 0.9"] = (
            sum(1 for o in occ if o > 0) / len(occ), lambda v: v > 0.9)
        c["mean context occupancy in [0.30,0.70]"] = (
            statistics.mean(occ), lambda v: 0.30 <= v <= 0.70)
        c["mean context interventions > 0"] = (
            agg(rows, "DCA-C", "context_interventions"), lambda v: v > 0)
        c["local occupancy < 0.01"] = (
            max(agg(rows, m, "local_occupancy") for m in ORDINARY), lambda v: v < 0.01)
    if scenario == "hover_depart":
        c["persistent acquisition >= 0.95"] = (
            min(sum(1 for r in rows if r[m]["acquired"]) / len(rows) for m in ORDINARY),
            lambda v: v >= 0.95)
    if scenario == "crossing":
        # s14.1/H1: the handover must be an ORDINARY experience-driven switch,
        # not the safety veto firing when the incumbent finally collapses.
        c["first handover is ordinary (not safety)"] = (
            min(sum(1 for r in rows if r[m]["first_switch_kind"] == "ordinary") / len(rows)
                for m in ORDINARY), lambda v: v >= 0.95)
        c["risk context inactive"] = (
            statistics.mean([r["context_occupancy"] for r in rows]), lambda v: v < 0.05)
    c["Local while a min-safe remote exists == 0"] = (
        sum(r[m]["local_while_safe"] for r in rows for m in ALL), lambda v: v == 0)
    c["invalid target selected == 0"] = (
        sum(r[m]["invalid_target_selected"] for r in rows for m in ORDINARY), lambda v: v == 0)
    return {k: {"value": v, "pass": bool(f(v))} for k, (v, f) in c.items()}


def glitch_checks(cross, hov, dep, p):
    """One regression test per defect the review raised and v3 claims to fix."""
    g = {}

    # G1 — switch-penalised eligibility made admissibility unsatisfiable.
    sw = statistics.mean([r["DCA-C"]["ordinary_switches"] for r in cross])
    ordk = sum(1 for r in cross if r["DCA-C"]["first_switch_kind"] == "ordinary") / len(cross)
    g["G1 admissibility satisfiable (crossing handover occurs)"] = {
        "value": sw, "pass": sw >= 0.95}
    g["G1b handover is ordinary, not pre-empted by the safety veto"] = {
        "value": ordk, "pass": ordk >= 0.95}

    # H2 identifiability — DCA-S must be separable from QoE, or the reactive
    # debt claim is untestable (needs repeated ordinary switching to suppress).
    dq = statistics.mean([r["QoE"]["ordinary_switches"] - r["DCA-S"]["ordinary_switches"]
                          for r in hov])
    g["H2a DCA-S separable from QoE (suppresses repeat switching)"] = {
        "value": dq, "pass": dq > 0}

    # G2 — DCA-C branch was unreachable: DCA-C was identical to DCA-S.
    iv = statistics.mean([r["DCA-C"]["context_interventions"] for r in hov])
    ds = statistics.mean([r["DCA-S"]["ordinary_switches"] - r["DCA-C"]["ordinary_switches"]
                          for r in hov])
    g["G2 DCA-C separable from DCA-S (interventions > 0)"] = {
        "value": iv, "pass": iv > 0}
    g["G2b DCA-C suppresses switches vs DCA-S"] = {"value": ds, "pass": ds > 0}

    # G3 — 0.25 dead-gap guard: delivered QoE fell in a dead set {0,.2,.4,.7}.
    vals = set()
    for r in hov:
        pass
    # sample one episode's delivered distribution
    tr = S.hover(hov[0]["seed"], p)
    ep = run_episode(tr, p, make_policies(p))
    d = ep["policies"]["DCA-C"].delivered
    distinct = len({round(x, 3) for x in d if abs(x - 0.25) > 1e-9})
    g["G3 continuous QoE (no dead-gap; distinct delivered values)"] = {
        "value": distinct, "pass": distinct > 10}

    # G4 — the "conditional" regime was not relaxed: evidence was destroyed and
    # a genuine departure could be missed.
    acq = sum(1 for r in dep if r["DCA-C"]["acquired"]) / len(dep)
    g["G4 relaxed regime retains evidence (departure acquired)"] = {
        "value": acq, "pass": acq >= 0.95}

    # G5 — step QoE erased the margin, so DCA oscillated worse than baselines.
    o_q = statistics.mean([r["QoE"]["ordinary_switches"] for r in hov])
    o_s = statistics.mean([r["DCA-S"]["ordinary_switches"] for r in hov])
    o_c = statistics.mean([r["DCA-C"]["ordinary_switches"] for r in hov])
    g["G5 monotone oscillation ordering QoE >= DCA-S >= DCA-C"] = {
        "value": [o_q, o_s, o_c], "pass": o_q >= o_s >= o_c}

    # H1 (s21) — same first ordinary handover in the negative-control crossing.
    same = 0
    for r in cross:
        ts = [r[m]["first_switch_t"] for m in ORDINARY]
        if all(t is not None for t in ts) and max(ts) - min(ts) < 1e-9:
            same += 1
    g["H1 identical first handover in crossing"] = {
        "value": same / len(cross), "pass": same / len(cross) >= 0.95}
    return g


def safety_suite(p):
    out = {}
    for case in ("cloud_unsafe", "edge_unsafe", "dual_outage", "local_recovery"):
        rows = []
        for s in range(20):
            tr = S.safety_stress(s, p, case)
            r = run_episode(tr, p, make_policies(p))
            rows.append({m: metrics(t, p) for m, t in r["policies"].items()})
        out[case] = {
            "local_while_safe": sum(r[m]["local_while_safe"] for r in rows for m in ALL),
            "local_exit_latency_s": max([r[m]["local_exit_latency"] for r in rows for m in ALL]),
            "safety_transfers": statistics.mean([r["RTA-Veto"]["safety_transfers"] for r in rows]),
            "local_fallbacks": statistics.mean([r["RTA-Veto"]["local_fallbacks"] for r in rows]),
            "local_recoveries": statistics.mean([r["RTA-Veto"]["local_recoveries"] for r in rows]),
            "local_occupancy": statistics.mean([r["RTA-Veto"]["local_occupancy"] for r in rows]),
            "mean_qoe_DCA-C": statistics.mean([r["DCA-C"]["mean_qoe"] for r in rows]),
        }
    return out


def table(rows, scenario):
    t = {}
    for m in ALL:
        t[m] = {
            "mean_qoe": agg(rows, m, "mean_qoe"),
            "p10": agg(rows, m, "p10"),
            "p90": agg(rows, m, "p90"),
            "worst_decile": agg(rows, m, "worst_decile_qoe"),
            "cum_regret": agg(rows, m, "cumulative_regret"),
            "ordinary_switches": agg(rows, m, "ordinary_switches"),
            "rapid_reversals": agg(rows, m, "rapid_reversals"),
            "lock_occupancy": agg(rows, m, "lock_occupancy"),
            "safety_transfers": agg(rows, m, "safety_transfers"),
            "local_occupancy": agg(rows, m, "local_occupancy"),
            "context_interventions": agg(rows, m, "context_interventions"),
        }
    return t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bank", default="eval", choices=["dev", "eval"])
    ap.add_argument("--out", default=None)
    ap.add_argument("--b_s", type=float, default=0.30)
    ap.add_argument("--b_c", type=float, default=0.30)
    ap.add_argument("--tau_s", type=float, default=10.0)
    ap.add_argument("--sigma_q", type=float, default=0.20)
    ap.add_argument("--w_B", type=float, default=0.45)
    ap.add_argument("--alpha_E", type=float, default=0.30)
    ap.add_argument("--alpha_sigma", type=float, default=0.15)
    ap.add_argument("--kappa", type=float, default=0.50)
    ap.add_argument("--nu", type=float, default=0.10)
    ap.add_argument("--eta", type=float, default=1.0)
    ap.add_argument("--L_subject", default="target", choices=["target", "incumbent"])
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()

    p = Params(b_s=a.b_s, b_c=a.b_c, tau_s=a.tau_s, sigma_q=a.sigma_q, w_B=a.w_B,
               alpha_E=a.alpha_E, alpha_sigma=a.alpha_sigma, kappa=a.kappa,
               nu=a.nu, eta=a.eta, L_subject=a.L_subject)
    bank = list(S.BANKS[a.bank])

    res = {"bank": a.bank, "params": p.__dict__.copy(), "scenarios": {}}
    banks = {}
    for scen in ("crossing", "hover", "hover_depart"):
        rows, n, prec, stopped = sequential_mc(p, scen, bank)
        banks[scen] = rows
        res["scenarios"][scen] = {
            "n_trajectories": n,
            "precision_reached": stopped,
            "paired": prec,
            "table": table(rows, scen),
            "acceptance": acceptance(rows, scen),
            "mean_context_occupancy": statistics.mean([r["context_occupancy"] for r in rows]),
        }
    res["glitch_checks"] = glitch_checks(banks["crossing"], banks["hover"],
                                         banks["hover_depart"], p)
    res["safety_suite"] = safety_suite(p)

    if a.out:
        os.makedirs(os.path.dirname(a.out), exist_ok=True)
        with open(a.out, "w") as f:
            json.dump(res, f, indent=2, default=str)

    if not a.quiet:
        report(res)
    return res


def report(res):
    print(f"\n{'='*78}\nDCA v3 synthetic Monte Carlo — bank: {res['bank']}\n{'='*78}")
    for scen, r in res["scenarios"].items():
        print(f"\n--- {scen}  (n={r['n_trajectories']} trajectories, "
              f"precision {'REACHED' if r['precision_reached'] else 'NOT reached'})")
        print(f"    mean context occupancy: {r['mean_context_occupancy']:.3f}")
        hdr = f"    {'method':<13}{'QoE':>7}{'p10':>7}{'worst10':>9}{'regret':>8}" \
              f"{'ord.sw':>8}{'rapid':>7}{'lock':>7}{'ctxIv':>7}"
        print(hdr)
        for m, v in r["table"].items():
            print(f"    {m:<13}{v['mean_qoe']:>7.3f}{v['p10']:>7.3f}{v['worst_decile']:>9.3f}"
                  f"{v['cum_regret']:>8.2f}{v['ordinary_switches']:>8.2f}"
                  f"{v['rapid_reversals']:>7.2f}{v['lock_occupancy']:>7.3f}"
                  f"{v['context_interventions']:>7.2f}")
        for k, v in r["paired"].items():
            print(f"    paired {k:<12} dQoE={v['dQoE']:+.4f} (+-{v['hw_qoe']:.4f})   "
                  f"dSwitch={v['dSwitch']:+.3f} (+-{v['hw_switch']:.3f})")
        print("    acceptance:")
        for k, v in r["acceptance"].items():
            print(f"      [{'PASS' if v['pass'] else 'FAIL'}] {k:<48} = {v['value']}")

    print(f"\n--- glitch regression (defects the v3 protocol claims to resolve)")
    for k, v in res["glitch_checks"].items():
        val = v["value"]
        val = [round(x, 2) for x in val] if isinstance(val, list) else round(val, 3)
        print(f"    [{'PASS' if v['pass'] else 'FAIL'}] {k:<52} = {val}")

    print(f"\n--- safety suite (s14.4)")
    for case, v in res["safety_suite"].items():
        print(f"    {case:<16} transfers={v['safety_transfers']:.2f} "
              f"localFB={v['local_fallbacks']:.2f} recov={v['local_recoveries']:.2f} "
              f"localOcc={v['local_occupancy']:.3f} "
              f"localWhileSafe={v['local_while_safe']} "
              f"exitLatency={v['local_exit_latency_s']:.1f}s "
              f"qoe(DCA-C)={v['mean_qoe_DCA-C']:.3f}")
    print()


if __name__ == "__main__":
    main()

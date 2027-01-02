"""Parameter calibration on the DEVELOPMENT bank (protocol s16).

Two stages, because the free parameters split cleanly:

  Stage 1 — shared substrate (alpha_E, alpha_sigma, kappa, nu). These decide
  whether the ordinary layer is responsive at all. Identifiability gates:
    * the A-to-B crossing handover must be an ORDINARY switch, not the safety
      veto firing after the incumbent collapses (s14.1, H1);
    * the QoE baseline must actually oscillate during the risky hover, or there
      is no repeated switching for DCA-S/DCA-C to suppress (H2).

  Stage 2 — debts (b_s, tau_s, b_c) over the s16 sensitivity ranges, on the
  substrate frozen in stage 1.

Nothing here ever touches the evaluation bank.
"""
import itertools
import json
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dca_v3 import Params, make_policies, metrics, run_episode
import scenarios as S
from run_mc import paired_ci

N_DEV = 40
DEV = list(S.BANKS["dev"])[:N_DEV]


def evaluate(p, seeds=DEV):
    out = {}
    for scen, fn in (("crossing", S.crossing), ("hover", S.hover),
                     ("hover_depart", S.hover_depart)):
        rows = []
        for s in seeds:
            r = run_episode(fn(s, p), p, make_policies(p))
            row = {"ctx": r["context_occupancy"]}
            for name, tr in r["policies"].items():
                row[name] = metrics(tr, p)
            rows.append(row)
        out[scen] = rows
    return out


def summarise(ev):
    cr, hv, dp = ev["crossing"], ev["hover"], ev["hover_depart"]
    n = len(hv)
    return {
        "cross_ordinary_handover": sum(
            1 for r in cr if r["QoE"]["first_switch_kind"] == "ordinary") / len(cr),
        "cross_ctx": statistics.mean([r["ctx"] for r in cr]),
        "hover_sw_qoe": statistics.mean([r["QoE"]["ordinary_switches"] for r in hv]),
        "hover_sw_s": statistics.mean([r["DCA-S"]["ordinary_switches"] for r in hv]),
        "hover_sw_c": statistics.mean([r["DCA-C"]["ordinary_switches"] for r in hv]),
        "hover_ctx": statistics.mean([r["ctx"] for r in hv]),
        "hover_iv": statistics.mean([r["DCA-C"]["context_interventions"] for r in hv]),
        "hover_local": max(statistics.mean([r[m]["local_occupancy"] for r in hv])
                           for m in ("QoE", "DCA-S", "DCA-C")),
        "hover_qoe_qoe": statistics.mean([r["QoE"]["mean_qoe"] for r in hv]),
        "hover_qoe_c": statistics.mean([r["DCA-C"]["mean_qoe"] for r in hv]),
        "dep_acq": min(sum(1 for r in dp if r[m]["acquired"]) / len(dp)
                       for m in ("QoE", "DCA-S", "DCA-C")),
        "dep_qoe_qoe": statistics.mean([r["QoE"]["mean_qoe"] for r in dp]),
        "dep_qoe_c": statistics.mean([r["DCA-C"]["mean_qoe"] for r in dp]),
        "d_sw_sq": paired_ci([r["DCA-S"]["ordinary_switches"] - r["QoE"]["ordinary_switches"]
                              for r in hv]),
        "d_sw_cs": paired_ci([r["DCA-C"]["ordinary_switches"] - r["DCA-S"]["ordinary_switches"]
                              for r in hv]),
    }


def stage1():
    """Substrate sweep. Gate: ordinary crossing handover + an oscillating QoE
    baseline + admissible hover + acquisition."""
    grid = list(itertools.product(
        (0.20, 0.30, 0.50),          # alpha_E
        (0.10, 0.15, 0.25),          # alpha_sigma
        (0.15, 0.25, 0.50),          # kappa
        (0.05, 0.10, 0.20),          # nu
    ))
    rows = []
    for aE, aS, k, nu in grid:
        p = Params(alpha_E=aE, alpha_sigma=aS, kappa=k, nu=nu,
                   L_subject="incumbent")
        s = summarise(evaluate(p))
        gates = {
            "ordinary_handover": s["cross_ordinary_handover"] >= 0.95,
            "cross_no_context": s["cross_ctx"] < 0.05,
            "qoe_oscillates": 3.0 <= s["hover_sw_qoe"] <= 8.0,
            "hover_admissible": s["hover_local"] < 0.01,
            "acquisition": s["dep_acq"] >= 0.95,
            "ctx_occupancy": 0.30 <= s["hover_ctx"] <= 0.70,
        }
        rows.append({"alpha_E": aE, "alpha_sigma": aS, "kappa": k, "nu": nu,
                     "gates": gates, "n_pass": sum(gates.values()), "s": s})
    rows.sort(key=lambda r: (-r["n_pass"], abs(r["s"]["hover_sw_qoe"] - 5.0)))
    return rows


def stage2(base):
    """Debt sweep on the frozen substrate, over the s16 sensitivity ranges."""
    rows = []
    for b_s, tau_s, b_c in itertools.product((0.15, 0.30, 0.45),
                                             (5.0, 10.0, 15.0),
                                             (0.15, 0.30, 0.45)):
        p = Params(alpha_E=base["alpha_E"], alpha_sigma=base["alpha_sigma"],
                   kappa=base["kappa"], nu=base["nu"], L_subject="incumbent",
                   b_s=b_s, tau_s=tau_s, b_c=b_c)
        s = summarise(evaluate(p))
        m_sq, h_sq = s["d_sw_sq"]
        m_cs, h_cs = s["d_sw_cs"]
        gates = {
            # H2: DCA-S suppresses repeated switching vs QoE, significantly
            "S<QoE": m_sq < 0 and (m_sq + h_sq) < 0,
            # H2: DCA-C suppresses further vs DCA-S, significantly
            "C<S": m_cs < 0 and (m_cs + h_cs) < 0,
            "interventions": s["hover_iv"] > 0,
            # H3: no material QoE loss, and the departure is still acquired
            "no_qoe_loss": (s["hover_qoe_c"] >= s["hover_qoe_qoe"] - 0.02
                            and s["dep_qoe_c"] >= s["dep_qoe_qoe"] - 0.02),
            "acquisition": s["dep_acq"] >= 0.95,
            "ctx_occupancy": 0.30 <= s["hover_ctx"] <= 0.70,
        }
        rows.append({"b_s": b_s, "tau_s": tau_s, "b_c": b_c, "gates": gates,
                     "n_pass": sum(gates.values()), "s": s})
    rows.sort(key=lambda r: (-r["n_pass"], r["s"]["hover_sw_c"]))
    return rows


def show1(rows, k=12):
    print(f"\n{'='*104}\nSTAGE 1 — shared substrate (development bank, n={N_DEV})\n{'='*104}")
    print(f"{'aE':>5}{'aSig':>6}{'kap':>6}{'nu':>6} | {'xOrd':>6}{'swQoE':>7}{'swS':>6}"
          f"{'swC':>6}{'ctx':>6}{'loc':>6}{'acq':>6} | gates")
    for r in rows[:k]:
        s = r["s"]
        g = "".join("+" if v else "." for v in r["gates"].values())
        print(f"{r['alpha_E']:>5.2f}{r['alpha_sigma']:>6.2f}{r['kappa']:>6.2f}{r['nu']:>6.2f} | "
              f"{s['cross_ordinary_handover']:>6.2f}{s['hover_sw_qoe']:>7.2f}"
              f"{s['hover_sw_s']:>6.2f}{s['hover_sw_c']:>6.2f}{s['hover_ctx']:>6.2f}"
              f"{s['hover_local']:>6.3f}{s['dep_acq']:>6.2f} | {g} {r['n_pass']}/6")
    print("  gates: ordinary_handover, cross_no_context, qoe_oscillates, "
          "hover_admissible, acquisition, ctx_occupancy")


def show2(rows, k=12):
    print(f"\n{'='*104}\nSTAGE 2 — debts on the frozen substrate\n{'='*104}")
    print(f"{'b_s':>5}{'tau':>6}{'b_c':>6} | {'swQoE':>7}{'swS':>6}{'swC':>6}{'iv':>6}"
          f"{'dS-Q':>18}{'dC-S':>18}{'qoeC':>7}{'acq':>6} | gates")
    for r in rows[:k]:
        s = r["s"]
        g = "".join("+" if v else "." for v in r["gates"].values())
        msq, hsq = s["d_sw_sq"]
        mcs, hcs = s["d_sw_cs"]
        print(f"{r['b_s']:>5.2f}{r['tau_s']:>6.1f}{r['b_c']:>6.2f} | "
              f"{s['hover_sw_qoe']:>7.2f}{s['hover_sw_s']:>6.2f}{s['hover_sw_c']:>6.2f}"
              f"{s['hover_iv']:>6.2f}{f'{msq:+.2f}+-{hsq:.2f}':>18}"
              f"{f'{mcs:+.2f}+-{hcs:.2f}':>18}{s['hover_qoe_c']:>7.3f}"
              f"{s['dep_acq']:>6.2f} | {g} {r['n_pass']}/6")
    print("  gates: S<QoE, C<S, interventions, no_qoe_loss, acquisition, ctx_occupancy")


if __name__ == "__main__":
    r1 = stage1()
    show1(r1)
    best = r1[0]
    print(f"\n>> substrate selected: alpha_E={best['alpha_E']} alpha_sigma={best['alpha_sigma']} "
          f"kappa={best['kappa']} nu={best['nu']}  ({best['n_pass']}/6 gates)")
    r2 = stage2(best)
    show2(r2)
    b = r2[0]
    frozen = {"alpha_E": best["alpha_E"], "alpha_sigma": best["alpha_sigma"],
              "kappa": best["kappa"], "nu": best["nu"], "L_subject": "incumbent",
              "b_s": b["b_s"], "tau_s": b["tau_s"], "b_c": b["b_c"]}
    print(f"\n>> candidate freeze: {frozen}  ({b['n_pass']}/6 gates)")
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "..", "results", "calibration.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as f:
        json.dump({"stage1": r1, "stage2": r2, "candidate_freeze": frozen}, f,
                  indent=2, default=str)
    print(f">> written {os.path.normpath(out)}")

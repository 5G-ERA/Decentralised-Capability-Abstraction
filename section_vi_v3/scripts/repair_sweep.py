"""Isolate the two s7 repairs and show what each one buys, on the dev bank.

  R1  L_subject = incumbent   — the opportunity cost of the lock is the
      incumbent's foregone experience, not the target's quality.
  R2  eta < 1                 — decouple the decision threshold from the full
      physical transition loss, giving one calibrated oscillation knob.
"""
import os
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dca_v3 import Params, make_policies, metrics, run_episode
import scenarios as S
from run_mc import paired_ci

DEV = list(S.BANKS["dev"])[:40]
ORD = ("QoE", "DCA-S", "DCA-C")


def probe(p):
    hv, dp, cr = [], [], []
    for s in DEV:
        r = run_episode(S.hover(s, p), p, make_policies(p))
        row = {m: metrics(t, p) for m, t in r["policies"].items()}
        row["ctx"] = r["context_occupancy"]
        hv.append(row)
        r = run_episode(S.hover_depart(s, p), p, make_policies(p))
        dp.append({m: metrics(t, p) for m, t in r["policies"].items()})
        r = run_episode(S.crossing(s, p), p, make_policies(p))
        cr.append({m: metrics(t, p) for m, t in r["policies"].items()})
    sw = lambda rows, m: st.mean([r[m]["ordinary_switches"] for r in rows])
    return {
        "xord": sum(1 for r in cr if r["QoE"]["first_switch_kind"] == "ordinary") / len(cr),
        "swQ": sw(hv, "QoE"), "swS": sw(hv, "DCA-S"), "swC": sw(hv, "DCA-C"),
        "iv": st.mean([r["DCA-C"]["context_interventions"] for r in hv]),
        "ctx": st.mean([r["ctx"] for r in hv]),
        "loc": max(st.mean([r[m]["local_occupancy"] for r in hv]) for m in ORD),
        "qQ": st.mean([r["QoE"]["mean_qoe"] for r in hv]),
        "qC": st.mean([r["DCA-C"]["mean_qoe"] for r in hv]),
        "rrQ": st.mean([r["QoE"]["rapid_reversals"] for r in hv]),
        "rrC": st.mean([r["DCA-C"]["rapid_reversals"] for r in hv]),
        "acq": min(sum(1 for r in dp if r[m]["acquired"]) / len(dp) for m in ORD),
        "dSQ": paired_ci([r["DCA-S"]["ordinary_switches"] - r["QoE"]["ordinary_switches"]
                          for r in hv]),
        "dCS": paired_ci([r["DCA-C"]["ordinary_switches"] - r["DCA-S"]["ordinary_switches"]
                          for r in hv]),
    }


HDR = (f"{'config':<32}{'xOrd':>6}{'swQoE':>7}{'swS':>6}{'swC':>6}{'iv':>6}"
       f"{'ctx':>6}{'loc':>6}{'acq':>6}{'qoeC':>7}{'dS-Q':>15}{'dC-S':>15}")


def line(tag, p):
    r = probe(p)
    ds = f"{r['dSQ'][0]:+.2f}+-{r['dSQ'][1]:.2f}"
    dc = f"{r['dCS'][0]:+.2f}+-{r['dCS'][1]:.2f}"
    print(f"{tag:<32}{r['xord']:>6.2f}{r['swQ']:>7.2f}{r['swS']:>6.2f}{r['swC']:>6.2f}"
          f"{r['iv']:>6.2f}{r['ctx']:>6.2f}{r['loc']:>6.3f}{r['acq']:>6.2f}"
          f"{r['qC']:>7.3f}{ds:>15}{dc:>15}")
    return r


if __name__ == "__main__":
    base = dict(alpha_E=0.5, alpha_sigma=0.10, kappa=0.15, nu=0.05)
    print(HDR)
    line("v3 as written (eta=1, target)", Params(**base))
    line("  R1: L on incumbent", Params(L_subject="incumbent", **base))
    for eta in (0.8, 0.6, 0.5, 0.4, 0.3, 0.25):
        line(f"  R1+R2: incumbent, eta={eta}",
             Params(L_subject="incumbent", eta=eta, **base))
    print("\n  swQoE in [3,8] = the QoE baseline actually oscillates (H2 testable)")
    print("  dS-Q < 0 significantly = DCA-S separable from QoE")
    print("  dC-S < 0 significantly = DCA-C separable from DCA-S")

"""
AP-decisive partition for E1 and the checks requested in Renxi's letter of
29 Nov 2026 (sections 3 and Q1, Q4, Q8).  Development bank; no language model.

AP-decisive boundary (definition given in the letter): some capability's
support under current evidence differs from what its persisted experience
alone would indicate.  Operationally: (declared evidence >= q_hard) differs
from (X_prev >= q_hard) for some capability, X_prev being the persisted
experience carried into the boundary.  Classified on full E-DCA's records.

Initial transient (DECLARED HERE): the run of AP-decisive boundaries that
starts at t = 0, caused by the prior X0; reported separately.

Reports:
  1. activation: AP-decisive boundaries by phase, transient apart, per trial
  2. -C_auth: non-compliant boundaries inside / outside the AP-decisive set
  3. D_auth per family for the six resolvers, on all boundaries, on
     AP-decisive ones and in the border region
  4. trajectory selection rule: share of trajectories with a border episode
     and a sustained change
"""
import collections
import json
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from edca_core import (World, Trajectory, run_trial, METHODS, FullEDCA, CAPS,
                       FAMILIES, DEFAULT_PARAMS, _authority_series, config_hash)
from run_dev import DEV_SEED_BASE
from e1_ablations import run_trial_x

PHASES = ("stable", "hovering", "sustained_change", "recovery")


def classify(audit):
    """Per boundary: (ap_decisive, transient)."""
    out, tr = [], True
    for a in audit:
        ap = a["support_differs_from_history"]
        tr = tr and ap
        out.append((ap, tr and ap))
    return out


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    with open("../config/frozen_candidate_v1.json") as f:
        base = dict(DEFAULT_PARAMS, **json.load(f)["params"])
    world = World()
    act = collections.Counter()
    per_trial_ap, transient_len = [], []
    cauth = collections.Counter()
    dauth = {m.name: {f: collections.Counter() for f in FAMILIES} for m in METHODS}
    rule_ok = collections.Counter()

    for fam in FAMILIES:
        for i in range(n):
            traj = Trajectory(fam, DEV_SEED_BASE[fam] + i, world,
                              amp_override=base.get("hover_amp"))
            full = run_trial_x(FullEDCA, traj, base, None)
            cls = classify(full["audit"])
            ap_set = {t for t, (ap, tr) in enumerate(cls) if ap and not tr}
            border = {a["t"] for a in full["audit"] if a["B"] == 1}
            transient_len.append(sum(tr for _, tr in cls))
            per_trial_ap.append(len(ap_set))
            for t, (ap, tr) in enumerate(cls):
                ph = traj.phase(t)
                act[("n", ph)] += 1
                act[("ap", ph)] += ap and not tr
                act[("transient", ph)] += tr
                act[("border", ph)] += t in border

            # trajectory selection rule: a border episode while hovering and a
            # sustained change that moves the map-preferred capability
            has_border = any(traj.phase(t) == "hovering" for t in border)
            has_change = traj.preferred(0) != traj.preferred(traj.horizon - 1)
            rule_ok[(fam, has_border and has_change)] += 1

            # -C_auth on its own records
            ab = run_trial_x(FullEDCA, traj, base, "auth")
            cl2 = classify(ab["audit"])
            for a, (ap, tr) in zip(ab["audit"], cl2):
                where = "transient" if tr else "ap_decisive" if ap else "non_decisive"
                cauth[(where, "n")] += 1
                cauth[(where, "non_compliant")] += not a["compliant"]

            # D_auth by boundary set, each method against its own noise-free run
            for mcls in METHODS:
                noisy = _authority_series(run_trial(mcls, traj, base), traj)
                clean = _authority_series(
                    run_trial(mcls, traj, dict(base, noise_level=0.0)), traj)
                d = dauth[mcls.name][fam]
                for t in range(traj.horizon):
                    diff = noisy[t] != clean[t]
                    d["all_n"] += 1; d["all"] += diff
                    if t in ap_set:
                        d["ap_n"] += 1; d["ap"] += diff
                    if t in border:
                        d["border_n"] += 1; d["border"] += diff

    L = [f"AP-decisive partition; development bank, {n}/family, config {config_hash(base)}",
         "", "1. Activation on full E-DCA records",
         f"   {'phase':<18}{'boundaries':>11}{'AP-decisive':>12}{'share':>8}"
         f"{'transient':>10}{'border':>8}"]
    tot = collections.Counter()
    for ph in PHASES:
        nb, ap, tr, bd = (act[(k, ph)] for k in ("n", "ap", "transient", "border"))
        for k, v in (("n", nb), ("ap", ap), ("tr", tr), ("bd", bd)):
            tot[k] += v
        L.append(f"   {ph:<18}{nb:>11}{ap:>12}{100 * ap / nb:>7.1f}%{tr:>10}{bd:>8}")
    L.append(f"   {'all':<18}{tot['n']:>11}{tot['ap']:>12}{100 * tot['ap'] / tot['n']:>7.1f}%"
             f"{tot['tr']:>10}{tot['bd']:>8}")
    L.append(f"   per trajectory (transient excluded): min {min(per_trial_ap)}, "
             f"median {st.median(per_trial_ap)}, max {max(per_trial_ap)}; "
             f"share of 200: min {100 * min(per_trial_ap) / 200:.1f}%")
    L.append(f"   initial transient length: min {min(transient_len)}, "
             f"median {st.median(transient_len)}, max {max(transient_len)} boundaries")
    L += ["", "2. -C_auth (support gate removed): non-compliant boundaries by set"]
    for where in ("ap_decisive", "non_decisive", "transient"):
        L.append(f"   {where:<14}{cauth[(where, 'non_compliant')]:>6} of "
                 f"{cauth[(where, 'n')]:>6} boundaries")
    L += ["", "3. D_auth by family: all boundaries | AP-decisive | border region",
          f"   {'resolver':<22}" + "".join(f"{f:>30}" for f in FAMILIES)]
    for mcls in METHODS:
        cells = []
        for fam in FAMILIES:
            d = dauth[mcls.name][fam]
            cells.append(f"{d['all'] / d['all_n']:.4f} | {d['ap'] / max(1, d['ap_n']):.4f} "
                         f"| {d['border'] / max(1, d['border_n']):.4f}")
        L.append(f"   {mcls.name:<22}" + "".join(f"{c:>30}" for c in cells))
    d0 = dauth[FullEDCA.name][FAMILIES[0]]
    L.append(f"   (denominators per family: all {d0['all_n']}, AP-decisive "
             + ", ".join(str(dauth[FullEDCA.name][f]['ap_n']) for f in FAMILIES)
             + "; border " + ", ".join(str(dauth[FullEDCA.name][f]['border_n']) for f in FAMILIES) + ")")
    L += ["", "4. Trajectory selection rule (border episode while hovering AND a "
          "sustained change of the map-preferred capability)"]
    for fam in FAMILIES:
        L.append(f"   {fam:<10} {rule_ok[(fam, True)]}/{rule_ok[(fam, True)] + rule_ok[(fam, False)]} trajectories")
    text = "\n".join(L)
    Path("../results/e1_partition.txt").write_text(text + "\n")
    json.dump({"activation": {f"{k[0]}:{k[1]}": v for k, v in act.items()},
               "per_trial_ap": per_trial_ap, "transient_len": transient_len,
               "c_auth": {f"{k[0]}:{k[1]}": v for k, v in cauth.items()},
               "d_auth": {m: {f: dict(c) for f, c in v.items()} for m, v in dauth.items()},
               "selection_rule": {f"{k[0]}:{k[1]}": v for k, v in rule_ok.items()}},
              open("../results/e1_partition.json", "w"), indent=1)
    print(text)


if __name__ == "__main__":
    main()

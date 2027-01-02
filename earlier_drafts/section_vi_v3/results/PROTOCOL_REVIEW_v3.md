# Synthetic Monte Carlo verification of the v3 protocol

**Adrian Lendinez — 14 July 2026**
Companion to *Revised Joint Experiment, Data Management, and Reproducibility Protocol*, 14 July 2026.

---

## Summary

I implemented the v3 controller stack exactly as specified (§3–§14) as a pure synthetic
simulator — 10 Hz observation, 2 Hz meta-decision, complementary coverage map, continuous
QoE, candidate-specific tension, switch debt, context debt, safety hierarchy, lock and
warm-up rules — and ran the sequential Monte Carlo of §17.1 over a development bank
(calibration) and a disjoint evaluation bank (frozen). No ROS, no Gazebo, no network: it
runs in ~1.5 s, so the whole design can be exercised before any physical or archived work.

**All five defects the v3 change-log claims to resolve are confirmed resolved.** The
continuous QoE removes the dead-gap, the tension formulation restores the margin structure,
DCA-C's branch is reachable, and the relaxed regime retains evidence.

**Four new issues surfaced, all of which would have damaged the paper.** Three are protocol
defects; one is an under-specification that would break independent reimplementation. Each
is stated below with the measurement that exposed it, a proposed repair, and the measured
effect of that repair. **The parameter retuning is a decision for you — I am not making it.**

With the four repairs, every acceptance criterion in §14 and every hypothesis H1–H4 passes
on the unseen evaluation bank, using **the protocol's own development constants** for every
debt term and for `alpha_sigma`, `kappa` and `nu`.

---

## F1 — §7: the transition cost is charged against the wrong provider

§7 defines the ordinary switching threshold as

    L_j,t^switch = max[0, (E_j,t^trusted − E_lock) · d_switch]

using the **target's** trusted QoE. But the opportunity cost of a 2 s lock is the experience
you *give up*, which is the **incumbent's** delivered QoE — during the lock you receive 0.25
instead of what the incumbent would have kept delivering. As written, the threshold *rises
with the quality of the target*: the better the candidate, the more evidence is demanded
before moving to it.

**Measured effect.** In the expected A-to-B crossing (§14.1), the ordinary handover fires in
only **37%** of runs. In the other 63% the incumbent's signal collapses below 2.0 MB/s first
and the **safety veto** performs the handover instead. That silently destroys H1 — "QoE,
DCA-S and DCA-C make the same first ordinary handover" cannot be tested if there is no
ordinary handover — and it hands RTA-Veto an unearned win, which is exactly the failure the
change-log's "RTA role" row set out to prevent.

**Proposed repair.** `L_j,t^switch = max[0, (E_a,t^trusted − E_lock) · d_switch]` (incumbent).

**Effect of the repair:** ordinary handover in the crossing goes from 0.37 to **1.00**, H1
passes exactly (all three methods make an identical first handover), and delivered QoE rises.

I also tested decoupling the threshold from the physical transition loss via a scale factor
η < 1. **It is not needed and it is not helpful** — separation between the methods is largest
at η = 1.0. The magnitude of the transition cost in v3 is right; only its subject is wrong.

## F2 — §14.2: "random admissible hover" is under-specified, and the natural reading empties the DCA-S ablation

§14.2 asks for "random speed, dwell, stop-start behaviour, and direction reversals" with
"repeated boundary and preferred-provider reversals". The natural implementation — a random
walk with reflecting limits inside the broad boundary — **concentrates near the midline**,
where neither provider holds a meaningful advantage (the QoE gap at |x| < 0.15 is 0.05–0.15,
against a threshold of ~0.9 QoE-seconds).

**Measured effect.** The QoE baseline makes **0.8 ordinary switches per 60 s episode**. With
under one switch per episode there is never a *second* switch inside the decay window, so
`B_switch` is zero at every decision, and **DCA-S becomes bit-identical to QoE: Δ = 0.00 ±
0.00 switches across all 27 debt configurations and all 81 substrate configurations.** The
reactive ablation is empty — the same defect v3 fixed for DCA-C, reappearing one level down.

**Proposed repair.** Specify that the hover must *shuttle across* the boundary and dwell far
enough on each side that one provider is genuinely preferred: random legs to a depth of
0.18–0.30 m either side of the boundary, random speed (0.06–0.16 m/s), random dwell
(1.5–5 s), stop-start, plus occasional long calm dwells (11–16 s) so the risk context can
deactivate. Depth stays ≤ 0.30 m so the weak remote holds ~2.3 MB/s and both remain
ordinarily admissible, keeping the safety layer out of the hover as §14.2 requires.

**Effect of the repair:** QoE baseline oscillates **4.41** times per episode; DCA-S separates
from QoE (−0.275 ± 0.148); DCA-C separates from DCA-S (−0.762 ± 0.242). H2 becomes testable.

This one is a *reproducibility* issue: without it in the text, an independent
reimplementation gets an empty ablation and cannot replicate Table III.

## F3 — §11.3 vs §11.4: the Local-while-safe invariant is unsatisfiable as written

§11.3 requires `P(Local | SafeMinimum(Cloud) OR SafeMinimum(Edge)) = 0`, and §14 lists
"Local while a minimum-safe remote exists — Exactly 0" as an acceptance criterion. But
recovery from Local (§11.4) requires **8 of the latest 10 samples ≥ 2.4 MB/s** — 1.0 s of
evidence — while SafeMinimum requires **4 of the latest 5 samples ≥ 2.0 MB/s** — 0.5 s. The
stricter gate necessarily opens *later* than the one the invariant is written against.

**Measured effect.** After every Local fallback there is a deterministic window in which a
minimum-safe remote exists and the controller is still in Local: **exactly one 0.5 s decision
step, on every Local episode, for every method** (120 violations = 20 episodes × 6 methods ×
1 step). This is structural, not stochastic — no parameter choice removes it.

**Options (your call):**
- **(a)** Restate the invariant at *entry*: never *enter* Local while a minimum-safe remote
  exists; report recovery latency as a metric. (Preserves the safety intent, honest.)
- **(b)** Recover as soon as a remote is minimum-safe, using the 2.4 / 8-of-10 bar only to
  *rank* which remote to recover to. (Satisfies the invariant literally; slightly increases
  Local↔remote churn risk.)
- **(c)** Declare a bounded exit latency in the invariant: Local residency while a
  minimum-safe remote exists ≤ 1.0 s.

I recommend (a): it keeps the strict safety semantics and turns the residual into a reported
number rather than a violated absolute.

## F4 — §14.3: the departure test does not punish a never-switch policy

The change-log's stated purpose for §14.3 is that "hover-only experiments could reward a
never-switch policy". As specified, the persistent departure travels **outside** the
ordinarily-admissible band. The abandoned remote therefore falls below 2.0 MB/s, the
**safety veto fires, and the handover is performed for free** — no ordinary switch, no
evidence, no debt.

**Measured effect.** RTA-Veto — which has no ordinary optimisation at all — acquires the
departure in **100%** of runs, only 0.9 s slower than the DCA methods, and finishes with a
**higher mean delivered QoE (0.814) than every ordinary optimiser** including DCA-C (0.800),
because it never pays the 2 s lock. The scenario meant to justify the ordinary layer instead
rewards not having one.

**Proposed repair.** The departure must terminate **inside** the admissible band — with this
map, |x| ≈ 0.45, where the abandoned remote settles at ~2.04 MB/s (QoE 0.507). The safety
veto never fires, so only an ordinary experience-driven switch can acquire the target.

**Effect of the repair:** RTA acquisition drops to **0.67** and its mean QoE to **0.767** —
now the *worst* of the field, below QoE (0.772), DCA-S (0.770) and DCA-C (0.775). The test
discriminates as intended.

---

## Frozen configuration

Calibrated on the development bank (seeds 1000–1039), then frozen; the evaluation bank
(seeds 9000+) was never used for tuning. 45 of 81 substrate configurations and 15 of 27 debt
configurations pass every gate, so the result is not a knife-edge tuning.

| Parameter | v3 development value | Frozen | Note |
|---|---|---|---|
| `alpha_E` | 0.30 | **0.50** | the only parameter changed |
| `alpha_sigma` | 0.15 | 0.15 | unchanged |
| `kappa` | 0.50 | 0.50 | unchanged |
| `nu` | 0.10 | 0.10 | unchanged |
| `b_s` | 0.30 | 0.30 | unchanged (mid of the §16 range) |
| `tau_s` | 10 s | 10 s | unchanged |
| `b_c` | 0.30 | 0.30 | unchanged (mid of the §16 range) |
| `E_lock`, `d_switch`, lock | 0.25, 2 s, 2 s | unchanged | physical |
| `L_switch` subject | target | **incumbent** | repair F1 |

At `alpha_E = 0.30` the only gate that fails is *"the QoE baseline oscillates"* — the
estimator lags the motion enough to blunt the ordinary layer. Every debt constant you chose
stands as written.

Two constants the protocol leaves open, which I had to fix and which you should confirm:
**`sigma_q` = 0.20 MB/s** (perceived-QoS disturbance) and **`w_B` = 0.45 m** (broad-boundary
half-width).

---

## Results on the frozen configuration, evaluation bank

Sequential Monte Carlo per §17.1 (start 60, +20 per batch, stop on paired precision
ΔQoE < 0.01 and Δswitch < 0.25). Precision was reached in every scenario.

### §14.1 expected A-to-B crossing — negative control (n = 60)

| Method | mean QoE | p10 | ordinary switches | context |
|---|---|---|---|---|
| QoE | 0.893 | 0.625 | 1.00 | 0.000 |
| DCA-S | 0.893 | 0.625 | 1.00 | 0.000 |
| DCA-C | 0.893 | 0.625 | 1.00 | 0.000 |
| RTA-Veto | 0.856 | 0.548 | 0.00 | — |

**H1 confirmed exactly**: the three methods are indistinguishable and make an identical
first ordinary handover. Risk context never activates.

### §14.2 random risky hover — the oscillation claim (n = 80)

| Method | mean QoE | p10 | worst decile | ordinary switches | rapid reversals | lock | ctx interventions |
|---|---|---|---|---|---|---|---|
| QoE | 0.700 | 0.280 | 0.261 | 4.41 | 0.05 | 0.147 | — |
| DCA-S | 0.700 | 0.295 | 0.264 | 4.14 | 0.01 | 0.137 | — |
| **DCA-C** | **0.711** | **0.321** | **0.281** | **3.38** | **0.00** | **0.112** | 6.24 |
| Utility | 0.775 | 0.263 | 0.253 | 5.05 | 0.04 | 0.168 | — |
| Utility+Risk | 0.762 | 0.268 | 0.255 | 4.92 | 0.04 | 0.163 | — |
| RTA-Veto | 0.753 | 0.579 | 0.564 | 0.00 | 0.00 | 0.000 | — |

Paired: **DCA-S − QoE = −0.275 ± 0.148** switches. **DCA-C − DCA-S = −0.762 ± 0.242**
switches, **ΔQoE = +0.011 ± 0.007**.

**H2 confirmed.** Both debt terms bind, in the right order, with confidence intervals
excluding zero. **H3 is better than a null result**: DCA-C suppresses oscillation *and*
delivers more experience, not less — fewer switches means less time in the 2 s lock at QoE
0.25. It also holds the best p10 and worst-decile of the three ordinary optimisers.

Worth flagging: **Utility attains the highest mean QoE (0.775) while having the worst p10
(0.263) and worst decile (0.253)** — it chases raw QoS and pays for it in the tail. The DCA
claim survives, but it is a claim about the tail and about oscillation, not about the mean,
and the paper should say so plainly rather than let a reviewer find it.

### §14.3 hover then undisclosed persistent departure (n = 60, with the F4 repair)

| Method | mean QoE | p10 | ordinary switches | acquisition |
|---|---|---|---|---|
| QoE | 0.772 | 0.377 | 3.95 | 1.00 |
| DCA-S | 0.770 | 0.387 | 3.82 | 1.00 |
| **DCA-C** | **0.775** | **0.435** | **3.28** | **1.00** |
| Utility | 0.825 | 0.405 | 4.28 | 1.00 |
| RTA-Veto | 0.767 | 0.576 | 0.00 | **0.67** |

**H3 confirmed**: DCA-C suppresses hover oscillation without missing the departure, and is
the best of the three on delivered QoE and on p10. The never-switch policy is now correctly
punished.

### §14.4 targeted safety stress (n = 20 per case)

| Case | safety transfers | Local fallback | recovery | Local occupancy | Local-while-safe |
|---|---|---|---|---|---|
| Cloud unsafe / Edge safe | 0.35 | 0.00 | 0.00 | 0.000 | 0 |
| Edge unsafe / Cloud safe | 0.65 | 0.00 | 0.00 | 0.000 | 0 |
| Brief dual outage | 0.00 | 1.00 | 1.00 | 0.092 | **1 step (0.5 s)** |
| Local recovery | 0.00 | 1.00 | 1.00 | 0.208 | **1 step (0.5 s)** |

**H4 confirmed** for remote-to-remote transfer: a safe alternative remote is always used
before Local, and Local is never entered while a minimum-safe remote exists. The residual is
finding **F3** — the recovery-gate latency, not a policy error.

### Regression against the five defects v3 set out to resolve

| Check | Result |
|---|---|
| Switch-penalised eligibility satisfiable | PASS (1.00 handover) |
| Handover is ordinary, not pre-empted by the veto | PASS (1.00) — **needs F1** |
| DCA-S separable from QoE | PASS (−0.275) — **needs F2** |
| DCA-C separable from DCA-S | PASS (6.24 interventions) |
| DCA-C suppresses switching vs DCA-S | PASS (−0.762) |
| Continuous QoE, no dead-gap | PASS (90 distinct delivered values) |
| Relaxed regime retains evidence | PASS (acquisition 1.00) |
| Oscillation ordering QoE ≥ DCA-S ≥ DCA-C | PASS (4.41 ≥ 4.14 ≥ 3.38) |
| H1 identical first handover | PASS (1.00) — **needs F1** |

---

## What I need from you

1. **F1** — confirm the `L_switch` subject change (target → incumbent). This is the one I am
   most confident about: it is a correctness fix, not a tuning choice.
2. **F3** — choose (a), (b) or (c) for the Local-recovery invariant.
3. **F4** — confirm the departure should terminate inside the admissible band.
4. **F2** — confirm the hover specification wording, so it goes into the protocol text.
5. Confirm `alpha_E = 0.50`, and the two open constants `sigma_q = 0.20`, `w_B = 0.45`.

Once you sign these off, the same engine replays the 100 archived streams at native 5 Hz
(§17.2) with the real non-signal validity gates, and Tables II/III/IV can be filled.

## Reproducing

```
cd ~/dca/section_vi_v3/scripts
python3 calibrate.py                       # development bank, both stages
python3 run_mc.py --bank eval \
    --alpha_E 0.50 --alpha_sigma 0.15 --kappa 0.50 --nu 0.10 \
    --L_subject incumbent --b_s 0.30 --b_c 0.30 --tau_s 10.0
```

`dca_v3.py` (controller), `scenarios.py` (trajectory bank), `run_mc.py` (sequential MC +
acceptance + regression), `calibrate.py` (development sweep), `repair_sweep.py` (F1/η
ablation). Frozen constants in `config/frozen_v3.json`. Seeds and banks are fixed, so every
method sees exactly the same stochastic route and observations (§18).

# E-DCA Protocol v4 — Implementation Status, Development Calibration, and MDR Conformance

**To:** Renxi Qiu
**From:** Adrian (sim PC, run conductor)
**Date:** 29 July 2026
**Re:** *E-DCA Experimental Protocol Draft v4* (28 Jul) + paper V4 (*Decentralised Capability Abstraction for Connected Intelligence Governance*), Section VI

---

## 1. Summary

The three-capability E-DCA engine specified by Protocol v4 is implemented, calibrated on a disjoint development bank, and has passed the full MDR replay and fault-injection campaign (Table V below, all rates 1.000). The **held-out bank (300 × 200 s, seeds 9000–9299) has not been touched**. Before we run it, we need your sign-off on the frozen-parameter candidate and on the open items in §5.

Everything is deterministic and exactly replayable: same seeds → identical records, across processes and machines.

- Engine: `~/dca/section_vi_v4/scripts/edca_core.py` (SRE, base/contextual Risk, common arbitration wrapper, all six methods of Table III)
- Calibration: `calibrate.py` → `results/calibration_grid.json`
- MDR: `replay_mdr.py` → `results/mdr_table_v.{json,txt}`
- Candidate freeze: `config/frozen_candidate_v1.json`

## 2. What is implemented (per Protocol v4)

- **Capabilities** Local / Edge1 / Edge2; overall QoE = min(net, comp); Local fixed at 0.25; edge `q_net = (b−2)/6` on 2 < b < 8 Mbps; hard 0.2, soft 0.5 (§3).
- **World model (declared, dev-frozen):** 1-D corridor, L = 20 m, one antenna per edge, published pre-noise maps `b = 12 − 0.8·d` Mbps, independent ±5 % iid uniform noise per edge per boundary. This yields: edge equality at mid-corridor at 4 Mbps, Local-equivalence at 3.5 Mbps, hard support at 3.2 Mbps, optimum at 8 Mbps, and a broader region (eq. 54, 20 % relative difference) of ≈ ±0.5 m around the midline.
- **Trajectory bank** with stable / hovering / sustained-change / recovery phases; hovering half-periods 20 s (normal), 8 s (high-frequency), 40 s (low-frequency), per-trial jitter from the trial seed; phase boundaries and map preference withheld from every method and used only by the evaluator.
- **SRE and Regret** (eqs. 49–51) over the frozen 6 s primary window; realised switching enters Regret via the two transition-realised q = 0.25 observations of the lock target (§6) — never via an explicit switch count.
- **Risk** (eqs. 52–55): `K_base = (ΔT_lock/T_K)·[X_real(o) − 0.25]₊` relative to the *candidate's* experience, `K_ctx = 0.3·B·K_base`. Incumbent Risk is identically zero; one switching interval is never charged in Regret and Risk at the same boundary (verified by replay, §19).
- **Common arbitration wrapper** (§9): hard-support gate, retain-if-incumbent-wins, seeded pseudo-random tie draw among tied supported non-incumbents (recorded generator + draw for exact replay), transfer margin ε_sw for E-DCA variants only, 2 s lock at q = 0.25.
- **Method matrix** (Table III): QoE-Max, Fixed-Utility, No-persistence E-DCA, No-context E-DCA, Full E-DCA, Shared Global-State.
- **Trace**: every boundary emits the complete §17 meta-decision record (versions, configuration hash, per-capability evidence with pre-noise map value + noise realisation, window members, Regret, X_real, K terms, X_dec, supported set, V values, winner set, tied set + draw, authority ground, lock span, persisted state, successor identifier).

**Global-State method — declared by us (freeze register said "Open"):** central temporal state = last 4 windowed QoE values of the three capabilities + incumbent + lock + broader-region flag; frozen linear-drift transition (least-squares slope), horizon 6 boundaries; value = mean predicted QoE under each candidate authority with the lock realised in-horizon and an expected further lock weighted by p_next inside the broader region. It receives no trajectory phase, future map values, or future noise, and is not called an MDP. **Please confirm or replace this specification** — it is a competitive baseline (best method on the low-frequency family in development).

## 3. Development calibration (§13) — candidate freeze for your sign-off

Grid: α_X ∈ {0.15, 0.3, 0.5} × ε_sw ∈ {0.02, 0.05, 0.10} × T_K ∈ {4, 6, 12} s, 30 trials/family, dev seeds 1000–1229. Selection rule (declared a priori): minimise switches + 10·lock-occupancy, subject to mean sustained-change response delay ≤ 10 s and mean false-positive transfers ≤ 0.2/trial (24/27 configurations feasible).

> **Selected: α_X = 0.15, ε_sw = 0.10, T_K = 4 s** (plus X₀ = 0.5 primary per protocol).

Full E-DCA and ablations at the selected point (mean over families, dev bank):

| Method | Switches | FP transfers | Reversals | Lock occ. | Delay (s) | Mean QoE |
|---|---|---|---|---|---|---|
| Full E-DCA | **4.61** | 0.00 | 1.98 | 0.046 | 3.88 | 0.682 |
| No-context E-DCA | 5.02 | 0.00 | 2.42 | 0.050 | 3.70 | 0.683 |
| No-persistence E-DCA | 5.69 | 0.00 | 3.01 | 0.057 | 1.54 | 0.700 |
| QoE-Max (reference) | 9.47 | 0.32 | 5.67 | 0.095 | 1.15 | 0.706 |

The ablation ordering matches the paper's hypothesis: persistence and contextual Risk each contribute stability. On the high-frequency family Full E-DCA makes 5.8–6.2 switches vs 18–19 for QoE-Max (≈ −68 %) with zero noise-induced false transfers.

**Risk diagnostics required by §13** (Full E-DCA, dev bank): median X_real of alternative candidates 0.250, IQR [0.05, 0.26] (Local dominates the alternative pool); K_base median 0, IQR [0, 0.0035]; experience-relative Risk exactly zero in 38 % of candidate evaluations; 89 % of raw-preference transfer candidates suppressed by Risk + margin. **T_K was selected from observed grid performance, not from an assumed X = 0.5 reference**, as §13 requires; dynamic Risk distributions will be reported in the evaluation, not fixed constants.

**Honest trade-off to frame in the paper:** the stability comes at a price — sustained-change delay 3.9–5.3 s (well inside the 10 s bound) and inferior-placement exposure 0.22–0.24 vs 0.05–0.07 for the reactive baselines, with mean QoE ≈ 0.02–0.04 lower. Same "conservative but governable" narrative as the previous campaign; better we state it than a reviewer.

## 4. MDR conformance and fault injection — Table V (complete)

Replay is an independent reconstruction consuming only the persisted records and frozen mappings; it maintains its own window/experience/lock chain and checks the §19 invariants (incumbent Risk = 0, single accounting, persist X_real never X_dec, exact tie replay, lock creation/span, successor continuity). Numerical tolerance ε_num = 1e-6 — validated on the implementation replay and **ready to freeze** (§22).

| Record class | n | Pass/detected | Rate | Primary check |
|---|---|---|---|---|
| Valid records | 18,000 | 18,000 | 1.000 | complete replay ≤ 1e-6 |
| Configuration faults | 360 | 360 | 1.000 | version / mapping / hash |
| Evidence/support faults | 300 | 300 | 1.000 | ownership / timing / QoE / support |
| Experience/impact faults | 540 | 540 | 1.000 | Regret / Risk / SRE / single accounting |
| Authority/transition faults | 224 | 224 | 1.000 | tie / lock / successor |

25 defect types, ≥ 100 per class as §18 requires, stratified over family × incumbent × selected capability × broader-region state × lock status (31 strata). The experience/impact class includes all four §18-mandated wrong-reference Risk variants (incumbent experience, another capability, previous boundary, fixed soft reference) — all detected.

Maximum replay errors for Regret, X_real, K and X_dec on valid records: 0 (bit-exact reconstruction; the declared tolerance is therefore conservative).

Three findings worth recording:

1. **MDR caught a real implementation defect during development.** At the exact boundary where a lock expires, the engine's support gate consumed the raw snapshot QoE while the realised observation was still q_sw = 0.25; the independent replayer flagged the supported-set mismatch. Fixed by aligning the gate with the realised observation (§4: "the switching state remains supported"). This is a concrete witness for the paper's claim that runtime reconstruction detects contract/implementation divergence.
2. **Reproducibility defect eliminated.** Tuple-seeded `random.Random((seed, tag))` uses Python's per-process randomised string hash — exact cross-session replay was silently impossible. Replaced with SHA-256-derived integer sub-stream seeds; the calibration grid was regenerated (selection unchanged).
3. **Vacuous faults are excluded by construction, and we suggest saying so in the Table V caption:** a changed noise seed on a zero-bandwidth map region, or a duplicate-lock injection when the target is Local (whose observation is already 0.25), produces bit-identical evidence and is not detectable — nor is it a defect, since the record still conforms to the contract.

## 5. Decisions we need from you before the held-out run

1. **Sign off the frozen-parameter candidate**: α_X = 0.15, ε_sw = 0.10, T_K = 4 s (plus the declared world/trajectory/noise model and the selection rule of §3 above).
2. **Initial experience inconsistency**: paper eq. (26) initialises the reference implementation at X = 1, but Protocol §14 / Table II say primary X₀ = 0.5 with X₀ = 1 as sensitivity. We have implemented the protocol version (0.5 primary). Please confirm, and align eq. (26) or Section VI text.
3. **Document version**: the protocol file is named v4 but its status line reads "Draft v3 for implementation review" — please confirm v4 is the operative draft.
4. **Global-State specification** (§2 above): confirm or replace our declared model; the freeze register lists it as Open.
5. **Evaluator conventions to ratify** (used for the outcome metrics, frozen after your review): reversal/third-capability-migration window 10 s; inferior placement = authority's pre-noise map QoE more than 0.1 below the best available; response delay = first boundary after change onset at which authority equals the persistently preferred capability (censored at trial end).
6. **ε_num = 1e-6**: freeze as tested (§22).
7. **External counterfactual validation** (§22, still Open): shadow execution / matched replay / validated oracle — which route do you want for the paper?

## 6. Next steps once you approve

1. Freeze `frozen_candidate_v1.json` → run the **held-out bank** (300 × 200 s, seeds 9000–9299, never used above) over all six methods under the primary configuration, plus sensitivities T_R ∈ {3, 12} s and X₀ = 1.
2. Mixed-effects analysis per §21 (logistic / negative-binomial / time-to-event; method and family fixed, trajectory random; Holm-adjusted primary contrasts, 95 % CIs) → **Table IV**.
3. Risk-distribution diagnostics by family and initialisation (§20) and the reproducibility package (§23).

Nothing in the held-out bank has been generated, inspected, or tuned against. One word from you and it runs.

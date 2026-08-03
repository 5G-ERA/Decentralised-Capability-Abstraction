# Development results, 3 Aug 2026 — noise ±10/±20% + remaining paper results at ±5%

Two studies, both on the development bank. A typeset report of the same content
can be rebuilt at any time with `scripts/make_noise_report.py`, which reads only
the CSVs listed below.

- **Part A** (below): noise robustness ±10% / ±20%.
- **Part B** (end of file): Table II, six-method Table III, §7.3 suppression
  attribution, §11 counterfactual-horizon freeze evidence, Table V-B successor
  witness — all at the primary ±5%. Table IV and V-A stay blocked by the §23
  held-out gate.

## PART A — noise robustness ±10% / ±20%

Answers the supervisor request: *"we can also set the noise level to +-10% and
+-20% to see how does it performs"*. Protocol v7 §8 stopped at ±10%, so ±10% is a
re-run and ±15/20% are new. Development bank only; held-out 9000–9299 untouched.

**Run:** `python3 scripts/run_noise_robustness.py --n 30 --check` (2,700 runs, 9 s,
deterministic) → `results/noise_robustness{,_pooled}.csv`, `..._trials.json`,
`seed_manifest_noise.csv`, `figures/noise_robustness_v7.png`.
`--check` re-verifies that the {0, 5, 10}% cells reproduce `speed_sweep.csv`
exactly — they do. Then `scripts/diag_dauth_runs.py` →
`results/d_auth_episode_decomposition.csv`.

Design: three frozen Option-A families (T_half 40/20/4 s) × noise
{0, 5, 10, 15, 20}% × 6 methods × 30 matched trials (seeds 3000–3029 shared with
the speed sweep; the noise rng is consumed identically at every level, so the
levels are rescalings of the same draws). Frozen candidate parameters unchanged
(α_X 0.15, ε_sw 0.10, T_K 4, W_R 6, X0 0.5, hover_amp 0.6 m). No controller code
was touched — only the simulator's noise level.

## Finding 1 — operational outcomes degrade gracefully; the E-DCA gap widens

Pooled {40, 20, 4} s, full E-DCA vs QoE-Max:

| noise | switches | fp_cf transfers | mean QoE | delay (s) |
|---|---|---|---|---|
| ±5%  | 1.00 vs 13.16 | 0.00 vs 8.91 | 0.6713 vs 0.6685 | 1.50 vs 0.54 |
| ±10% | 1.04 vs 12.96 | 0.03 vs 7.84 | 0.6676 vs 0.6642 | 1.05 vs 0.46 |
| ±20% | 4.38 vs 12.69 | 1.20 vs 6.49 | 0.6546 vs 0.6520 | 1.07 vs 0.47 |

Fixed-utility degrades faster than E-DCA (switches 3.56 → 6.44, fp_cf 0.18 → 2.27),
so the experience/risk machinery — not the utility subtraction alone — is what
absorbs the noise. Response delay stays an order of magnitude inside the 10 s bound
at every level; inferior-placement exposure actually *falls* for E-DCA with noise
(0.087 → 0.069) because it starts moving.

## Finding 2 — ⚠️ D_auth (Table IV primary endpoint) INVERTS between ±10% and ±15%

Pooled D_auth, full E-DCA vs QoE-Max: ±5% 0.0004 vs 0.0196 (50× better) · ±10%
0.0329 vs 0.0413 (still better) · **±15% 0.1220 vs 0.0585** · **±20% 0.1426 vs
0.0698** (2× worse).

Mechanism (from `d_auth_episode_decomposition.csv`), at ±20%:

| method | D_auth | disagreement episodes/trial | mean episode length (s) |
|---|---|---|---|
| QoE-Max | 0.0698 | 7.69 | 1.81 |
| Full E-DCA | 0.1426 | 2.30 | 12.40 |

E-DCA has **3.3× fewer** divergence events but each one *latches* (persistence
holds the state, the margin defends it). D_auth measures exposed time, so it
rewards a method whose noise-free reference is itself churning and penalises one
whose reference is flat. Internal confirmation: no-persistence has *lower* D_auth
than full E-DCA at ±20% (0.133 vs 0.143) while making *more* switches (4.62 vs 4.38).

Three options for Renxi (report recommends the first): (a) keep D_auth as primary
but report it paired with the episode rate and state the ±10% validity limit;
(b) re-specify the primary endpoint as the episode rate, D_auth demoted to
secondary exposure; (c) keep the spec and confine the operational claim to λ ≤ 10%.

## Finding 3 — the collapsed Table III ablation ordering re-emerges under noise stress

The 30-Jul Option-A re-run left full = no-context = no-persistence = 1.00 switches
in every cell. From ±15% up the **persistence** ablation orders correctly in all
three families (20% cells — low 3.07 vs 3.20, normal 4.93 vs 5.27, high 5.13 vs
5.40). The **context** ablation still does not separate anywhere: `edca_no_context`
is numerically identical to `edca_full` in every cell at every noise level, i.e.
K_ctx changes no decision on this corridor bank. Suggestion: add a ±20% stress row
to Table III (restores the persistence contrast without touching the primary spec)
and treat K_ctx inertness as a stated design fact of the bank, not a noise artefact.

## Freeze-register note

`noise_level` is part of `config_hash`, so the ±15/20% cells carry a different hash
from the primary 5% runs by construction. These are development sensitivity
analyses; the frozen primary specification is unchanged.

---

# PART B — remaining paper results at the primary ±5%

All development bank, held-out 9000–9299 untouched, frozen candidate parameters
(config_hash `4dd36c4427c85b3c`).

## Table II + Table III (§7.7, contract §27)

`scripts/run_table_iii.py --n 30` → `results/table_ii_design.csv`,
`development_summary.csv` (+ `_trials.json`, `seed_manifest_table_iii.csv`).
Dev seeds 1000–1029 / 1100–1129 / 1200–1229, native Option-A families, 6 methods,
full §7.1 outcome set per family **and pooled**. Previously Table III existed only
as a 4-column console dump for 2 methods.

Pooled: full E-DCA 1.00 switches / 0.00 fp_cf / QoE 0.6761 / delay 1.53 s /
inferior 0.087 vs QoE-Max 12.73 / 8.64 / 0.6736 / 0.57 s / 0.034; global-state
12.41 / 8.20 (it does not suppress churn). D_auth 0.0005 vs 0.0092.

## §7.3 suppression attribution — **mechanisms are redundant, not additive**

`scripts/run_suppression_attribution.py --n 30` → `suppression_attribution.csv`
(+ per-boundary json). Per-boundary controlled replay of the persisted §17
records with individual mechanisms disabled; no re-simulation, no leakage.

2,555 suppressed boundaries of 2,645 raw-preference transfers (96.6%). Pooled:

| mechanism | released when removed (P_c) | sufficient alone (S_c) |
|---|---|---|
| persistence | 0 (0.0%) | 1042 (40.8%) |
| K_base | 4 (0.2%) | 1288 (50.4%) |
| K_ctx | 0 (0.0%) | 274 (10.7%) |
| margin | 367 (14.4%) | 1710 (66.9%) |
| warmup / support | 0 | 0 (structurally zero — see report §6) |
| **no single mechanism releases** | **2188 (85.6%)** | |

This is the direct explanation of the flat ablation ordering in Table III: at
85.6% of suppressed boundaries removing any one layer changes nothing because
another still holds. Per family, the margin carries low_freq (43.3% released when
removed) and is fully redundant in high_freq (0.0% released, 100% sufficient alone).
Support-gate diagnostic: the gate removed the globally-best capability from the
table at 12 / 17,910 unlocked boundaries (0.1%).

## §11 counterfactual horizon — freeze H = 6 s

`scripts/run_cf_horizon.py --n 30` → `counterfactual_horizon_sensitivity.csv`.
H ∈ {3, 4, 6, 8, 12} s. All four substantive claims hold at every H (E-DCA fp_cf <
QoE-Max, ≤ fixed-utility; the fn trade-off runs the other way; global-state within
15% of QoE-Max). Fixed-utility fp_cf drifts 0.21 → 1.60 as H grows (12 s reaches
into the next crossing) → **freeze 6 s; 4–8 s equivalent; avoid 12 s.**

## Table V-B controlled successor witness (§29.2, §33–41)

`scripts/run_table_v_b.py` → `table_v_b_successor_witness.csv`,
`table_v_b_worst_case.csv`, `table_v_b_schemas.json` (projection versions +
source sha256 + the full witness histories). Worst case across the three
witnesses:

| representation | selection | grounds | successor | Full MDR | max #succ |
|---|---|---|---|---|---|
| 1. Scalar QoE/utility | Pass | Unresolved | Ambiguous | Unresolved | 3 |
| 2. Utility interface-complete | Pass | Pass | Pass | **Pass** | 1 |
| 3. Global-state native | Pass | Unresolved | Pass | Unresolved | 1 |
| 4. Full E-DCA | Pass | Pass | Pass | **Pass** | 1 |

Scalar: all three admissible successors alias onto the same delivered QoE 0.25
(count = 3) — exactly the aliasing §40 targets. Global-state resolves the
successor (it carries next incumbent + next lock state) but has no
capability-owned evidence, mapping version or support ground → grounds Unresolved.
**Utility interface-complete reaches Full MDR**, which per the §36 fairness rule
*supports* the DCA claim (resolvability comes from interface completeness, not
from banning utility) — the paper must argue this explicitly or a reviewer will
read it as a counterexample.

Construction note: the witness evidence is set directly (edge QoE 0.21/0.22
retain, 0.90/0.22 transfers) rather than sampled from a corridor position,
because b(Edge1)+b(Edge2) = 8 Mbps means at least one edge always beats Local's
0.25, so no sampled boundary yields a retain-Local case every method agrees on.
Margins are wide enough that all four native rules pick the same capability —
asserted at construction, so "selection: Pass" is verified, not imposed.

## Still blocked

Table IV and Table V-A are held-out results; the §23 gate forbids touching seeds
9000–9299 until pre-freeze is complete and the parameters are signed. Pre-freeze
is now complete on the development side (§7.1–7.2 sweep+crossover, §7.5 margin
boundary, §7.3 attribution, §11 horizon, Table II, Table III, Table V-B).
Outstanding decisions for Renxi are listed in §10 of the PDF.

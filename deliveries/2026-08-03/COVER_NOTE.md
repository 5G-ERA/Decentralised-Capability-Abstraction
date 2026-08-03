# E-DCA v7 — development results, 3 August 2026

Dear Renxi,

Both requests are done. Everything is on the development bank; the held-out bank
(seeds 9000–9299) is still untouched and unexamined.

**Main document: `EDCA_v7_dev_results_2026-08-03.pdf`** (Part A = the noise
extension, Part B = the remaining paper results at ±5%).

## Part A — noise at ±10% and ±20%

±10% already existed in the v7 §8 grid, so I added ±15% and ±20%. Three frozen
families × five noise levels × six methods × 30 matched trials, same seeds and
same noise draws rescaled, so the {0, 5, 10}% cells reproduce the existing speed
sweep bit-for-bit (verified automatically).

1. **Operationally E-DCA holds and the gap widens.** At ±20%: 4.38 switches vs
   12.69 (QoE-Max) and 13.61 (global-state), 1.20 counterfactually-unjustified
   transfers vs 6.49, marginally better mean QoE, response delay 1.07 s against a
   10 s bound. Fixed-utility degrades faster than E-DCA, so it is the
   experience/risk machinery — not the utility subtraction — absorbing the noise.

2. **⚠️ D_auth, the Table IV primary endpoint, inverts between ±10% and ±15%.**
   Full E-DCA vs QoE-Max: 0.0004 vs 0.0196 at ±5%, 0.033 vs 0.041 at ±10%, then
   0.122 vs 0.059 at ±15% and 0.143 vs 0.070 at ±20%. Decomposing D_auth into
   episodes × duration shows why: at ±20% E-DCA diverges from its own noise-free
   run in 2.30 episodes per trial against QoE-Max's 7.69 — **3.3× fewer events** —
   but each lasts 12.4 s instead of 1.8 s, because persistence latches the
   divergence and the margin defends it. D_auth measures exposed time, so it
   rewards a method whose noise-free reference is already churning. This needs a
   decision from you (see below), and it has to be settled before the held-out run
   because it changes the Table IV specification.

3. **Useful side effect:** the collapsed ablation ordering re-emerges under noise
   stress. From ±15% the persistence ablation orders correctly in all three
   families. The context ablation still does not separate anywhere — K_ctx changes
   no decision on this bank at any noise level.

## Part B — remaining results at the primary ±5%

- **Table II** and a proper **Table III** for all six methods, generated into CSV
  from the frozen configuration (no manual transcription, per §25–31).
- **§7.3 suppression attribution.** Of 2,645 raw-preference transfers, 2,555 are
  suppressed. The mechanisms turn out to be **redundant rather than additive**:
  removing any single one releases almost nothing (margin 14.4%, K_base 0.2%,
  the rest 0.0%), yet three are individually sufficient to suppress (margin 66.9%,
  K_base 50.4%, persistence 40.8%); at 85.6% of boundaries no single removal
  changes the outcome. This is the direct explanation of the flat ablation
  ordering in Table III, and I think it belongs in the paper as a finding.
- **§11 counterfactual horizon.** All four substantive claims hold for H ∈ {3, 4,
  6, 8, 12} s; fixed-utility's false-positive count drifts as H grows because a
  12 s window reaches into the next crossing. Recommendation: **freeze H = 6 s**.
- **Table V-B controlled successor witness**, implemented to §33–41 with four
  versioned projections (each carrying a hash of its own source). Worst case:
  scalar = Unresolved (all three admissible successors alias onto the same
  delivered QoE 0.25, count = 3); global-state native = Unresolved (it resolves
  the successor but keeps no capability-owned evidence, mapping version or support
  ground); utility interface-complete = **Full MDR Pass**; full E-DCA = Pass.
  Per the §36 fairness rule the row-2 pass **supports** the DCA claim —
  resolvability comes from interface completeness, not from banning utility — but
  the paper should say so explicitly, otherwise a reviewer will read it as a
  counterexample.

## Still blocked

Table IV and Table V-A are held-out results and the §23 gate gives no room until
pre-freeze is complete and the parameters are signed. Development-side pre-freeze
is now complete: §7.1–7.2 sweep and crossover, §7.5 margin boundary, §7.3
attribution, §11 horizon, Table II, Table III, Table V-B.

## Decisions I need from you

1. Sign α_X = 0.15, ε_sw = 0.10, T_K = 4, or replace them.
2. **The D_auth question.** (a) Keep it primary but report it paired with the
   episode rate and state a ±10% validity limit — my recommendation; (b)
   re-specify the primary endpoint as the episode rate of authority divergence,
   D_auth demoted to secondary exposure; (c) keep the specification and confine
   the operational claim to λ ≤ 10%.
3. Confirm H = 6 s for the counterfactual convention.
4. Table III framing given the redundancy result — and whether to add a ±20%
   stress row, which restores the persistence contrast without touching the
   primary specification.
5. Confirm the Table V-B reading of row 2.
6. Two carry-overs: the paper's eq 26 still initialises X = 1 while the protocol
   and Table II use X0 = 0.5 primary; and the v7 docx header still says "Draft v3
   for implementation review".

Everything in this folder is deterministic — I re-ran all five artefact sets and
they are byte-identical. `README_CONTENTS.md` lists the files.

Best,
Adrian

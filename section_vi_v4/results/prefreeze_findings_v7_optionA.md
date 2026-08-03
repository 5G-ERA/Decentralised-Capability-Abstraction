# Option A re-run — hover amplitude 0.6 m (v7 feasibility decision, 30-jul-2026)

Renxi adopted **Option A** of the 30-jul feasibility note: hovering amplitude
0.6 m for ALL families, labelled T_half = 4 s high family and the contractual
2-s lock kept. This document records the deterministic development-bank
regeneration that decision requires (grid + speed sweep + margin boundary +
s7.4 re-verification). Held-out seeds 9000-9299 remain untouched.

Engine: `edca_core.py` — `hover_amp: 0.6` added to the candidate params
(config_hash therefore changes, as it did for noise_level); the legacy
1-2 m amplitude draw is STILL consumed from the trial RNG, so all other latent
trajectory quantities are bit-identical to the pre-Option-A runs.
Families now `{low 40, normal 20, high 4}` s (extreme 3 s = simulation-only
diagnostic). The s3 naming point stands in code comments: the labelled T_half
is the full sine period, crossings every T_half/2; paper wording choice
((i) vs (ii)) is Renxi's, numbers unaffected.

Seeds: grid/dev 1000-1229, sweep 3000-3029, margin 4000-4029. n=30/cell,
primary noise 5%. New script `measure_motion.py` (motion demand) is now part
of the package; its 0.6 m rows reproduce the feasibility note exactly
(4 s: mean |v| 0.61, worst peak 1.10 m/s, peak acc 2.03 m/s² — drivable;
3 s marginal at 1.47 m/s, keep simulation-only).

## 1. Re-grid (s13) on families {40, 20, 4} at 0.6 m

- alpha_X = 0.15 and T_K = 4 **confirmed** (unchanged from 29-jul).
- 27/27 configs feasible (delay <= 10 s, fp <= 0.2 — all delays now <= 1.6 s,
  fp ~0).
- The objective is FLAT in eps_sw: 0.05 and 0.10 tie exactly (1.00 switch,
  lock 0.010). The script's min() picks 0.05 by iteration order; the candidate
  config **retains eps_sw = 0.10** (tie -> retain incumbent), documented here.
  The 29-jul concern "0.10 sits at the grid edge" dissolves: an interior value
  now ties it.

## 2. Margin boundary (s7.5) at eps in {0.05, 0.10, 0.12, 0.15}

Full E-DCA is indistinguishable across the whole eps range at 0.6 m:
1.00 switch, 0 reversals, delay 1.4-1.6 s, D_auth <= 0.002, all bounds OK,
in every family including high 4/6/8 s. Only edca_no_persistence at eps=0.05
shows any oscillation left (2.9 sw low_freq / 1.9 normal).
**The 29-jul recommendation (0.12 primary) was an artefact of the drawn 1-2 m
amplitude and is moot; eps_sw = 0.10 is now fully defensible** (and even 0.05
changes nothing for the full method).

## 3. Speed sweep + crossover (s7.1-s7.2) at 0.6 m

Paired dQoE of Full E-DCA vs QoE-Max (same latent trajectory + noise):

| T_half | rho_L | dQoE (±sd)        | dSwitches | QoE-Max sw | beneficial share | Full delay s | D_auth full / qoe_max |
|-------:|------:|-------------------|----------:|-----------:|-----------------:|-------------:|-----------------------:|
|  3 s   | 0.67  | **+0.021 ± 0.004** | −26.4    | 27.4       | 10.2%            | 1.43 | 0.000 / 0.086 |
|  4 s   | 0.50  | **+0.021 ± 0.004** | −27.4    | 28.4       | 9.5%             | 1.36 | 0.000 / 0.040 |
|  6 s   | 0.33  | **+0.019 ± 0.003** | −23.9    | 24.9       | 13.3%            | 1.60 | 0.001 / 0.090 |
|  8 s   | 0.25  | **+0.015 ± 0.006** | −14.3    | 15.3       | 8.0%             | 1.53 | 0.000 / 0.022 |
| 20 s   | 0.10  | −0.004 ± 0.003    | −5.5     | 6.5        | 93.8%            | 1.56 | 0.000 / 0.009 |
| 40 s   | 0.05  | −0.009 ± 0.005    | −3.6     | 4.6        | 86.2%            | 1.56 | 0.001 / 0.010 |

(beneficial share = fraction of QoE-Max transfers with positive matched
counterfactual net benefit, 6-s candidate horizon.)

Findings:

1. **D_auth primary endpoint is RESCUED.** Full E-DCA's authority is now
   noise-invariant (D_auth 0.000-0.001 at every T_half) while QoE-Max churns
   (0.009-0.090). Pooled over the adopted families {40, 20, 4}:
   Full ~0.0003 vs QoE-Max ~0.020 — the 29-jul pooled FAILURE inverts into a
   decisive pass. Mechanism: at 0.6 m the E-DCA decision pattern (one
   sustained-change transfer) is identical with and without noise;
   memoryless QoE-Max still echoes every noise draw.
2. **Crossover moved in E-DCA's favour**: E-DCA now WINS mean QoE at
   T_half <= 8 s and loses only −0.004/−0.009 at 20/40 s (worst case was
   −0.042 at the drawn amplitude).
3. **s7.4 re-verification at high = 4 s: 2 of 3 criteria hold, 1 weakens.**
   (i) measurable QoE-Max oscillation: PASS (28.4 sw, 27.4 reversals);
   (iii) E-DCA responsive to sustained change: PASS (delay 1.36 s);
   (ii) transfers still beneficial: **WEAKENED** — only 9.5% of QoE-Max
   transfers are counterfactually beneficial (was 36% at the drawn
   amplitude). As the feasibility note's side-effect (ii) anticipated, the
   family now stresses false-transfer suppression almost purely; genuine
   transfer discrimination lives in the 20/40 s families (86-94% beneficial).
   Decision for Renxi: accept the re-characterised family (recommended:
   the two roles are complementary across the family set) or reword s7.4.
4. **Ablation separation collapses at 0.6 m**: full = no-context =
   no-persistence = 1.00 switch at EVERY T_half (eps=0.10), and even
   fixed_utility is near-floor (1.0-5.3). The 29-jul dev ordering
   (full 4.61 < no-ctx 5.02 < no-pers 5.69) no longer exists on the
   principal families. The clean contrast is now
   risk-bearing (all ~1 sw) vs experience-free maximisers
   (QoE-Max 28.4, global_state 27.8 sw at 4 s). Table III's
   ablation-ordering hypothesis needs either (a) reframing to
   "any experience-relative Risk term suppresses churn; ablations differ in
   D_auth/delay margins only", or (b) a harder supplementary cell
   (extreme 3 s, or the drawn-amplitude condition as a simulation-only
   stress row) where the ordering re-emerges. Renxi's call.
5. global_state (the declared central predictor) tracks QoE-Max almost
   exactly (27.8 sw, D_auth 0.093 at 4 s) — it does not suppress churn;
   useful comparator contrast for the paper.

## 4. MDR smoke check

Valid-record replay with the 0.6 m engine: 15/15 trials clean, 3000 records,
0 violations; injected-fault smoke sample 100% detected. Full Table V
regeneration deferred to freeze time as before.

## 5. Regenerated artefacts (all dev-bank, deterministic)

results/: calibration_grid.json, dev_matrix_selected.{json,txt},
speed_sweep.csv, speed_sweep_trials.json, crossover.csv, margin_boundary.csv,
motion_feasibility.csv, seed manifests; figures/crossover_v7.png.
scripts/: measure_motion.py added; amp_override plumbed through all runners
and replay_mdr.py. config/frozen_candidate_v1.json: hover_amp 0.6 + updated
trajectory description (config_hash changes accordingly; regenerate the
frozen hash at s22 freeze as already planned).

## 6. Still pending before freeze (unchanged list)

s7.3 suppression attribution; s11 counterfactual horizon freeze; V-B
successor witness (4 projections); Table III 6-method publication CSVs
(development_summary.csv et al.); then s22 freeze + hash -> held-out.

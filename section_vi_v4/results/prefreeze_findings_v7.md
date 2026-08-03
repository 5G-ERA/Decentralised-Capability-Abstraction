# Pre-freeze development findings — Protocol v7 §7.1/§7.2/§7.5

Date: 29-jul-2026. Dev bank only (sweep seeds 3000-3029, margin seeds 4000-4029;
held-out 9000-9299 untouched). Frozen-candidate params αX=0.15, T_K=4, base
ε_sw=0.10; primary noise 5%; n=30 matched trials per cell. Counterfactual
convention: 6-s horizon, lock realised on switch path (CANDIDATE, to freeze §11).

Files: speed_sweep.csv, speed_sweep_trials.json, crossover.csv,
margin_boundary.csv, seed manifests, figures/crossover_v7.png.

## 1. Speed sweep + crossover (§7.1–§7.2)

Paired ΔQoE of Full E-DCA vs QoE-Max (same latent trajectory + noise replicate):

| T_half | ρ_L  | ΔQoE (±sd)      | Δswitches | QoE-Max sw / rev | Full delay s |
|-------:|-----:|-----------------|----------:|------------------|-------------:|
|  3 s   | 0.67 | −0.008 ± 0.021  | −14.3     | 22.3 / 20.5      | 3.1 |
|  4 s   | 0.50 | **+0.001 ± 0.016** | −18.9  | 27.6 / 23.9      | 2.5 |
|  6 s   | 0.33 | −0.011 ± 0.012  | −20.8     | 25.7 / 14.5      | 5.1 |
|  8 s   | 0.25 | −0.017 ± 0.016  | −12.1     | 17.8 / 13.0      | 4.6 |
| 20 s   | 0.10 | −0.042 ± 0.022  | −4.0      | 7.3 / 4.4        | 4.7 |
| 40 s   | 0.05 | −0.020 ± 0.013  | −0.03     | 4.4 / 0.4        | 2.9 |

- **Crossover confirmed**: the QoE disadvantage shrinks monotonically as
  oscillation severity grows and REVERSES at T_half ≈ 4 s (ρ_L = 0.5), where
  Full E-DCA matches QoE-Max on QoE while cutting switches −69%. Renxi's
  hypothesis in §7.1 holds. Worst case for E-DCA is the NORMAL family (20 s):
  −0.042 QoE bought with only −4 switches.
- **8 s is NOT the most demanding high-frequency condition**: QoE-Max
  oscillation peaks at 4 s (27.6 switches vs 17.8 at 8 s). Per the §7.4
  criteria (measurable QoE-Max oscillation ✓, transfers still beneficial —
  36% of QoE-Max transfers counterfactually beneficial at 4 s vs 19% at 6 s ✓,
  E-DCA responds to sustained change: delay 2.5 s ✓) **T_half = 4 s is the
  recommended high-frequency family**; 6 s is defensible but less demanding
  on the beneficial-transfer criterion.
- **⚠️ D_auth warning (load-bearing for Table IV)**: Full E-DCA beats QoE-Max
  on authority disagreement only at 3 s (0.072 vs 0.098) and 6 s (0.046 vs
  0.087). At 4/8/20/40 s QoE-Max is MORE noise-deterministic (e.g. 0.007 vs
  0.033 at 20 s): far from the boundary the memoryless method repeats itself,
  while persistence makes one divergent decision echo for many boundaries.
  Pooled over the proposed families {40, 20, 4}: Full ≈ 0.038 vs QoE-Max
  ≈ 0.020 → **the primary superiority endpoint (D_auth) would FAIL as pooled**;
  with high = 6 s it is ≈ a tie (0.032 vs 0.032). The primary claim needs
  either (a) hovering-conditioned analysis, (b) a different primary population,
  or (c) re-specification — decision belongs to Renxi, NOT to family shopping.
- False negatives (missed beneficial transfers) concentrate exactly where
  E-DCA is conservative: full E-DCA 8.4–10.0 FN episodes/trial at 6–8 s vs
  0–0.03 for QoE-Max — this is the QoE price mechanism, material for §7.3
  attribution.

## 2. Transfer-margin boundary check (§7.5)

ε_sw ∈ {0.10, 0.12, 0.15}, margin methods only, 5 families, D_auth vs own
noise-free run at the same ε. NO cell violates the declared bounds
(delay ≤ 10 s: max 7.5 s at ε=0.15; map-FP ≤ 0.2: all 0.000).

Full E-DCA, high-frequency families:

| family | ε | switches | reversals | delay | inferior | QoE | D_auth |
|--------|-----|------:|------:|------:|------:|------:|------:|
| high 8 | 0.10 | 6.97 | 4.90 | 3.7 | 0.209 | 0.669 | 0.051 |
| high 8 | 0.12 | 2.73 | 0.67 | 6.0 | 0.286 | 0.658 | 0.033 |
| high 8 | 0.15 | 2.17 | 0.10 | 7.2 | 0.301 | 0.652 | 0.023 |
| high 4 | 0.10 | 7.60 | 5.53 | 2.9 | 0.196 | 0.672 | 0.078 |
| high 4 | 0.12 | 5.30 | 3.30 | 4.7 | 0.243 | 0.664 | 0.055 |
| high 4 | 0.15 | 2.10 | 0.10 | 7.5 | 0.304 | 0.650 | 0.021 |

- §7.5's freeze rule ("freeze 0.10 only if larger margins violate bounds,
  reduce QoE unacceptably, or give no material stability gain") is **NOT
  auto-satisfied**: larger margins violate no declared bound and DO give a
  material stability gain (switches −60–70%, reversals ≈ eliminated, D_auth
  halved at high frequency).
- The cost is real and monotone: sustained-change delay grows to 6–7.5 s
  (margin to the 10-s bound shrinks; sensitivity T_R=12 could breach),
  inferior-placement exposure rises 0.20 → 0.30, QoE −0.01…−0.02.
- **Recommendation to put to Renxi**: ε_sw = 0.12 as primary candidate
  (halves oscillation vs 0.10 at high frequency, keeps delay ≤ 6.1 s and
  QoE loss ≤ 0.011, improves D_auth), with 0.10 retained as sensitivity;
  0.15 buys little more stability than 0.12 at ~1.2 s extra delay and the
  worst inferior exposure. If Renxi prioritises responsiveness/exposure,
  0.10 remains defensible — but the "no material gain" clause cannot justify
  it. Decision is his per the freeze register.

## 3. Consequences for the freeze checklist (§22)

- Families: low 40 / normal 20 / **high 4 s (dev-selected)** proposed;
  extreme 3 s optional diagnostic only.
- The frozen candidate αX=0.15 / T_K=4 was calibrated on the OLD families
  (20/8/40). If the high family moves to 4 s, the calibration grid should be
  re-checked on {40, 20, 4} before freezing (cheap: same grid, new families).
- config_hash: DEFAULT_PARAMS now includes noise_level (v7 §8 sweep support),
  so hashes of new runs differ from pre-29-jul traces. Regenerate the frozen
  configuration hash at freeze time as §22 requires anyway.
- Counterfactual horizon 6 s used here must be frozen (§11) before held-out.

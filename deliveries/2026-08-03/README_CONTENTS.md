# Contents — E-DCA v7 delivery, 3 August 2026

`COVER_NOTE.md` — the note to read first (summary + decisions requested).
`EDCA_v7_dev_results_2026-08-03.pdf` — the report. Part A: noise ±10/±20%.
Part B: remaining paper results at the primary ±5%.

Everything below is development bank. Held-out seeds 9000–9299 untouched.
Frozen candidate parameters unchanged throughout (α_X 0.15, ε_sw 0.10, T_K 4,
W_R 6, X0 0.5, hover_amp 0.6 m); `config_hash` 4dd36c4427c85b3c at ±5%.

## results/ — new in this delivery

| file | what it is |
|---|---|
| `noise_robustness.csv` | per family × noise × method, full §7.1 outcome set (mean/sd) |
| `noise_robustness_pooled.csv` | pooled over {40, 20, 4} s — the Part A headline tables |
| `noise_robustness_trials.json` | per-trial rows (for mixed-effects later) |
| `d_auth_episode_decomposition.csv` | D_auth split into episodes × duration (the §3 argument) |
| `seed_manifest_noise.csv` | §6 manifest for the noise sweep |
| `development_summary.csv` | **Table III** — six methods, three families + pooled, ±5% |
| `development_summary_trials.json`, `seed_manifest_table_iii.csv` | per-trial rows and §6 manifest |
| `table_ii_design.csv` | **Table II** — design/contract record from the frozen config |
| `suppression_attribution.csv` | **§7.3** — P_c / S_c per mechanism, per family + pooled |
| `suppression_attribution_boundaries.json` | per-boundary attribution detail |
| `counterfactual_horizon_sensitivity.csv` | **§11** — FP/FN vs H ∈ {3,4,6,8,12} s |
| `table_v_b_successor_witness.csv` | **Table V-B** case-level results (3 witnesses × 4 representations) |
| `table_v_b_worst_case.csv` | Table V-B as displayed (worst case across witnesses) |
| `table_v_b_schemas.json` | projection versions + source hashes + the full witness histories |
| `dev_results_2026-08-03.md` | findings in text form, both parts |

## results/ — earlier artefacts, included for the freeze package

`speed_sweep.csv` + `_trials.json` + `seed_manifest_speed_sweep.csv` (§7.1),
`crossover.csv` (§7.2), `margin_boundary.csv` + `seed_manifest_margin.csv` (§7.5),
`calibration_grid.json`, `dev_matrix_selected.{json,txt}`, `motion_feasibility.csv`
(Option-A drivability), `mdr_table_v.{json,txt}` (Table V-A machinery on dev),
`prefreeze_findings_v7.md` (29 Jul, measured at drawn amplitude — historical),
`prefreeze_findings_v7_optionA.md` (30 Jul).

## figures/

`noise_robustness_v7.png` — D_auth / switches / QoE vs noise, pooled.
`crossover_v7.png` — ΔQoE and Δlock vs T_half (29 Jul).

## scripts/ — how to regenerate everything

```
python3 run_noise_robustness.py --n 30 --check   # Part A (--check re-verifies overlap)
python3 diag_dauth_runs.py                       # D_auth episode decomposition
python3 run_table_iii.py --n 30                  # Tables II and III
python3 run_suppression_attribution.py --n 30    # §7.3
python3 run_cf_horizon.py --n 30                 # §11
python3 run_table_v_b.py                         # Table V-B
python3 make_noise_report.py                     # rebuilds the PDF from the CSVs
```

Run them from inside `scripts/`. Pure Python 3 + matplotlib/reportlab for the
figure and the PDF; no ROS, no network. The whole set runs in well under a
minute and is deterministic — sub-stream seeds come from sha256 (`derive_seed`),
never from a per-process hash.

`edca_core.py` is the engine (world, trajectories, six methods, shared arbiter,
evaluator outcomes). `replay_mdr.py` is the independent MDR replayer and fault
injector. `run_dev.py`, `calibrate.py`, `run_speed_sweep.py`,
`run_margin_boundary.py`, `measure_motion.py` are the earlier runners.

## config/

`frozen_candidate_v1.json` — the development-frozen candidate, still awaiting
sign-off. `open_for_renxi` inside that file lists the same carry-over questions
as the cover note.

# Decentralised Capability Abstraction (DCA)

Executable grounding of the paper **"Decentralised Capability Abstraction: A
Computational Governance Substrate for Validity-Aware Connected
Intelligence"** — the Regret–Risk runtime contract (Section V), the
boundary-region benchmark (Section VI, Table III), and the full
cloud–edge–local testing protocol on the 5G-ERA stack.

Pure-stdlib Python (no dependencies) except the optional ROS 2 bridge.

## Paper ↔ code map

| Paper | Code |
|-------|------|
| Claims `z_it`, `kappa_t`, `Log_t`, reason codes `eta` (Sec. V-A/V-F) | [`dca/types.py`](dca/types.py) |
| **Principle 2** — Regret `zeta^G`, corrected `tau~`, budget `eps` (Sec. V-B) | [`dca/regret.py`](dca/regret.py) |
| Local QoE reserve `rhoQ`, strict gate, score `S` (Sec. V-C/V-D) | [`dca/evaluator.py`](dca/evaluator.py) |
| Margin `mu`, robustness `R_DCA` (Prop. 4, Sec. V-D) | [`dca/arbitrator.py`](dca/arbitrator.py) |
| **Principle 3** — Risk `Risk^W`, `chi^R`, envelopes (Sec. V-E) | [`dca/risk.py`](dca/risk.py) |
| GovernanceResponse + priority order (Sec. V-F/V-G) | [`dca/arbitrator.py`](dca/arbitrator.py) |
| DCA-NS / DCA-RR variants, `e→Q→Z→B→kappa→d→Log` schema (Sec. IV-F, VI-D) | [`dca/governor.py`](dca/governor.py) |
| Baselines: global utility, QoS hysteresis, runtime assurance (Sec. VI-D) | [`dca/baselines.py`](dca/baselines.py) |
| PHR / MOS / FCR (Sec. VI-F) + proposed SCR (service continuity) | [`dca/metrics.py`](dca/metrics.py) |
| Table III generator (same streams for all mechanisms, Sec. VI-E) | [`experiments/run_benchmark.py`](experiments/run_benchmark.py) |
| **Algorithm floats for the manuscript (Principles 2 & 3)** | [`paper/algorithm_principle2.tex`](paper/algorithm_principle2.tex), [`paper/algorithm_principle3.tex`](paper/algorithm_principle3.tex) |

## Quickstart (2 minutes, no ROS needed)

```bash
python3 tests/test_contract.py          # 10 contract invariants of Sec. IV-V
python3 experiments/run_benchmark.py    # synthetic 100-trial Table III
cat experiments/results/synthetic/table_iii.tex      # paper 3-column format
cat experiments/results/synthetic/table_iii_scr.tex  # + proposed SCR column
```

The synthetic run validates the entire pipeline (stream schema → mechanisms
→ metrics → LaTeX table).  It is clearly tagged SYNTHETIC; the real Table
III comes from the recording campaign below.

## Real-data campaign (Gazebo Summit XL + 5G-ERA relay, 3 PCs)

Everything needed to produce the paper's Table III with real streams:

1. **[`protocol/TESTING_PROTOCOL.md`](protocol/TESTING_PROTOCOL.md)** — the
   campaign design: architecture, calibration phases, the 50+50 run plan
   with fault-injection modes, integrity rules, Table III generation.
2. Per-PC operator instructions (written for the Claude agents on each PC):
   - [`protocol/AGENT_SIM_PC.md`](protocol/AGENT_SIM_PC.md) — simulation PC
     (Foxy + Gazebo + relay clients + scenario driver + recorder)
   - [`protocol/AGENT_MIDDLEWARE_PC_A.md`](protocol/AGENT_MIDDLEWARE_PC_A.md) — edge A (healthy reference)
   - [`protocol/AGENT_MIDDLEWARE_PC_B.md`](protocol/AGENT_MIDDLEWARE_PC_B.md) — edge B (fault injection)
3. ROS 2 bridge (Foxy-compatible, rclpy + stdlib only):
   - [`ros2_bridge/dca_stream_recorder.py`](ros2_bridge/dca_stream_recorder.py) — records the benchmark stream schema from `/odom` + per-edge result topics
   - [`ros2_bridge/dca_scenario_driver.py`](ros2_bridge/dca_scenario_driver.py) — executes crossing / hovering scenarios over `/cmd_vel`

The recorded CSVs replay through the SAME benchmark code as the synthetic
ones: `python3 experiments/run_benchmark.py --streams experiments/streams_real --tag real`.

## Current state — E-DCA (paper V4) supersedes the engine above

The paper has since been restructured as **"Decentralised Capability Abstraction
for Connected Intelligence Governance" (V4)**, which separates DCA as a theoretical
abstraction (envelope, CLIS, MDR, the four responsibilities) from **E-DCA**, its
realisation with subjective experience. The sections above describe the ORIGINAL
engine and the v1 boundary campaign; both remain valid as recorded evidence, but
the engine under active development is the one below.

```
section_vi_v4/     current E-DCA engine + all v7-protocol development results
section_vi_v3/     superseded: additive controller (v3) and multiplicative Regret-Risk (v5)
section_vi_v2/     superseded: 9-comparator replay engine
experiments/       v1 boundary campaign: 100 real streams, Table III, final report
deliveries/        what has been handed to the supervisor, dated
```

`section_vi_v4/` is pure-stdlib Python, deterministic, and runs in under a minute:

```bash
cd section_vi_v4/scripts
python3 run_table_iii.py --n 30                 # Tables II and III, six methods
python3 run_noise_robustness.py --n 30 --check  # noise robustness, +-0..20%
python3 run_suppression_attribution.py --n 30   # transfer-suppression attribution (s7.3)
python3 run_cf_horizon.py --n 30                # counterfactual horizon evidence (s11)
python3 run_table_v_b.py                        # Table V-B, controlled successor witness
python3 replay_mdr.py                           # independent MDR replay + fault injection
python3 make_noise_report.py                    # rebuild the report PDF from the CSVs
```

Every table is generated into a machine-readable CSV by a named script from the
frozen configuration — the protocol forbids manual transcription. Sub-stream seeds
are derived with sha256, so runs are reproducible across processes and machines.

**The held-out evaluation bank (seeds 9000-9299) has never been executed.** It stays
that way until the development parameters are signed off and the configuration is
frozen, per the protocol's gate. Everything currently in `section_vi_v4/results/`
is development-bank evidence.

Latest supervisor deliverable: [`deliveries/2026-08-03/`](deliveries/2026-08-03/) —
noise robustness at +-10/20%, Tables II and III, the suppression attribution, the
counterfactual-horizon evidence and Table V-B, with the open decisions listed in
the cover note.

## Reproducibility

**[`REPRODUCIBILITY.md`](REPRODUCIBILITY.md)** is the dedicated specification:
the experimental platform (three machines, their roles, network topology and DDS
isolation), the full software stack with versions, which 5G-ERA components were
in the loop and which were not, the experimental design and fault modes, the
calibration and freeze procedure with SHA-256 pins, the determinism guarantees of
the simulation study, the exact commands that regenerate every table, and the
known deviations and threats to validity.

Two bodies of evidence with different reproducibility properties are documented
separately: the **physical boundary-region campaign** (100 recorded streams,
replayed offline — the replay reproduces from this repository alone; re-recording
needs the hardware) and the **E-DCA simulation study** (fully seeded, bit-exact,
regenerates in under a minute with no ROS and no network).

Two verification procedures are built into the code rather than performed by
hand: `run_noise_robustness.py --check` re-derives overlapping sweep cells and
asserts they reproduce the archived results exactly, and `replay_mdr.py` is an
independent replayer that consumes only the persisted decision record and checks
nine invariants under injected faults.

## Design notes

- **QoE is evidence, not authority**: baselines treat quality indicators as
  deployment authority; DCA certifies claims (reserve → margin → relaxed
  envelope) and records WHY each decision was made (reason codes + JSONL
  replay logs).
- **Regret** (Principle 2) is computed from the governance history itself
  (switch-over, margin collapse, fallback) — "if I switch a couple of times
  very fast I will have regret".
- **Risk** (Principle 3) is observable contextual strain, including the
  semantic-map problematic-zone prior — "the prior knowledge can actually
  solve the unexpected".
- Relaxed-stability violations require SUSTAINED envelope exceedance
  (transient spikes are tolerated); the defensive relaxed selection is
  argmin tension with a calibrated stability band delta_RS; re-entry from
  GovernanceResponse requires a recovered strict set.  All three refinements
  are documented at the point of implementation and as suggested paper
  amendments in [`paper/README.md`](paper/README.md).
- **SCR (Service Continuity Ratio)** is emitted alongside the paper's three
  metrics: PHR/MOS/FCR share a blind spot (a policy that retreats to
  fallback immediately and never returns scores a perfect 100/0/0 while
  delivering zero edge service).  SCR = fraction of the hover window with an
  edge capability actually deployed; it is what separates DCA-RR (99%) from
  the maximally conservative DCA-NS (0%) at equal FCR.
- All arbitration calibration (theta_S, delta_RS, L_G) is freezable in
  [`experiments/config/dca_params.json`](experiments/config/dca_params.json)
  — no code edits during a campaign.

## Related 5G-ERA repositories

- Simulation: [SUMMIT_XL_SWTICHOVER](https://github.com/adrianLIrobotics/SUMMIT_XL_SWTICHOVER)
- Relay: [relay_network_application](https://github.com/5G-ERA/relay_network_application)
- Semantic signal map (IROS'23): [signalQualityNetworkApplicationRos2](https://github.com/5G-ERA/signalQualityNetworkApplicationRos2)
- Middleware: [middleware](https://github.com/5G-ERA/middleware)

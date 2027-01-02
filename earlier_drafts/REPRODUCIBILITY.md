# Reproducibility

> **Earlier studies only.** This document covers two studies from earlier drafts of the manuscript, which the current
> paper does not use. For the paper cited in the [repository README](../README.md), see
> [`section_vi_v4/REPRODUCE_V2.3.md`](../section_vi_v4/REPRODUCE_V2.3.md).
>
> Since 2 January 2027 the material of those drafts is in `earlier_drafts/`. Run the commands below from that folder,
> and read every path under `section_vi_v4/` as `../section_vi_v4/`.

This historical account describes the experimental setup, results and commands
of those earlier drafts. Its table numbers do not refer to the current paper.
It is written to be sufficient on its own: a reader with the repository and the
hardware description below should be able to re-derive the tables without
consulting the authors.

The work reports two distinct bodies of evidence, produced by different means,
and this document treats them separately because their reproducibility
guarantees are not the same:

| | **Study A — boundary-region campaign** | **Study B — E-DCA simulation study** |
|---|---|---|
| What it produces | Table III of the original manuscript (PHR / MOS / FCR / SCR) | Tables II, III, IV, V of the restructured (V4) manuscript |
| Nature | Physical multi-machine recording, then offline replay | Pure-software, seeded simulation |
| Reproducible from this repository alone | The **replay and analysis**, yes, from the archived streams. The **recording** requires the hardware in §2. | Yes, completely |
| Determinism | Bit-exact replay of archived streams | Bit-exact end to end |
| Location | `experiments/` | `section_vi_v4/` |

---

# Part I — Study A: the boundary-region campaign

## 1. Design rationale

The governance mechanisms are **not run live**. They are replayed offline over
the *same* recorded observation streams. This is a deliberate design decision
rather than a convenience: it isolates governance logic from perception,
navigation and network implementation, so that any difference between mechanisms
is attributable to the decision logic alone and not to the particular timing of
a live run. The campaign therefore has a single quality criterion — the
**integrity of the recorded streams** — and explicitly not the performance of
any mechanism.

Three integrity rules were enforced throughout and are what the reader should
audit: streams are immutable once recorded; the calibration is frozen before any
benchmark run and no code or configuration is modified afterwards; and any run
that violated a precondition was deleted and re-recorded rather than repaired.

## 2. Experimental platform

### 2.1 Hardware and network topology

Three physically distinct machines on one local network, one acting as the robot
and two as edge compute sites:

| Role | Machine | Network | DDS domain | Function |
|---|---|---|---|---|
| Simulation PC | Ubuntu 20.04 workstation, `192.0.2.17` | Wired Ethernet (USB adapter `enx020000000001`; Wi-Fi disabled for the campaign) | 0 | Gazebo simulation, both relay clients, scenario driver, stream recorder, traffic shaping |
| Edge A | Apple Mac Studio, `192.0.2.13:5897` | Same LAN | 42 | Relay server + object-detection NetApp; held healthy for the whole campaign |
| Edge B | Desktop PC, AMD Ryzen 7 7800X3D, 31 GB RAM, `192.0.2.14:5897` | Wired Ethernet | 43 | Relay server + object-detection NetApp; target of all fault injection |

Wi-Fi was disabled on the simulation PC and edge B ran on a wired tower
specifically to remove two confounds observed during bring-up: link jitter, and
a drifting throughput floor. Both are documented in §11 because they shaped the
final topology.

Edge B was migrated mid-bring-up. The original edge B host (a fanless MacBook
Air M3 at `192.0.2.15`, over Wi-Fi) exhibited monotonic thermal decay —
sustained emission fell 11.8 → 8.4 → 7.5 → 6.8 Hz over roughly 75 minutes of
continuous load, with ingest stable. The problem for the experiment was not the
absolute rate but the **non-stationarity**: a drifting floor biases early runs
against late ones and contaminates calibration. No campaign run was recorded on
that host. The Ryzen tower replaced it before Phase 1 and delivered the camera
rate end to end with zero loss.

Edge B's RTX 5080 was deliberately **not** used: both edges ran the detector on
CPU, for methodological parity between the two capabilities.

### 2.2 Software stack

| Component | Version / configuration |
|---|---|
| ROS 2 | Foxy (simulation PC); `ros:humble` container for the result-topic remap on edge A |
| Simulator | Gazebo 11, world `turtlebot3_house` |
| Robot model | Robotnik SUMMIT XL, ROS 2 Foxy port (`summit_xl_foxy_sim`), skid-steer 4×4, camera, LiDAR, IMU |
| Relay | 5G-ERA `relay_network_application`, client and server **1.4.0**, patched (see §2.4) |
| NetApp | `ros2_object_detection:0.2.0`, YOLOv3-MobileNet, CPU inference |
| Transport | Socket.IO over TCP, port 5897 |
| Containers | Docker; on edge A via a `colima` aarch64 VM running amd64 images under Rosetta translation |

Camera publication was fixed at **15 Hz** and frozen with the calibration.
Images cross the network as JPEG on `/image_raw`; detections return on `/res`
and are remapped per edge to `/res_A` and `/res_B`.

### 2.3 Which 5G-ERA components are in the loop — and which are not

This must be stated precisely, because the machines are named "middleware PCs"
in the protocol for historical reasons while the middleware **orchestration
layer was not exercised**:

- **In the loop.** The 5G-ERA relay network application (client on the
  simulation PC, server on each edge) and the 5G-ERA object-detection NetApp on
  each edge. All ROS traffic between machines crosses the relay; nothing crosses
  by DDS.
- **Not in the loop.** The 5G-ERA middleware Task Planner and its NetApp
  deployment path. The relay clients ran in **direct mode**
  (`NETAPP_ADDRESS=http://<edge_ip>:5897`), which requires no middleware task
  planning.

The reason is a known middleware Task Planner defect (`ActionPlanId`, documented
2026-07-08) that blocks NetApp deployment under `USE_MIDDLEWARE=true`. Direct
mode produces an **identical observation-stream schema**, so the recorded data
and every downstream result are unaffected; the middleware-managed variant is
specified in Appendix A of `protocol/TESTING_PROTOCOL.md` for when the defect is
resolved. Readers should not infer that the campaign validates the middleware
orchestration path — it does not, and does not attempt to.

### 2.4 Relay defects found and patched

Two latent defects in relay server 1.4.0 were identified during bring-up and
patched before the campaign; both patches are archived with clean diffs in
`experiments/reproducibility/kit_dca1/` and `kit_dca2/`:

1. **Subscriber-set leak (`dca1`).** Subscription added the data-namespace SID
   while disconnection discarded the engine.io SID, so the subscriber set never
   shrank and the emit worker degraded with every client that had ever
   connected.
2. **`LockedSet` iteration race (`dca2`).** Un-masked by the first fix:
   `Set changed size during iteration`, plus a `discard()` that raised on
   missing keys.

They are two separate upstream repositories and must be applied together — the
first un-masks the second.

### 2.5 DDS domain isolation (mandatory)

The relay is a Socket.IO bridge, not a DDS bridge. To guarantee that ROS traffic
crosses machines *only* through the relay, the three machines run on distinct
DDS domains (0 / 42 / 43), exported in every shell and passed to every container.

The isolation is verified operationally, not assumed: with the edge-B relay
server stopped, `/res_B` on the simulation PC must go silent. Without this
property the `no_alt` fault mode would be neutralised by DDS discovery merging
the graphs, and the resulting streams would be silently invalid.

## 3. Simulation environment and the QoE substrate

The robot traverses an 11 m clear hallway between waypoints
`WP_A = (-6.75, -4.75)` and `WP_B = (4.25, -4.75)`, with an antenna modelled at
each waypoint. Per edge and per tick the stream records:

- **`signal`** — a radial signal model evaluated at the robot's `/odom` pose
  (the same simulated-signal approach as the 5G-ERA signal mapper, IROS'23).
  At the midpoint both signals are equal at ≈0.583: the ambiguity region where
  quality-authority governance chatters, and the reason the boundary region is
  the sharpest test case for the thesis.
- **`latency`, `loss`, `freshness`, `activation`, `availability`** — **real
  measurements**, derived from the arrival process of that edge's result topic
  across the physical network.
- **`zone_prior`** — the semantic-map problematic-zone prior, supplied to *every*
  mechanism, so that no baseline is disadvantaged by lacking information the
  proposed method uses.

Streams are 5 Hz CSV with one row per tick; the schema is fixed:

```
t, x, y, scenario, hover_t0, hover_t1, zone_prior,
C_edge_A_{signal,latency,loss,freshness,activation,available},
C_edge_B_{signal,latency,loss,freshness,activation,available}
```

## 4. Experimental design

**100 trials, all recorded, none discarded after the fact:**

| Scenario | Trials | Duration | Modes |
|---|---|---|---|
| Direct crossing | 50 | 75 s | 30 clean · 12 `no_alt` · 8 `degraded` |
| Boundary hovering | 50 | 40 s (10 s scored window) | 40 clean · 10 `jitter` |

Fault modes, applied from the simulation PC with `tc`/`netem` filtered by
destination IP and always cleared between runs:

- **`degraded`** — 250 ms ± 50 ms delay and 15% packet loss toward edge B.
- **`jitter`** — 120 ms ± 80 ms toward edge B.
- **`no_alt`** — edge B's relay server stopped for the entire run, so no
  alternative capability exists. This is the discriminator for the "no better
  alternative" case and the mode that DDS isolation protects.

The realised per-mode counts on disk match the plan exactly and are re-verified
by the benchmark rather than asserted.

## 5. Calibration and freeze

Phase 1 recorded six calibration trials (three nominal at `WP_A`, three at the
boundary midpoint, 302–303 rows each) with the relay restarted between blocks so
each block ran in a fresh process window. From their analysis
(`experiments/streams_calibration/ANALYSIS.md`):

- observed boundary tension swing, maximum **0.303** → `arbitrator.rs_hysteresis`
  set to **0.35**, strictly above it, so anti-phase flicker cannot by itself
  justify a relaxed handoff;
- observed boundary score range, maximum **0.645** → `arbitrator.theta_s` set to
  **0.70**, so an oscillation extreme cannot certify a single marginal candidate;
- `theta_tau` **0.28** (edge A) and **0.17** (edge B), giving nominal reserve
  ρQ ≈ 1.7 and boundary ρQ ≈ 1.1 — the paper's regime progression.

**The freeze line.** After calibration, `experiments/config/dca_params.json` was
frozen and no code or configuration was changed for the remainder of the
campaign. The frozen artefacts are pinned by SHA-256 (first 16 hex digits):

```
edafc96510e3d25a   experiments/config/dca_params.json
d97f6452d991110a   dca/evaluator.py
872cee19e231c7d4   ros2_bridge/dca_scenario_driver.py
```

Also inside the freeze line: the scenario-driver patch of §11, relay server
1.4.0-dca1, and a loader fix in `CapabilityConfig.__post_init__` without which
the frozen file would not have taken effect. Post-freeze validation: contract
tests all passed, and a synthetic benchmark reproduced the expected sanity
pattern (runtime assurance PHR 0, DCA FCR 0, baselines FCR ≈99%).

## 6. Reproducing Study A

From the archived streams — no hardware required, deterministic:

```bash
python3 tests/test_contract.py                       # contract invariants
python3 experiments/run_benchmark.py \
        --streams experiments/streams_real --tag real   # real-data Table III
cat experiments/results/real/table_iii.tex
python3 experiments/make_full_report.py --tag real    # full campaign report
```

`experiments/results/real/` holds the resulting table, the per-trial CSV and the
replayable governance records (`Log_t`) that the paper cites as the traceability
artefact. `experiments/FINAL_REPORT/` contains the consolidated report and a
single CSV concatenating all 100 streams (28,898 rows).

Re-recording the streams requires the platform of §2 and the operator procedures
in `protocol/TESTING_PROTOCOL.md` together with the three per-machine
instruction files (`protocol/AGENT_SIM_PC.md`,
`protocol/AGENT_MIDDLEWARE_PC_A.md`, `protocol/AGENT_MIDDLEWARE_PC_B.md`).

---

# Part II — Study B: the E-DCA simulation study

## 7. What it is

Study B evaluated **E-DCA**, then called *Experience-Grounded DCA*, against five
comparators, in a controlled, fully-seeded simulation under the v7 experimental
protocol. It requires no ROS, no network
and no hardware: pure-standard-library Python, and the complete set of results
regenerates in under a minute on a laptop. Its purpose is to compare six
governance methods under matched conditions, which the physical campaign cannot
do at the required scale or repeatability. In the current paper, E-DCA is one possible resolver, not part of DCA.

The world is a 1-D corridor with one antenna per edge and published pre-noise
bandwidth maps; capabilities are Local (fixed QoE 0.25), Edge1 and Edge2.
Trials are 200 s with a 1 s governance interval and phases stable → hovering →
sustained change → recovery. Observation noise enters as
`b_obs = b_map · (1 + ε)`, `ε ~ U(−λ, +λ)` i.i.d. per edge per boundary.

## 8. Determinism

The historical simulations described here are deterministic. This is not a claim that new hosted-model calls
reproduce the stored E2 responses, or that superseded files in `results/legacy/` reproduce from the current code.
Three properties address defects found during development:

1. **Seeds are derived by SHA-256**, never by Python's `hash()`. Seeding a
   `Random` with a tuple was per-process randomised and silently broke exact
   replay; `derive_seed(trial_seed, stream)` replaced it.
2. **Sub-streams are separated.** Noise and tie-breaking draw from independently
   derived streams, so every method sees the same trajectory, the same map noise
   and the same initial incumbent.
3. **Noise levels are matched, not merely comparable.** The noise RNG is
   consumed identically at every level, so a given trial at ±20% sees the *same*
   uniform draws as at ±5%, rescaled. This is what makes the noise sweep a
   controlled comparison rather than a collection of independent runs, and it is
   verified mechanically: `run_noise_robustness.py --check` re-derives the
   overlapping cells and asserts they reproduce `speed_sweep.csv` exactly.

The only artefact that is not byte-identical across runs is the report PDF,
because the PDF format embeds a creation timestamp. Its content is deterministic.

## 9. Experimental banks and the held-out gate

Trajectory banks are disjoint by purpose, and the separation is enforced by
construction rather than by convention:

| Bank | Seeds | Purpose |
|---|---|---|
| Development | 1000–1029 / 1100–1129 / 1200–1229 | Table III, calibration, suppression attribution |
| Speed / noise sweep | 3000–3029 | Speed sweep, crossover, noise robustness |
| Margin boundary | 4000–4029 | ε_sw boundary study |
| **Held-out** | **9000–9299** | **Earlier Tables IV and V-A — not yet executed at that stage** |

**Historical status, before the held-out run.** At that stage, the gate required sign-off and a frozen configuration
before held-out seeds could be used. The current held-out evaluation ran on 1 December 2026 and is stored in
`section_vi_v4/results/heldout/`; its banks and reproduction procedure are described in
[`section_vi_v4/REPRODUCE_V2.3.md`](../section_vi_v4/REPRODUCE_V2.3.md).

Parameters recorded at that historical stage (not a description of the current file at
`section_vi_v4/config/frozen_candidate_v1.json`), then pending sign-off: α_X = 0.15, ε_sw = 0.10, T_K = 4, W_R = 6, X0 = 0.5,
hovering amplitude 0.6 m, primary noise ±5%. The configuration hash covering
these and the contract constants is `4dd36c4427c85b3c`.

## 10. Reproducing Study B

```bash
cd section_vi_v4/scripts
python3 run_table_iii.py --n 30                  # Tables II and III, six methods
python3 run_noise_robustness.py --n 30 --check   # noise robustness, ±0…20%
python3 run_suppression_attribution.py --n 30    # transfer-suppression attribution
python3 run_cf_horizon.py --n 30                 # counterfactual-horizon evidence
python3 run_speed_sweep.py --n 30                # speed sweep and crossover
python3 run_margin_boundary.py --n 30            # ε_sw boundary study
python3 run_table_v_b.py                         # Table V-B, successor witness
python3 replay_mdr.py                            # independent MDR replay + faults
python3 diag_dauth_runs.py                       # D_auth episode decomposition
python3 make_noise_report.py                     # rebuild the report PDF
```

Every table is written to a machine-readable CSV by a named script, generated
from the frozen configuration. **Manual transcription into the manuscript is
prohibited by the protocol**; the tables in the paper are produced from these
files. Each sweep also emits a seed manifest recording bank, family, latent
trajectory identifier, noise replicate identifier, level, parameter-grid
identifier and purpose for every trial.

Two verification procedures are built in rather than performed ad hoc:

- **`--check`** on the noise sweep, described in §8.
- **`replay_mdr.py`**, an independent replayer that consumes only the persisted
  decision record and the frozen mappings, checks nine invariants at a 1e-6
  tolerance, and injects 25 fault types across four classes. In the reported run
  it validated 18,000/18,000 records and detected 1,424/1,424 injected faults
  across 31 strata. It is independent in the strong sense: it caught a real
  engine defect during development (a support gate reading the raw snapshot at
  the lock-expiry boundary instead of the realised observation).

---

# Part III — validity

## 11. Known deviations, instabilities and threats to validity

Reported because they bound what the results support, not as incidental notes.

**Study A.**

- *Socket.IO egress loss of ~15–20% is structural*, arising from
  queue-length-1, latest-only semantics that preserve freshness. It was not
  hidden or corrected: it appears in the recorded latency and loss columns and
  is therefore part of the QoE substrate every mechanism replays. Calibration
  was performed against this reality — nominal loss range ≈0.15–0.20, not zero.
- *A CPU-emulation aging path.* Under Rosetta on Apple Silicon, inter-process
  `mp.Queue` delivery throttled relay egress after roughly nine minutes of
  process life. Mitigated by restarting the edge-A relay every ~8 minutes (every
  five runs) so that no run was recorded in a degraded window. The native x86
  tower did not exhibit it. This is an artefact of the host, not of the method,
  but it means edge A's process age is a controlled variable.
- *The skid-steer base cannot rotate in place* at low angular rates in Gazebo
  (commanded 0.7 rad/s produced ≈0.01 rad/s), which stalled every hovering run at
  its first direction reversal. The scenario driver was patched to reverse toward
  rear targets; the patch is inside the freeze line and archived as a diff.
- *Rate measurement.* Instantaneous `ros2 topic hz` under-counts on large or
  best-effort topics. All reported rates come from long synchronised windows
  counting messages at both ends, with the input always counted in the same
  window as the output. An early apparent path anomaly was traced to
  non-stationarity plus this measurement error, and retracted.
- *Simulated signal, real network.* The `signal` column is a model evaluated at
  ground-truth pose; latency, loss, freshness and availability are measured. The
  campaign therefore tests governance under real network dynamics but not under
  real radio propagation.
- *Single environment.* One corridor geometry, one robot, one detection
  workload. The boundary region is argued to be the sharpest case for the
  thesis, not a representative sample of deployments.

**Study B.**

- *The corridor constrains the witness construction.* Because
  b(Edge1) + b(Edge2) = 8 Mbps everywhere, at least one edge always exceeds
  Local's 0.25, so no sampled boundary can produce a retain-Local case that every
  method agrees on. The Table V-B witness evidence is therefore constructed
  directly by the evaluator, as the protocol provides for, with margins wide
  enough that all four native rules select the same capability — asserted at
  construction so that a "selection: Pass" is verified rather than imposed.
- *K_ctx is inert on this bank.* The no-context ablation is numerically
  identical to full E-DCA in every cell at every noise level: the contextual risk
  term changes no decision on this corridor geometry. This is a property of the
  bank and is reported as such rather than presented as an ablation result.
- *Development-bank scope.* All Study B results are development-bank. Nothing
  here constitutes held-out evidence, and the primary-endpoint specification is
  still under revision following the noise-robustness finding of §8 — D_auth
  behaves differently above ±10% noise, which bears on how the primary endpoint
  should be specified.

## 12. Artefact inventory

| Path | Contents |
|---|---|
| `experiments/streams_real/` | 100 immutable observation streams |
| `experiments/streams_calibration/` | 6 calibration trials + analysis |
| `experiments/results/real/` | Table III, per-trial CSV, replayable governance records |
| `experiments/FINAL_REPORT/` | Campaign report, figures, consolidated 100-stream CSV |
| `experiments/config/dca_params.json` | The frozen calibration |
| `experiments/campaign_log.md` | Laboratory notebook: every run, incident and decision |
| `experiments/campaign_run_order.log` | Run order, including invalidated-and-re-recorded runs |
| `experiments/reproducibility/` | Per-edge operator kits, inter-machine campaign record, relay patches |
| `section_vi_v4/scripts/` | E-DCA engine, runners, MDR replayer, report generator |
| `section_vi_v4/results/` | Every development table and its seed manifest |
| `section_vi_v4/config/` | Frozen candidate parameters |
| `protocol/` | Campaign protocol and per-machine operator instructions |

The campaign logs (~204 MB of relay and container telemetry) are retained
offline and excluded from the repository by `.gitignore`; they are available on
request. Everything required to regenerate the published tables is tracked here.

# DCA Boundary-Region Testing Protocol — Table III data campaign

Goal: produce the **real** data for Table III of the DCA paper
(`tab:boundary_benchmark`): PHR / MOS / FCR over **50 direct-crossing + 50
boundary-hovering trials**, with all governance mechanisms replayed offline
over the **same recorded observation streams** (paper Sec. VI-E).

## 1. Architecture

```
   SIM PC (Ubuntu 20.04, ROS 2 Foxy)                 MIDDLEWARE PC A (edge A)
  ┌──────────────────────────────────┐              ┌───────────────────────────┐
  │ Gazebo 11: SUMMIT_XL_SWTICHOVER  │   Socket.IO  │ relay server :5897        │
  │  /cmd_vel  /odom  /image_raw     │◄────────────►│ object-detection NetApp   │
  │ relay client A ──────────────────┼──────────────│ /image_raw → /res → /res_A│
  │ relay client B ──────────────────┼───────┐      └───────────────────────────┘
  │ dca_scenario_driver.py (motion)  │       │       MIDDLEWARE PC B (edge B)
  │ dca_stream_recorder.py (CSV)     │       │      ┌───────────────────────────┐
  └──────────────────────────────────┘       └─────►│ relay server :5897        │
                                                    │ detection → /res → /res_B │
     streams_real/*.csv  ──►  experiments/run_benchmark.py --tag real           │
                              └── table_iii.tex (paste into the paper)          │
                                                    └───────────────────────────┘
```

- **Edge capabilities**: `C_edge_A` / `C_edge_B` = the two relay servers +
  detection NetApps on the two middleware PCs.  `C_local` = onboard fallback
  (no network); it is the GovernanceResponse target, not a scored candidate.
- **Signal** (`<edge>_signal`): radial signal model around each edge's
  antenna position, evaluated at `/odom` — the same simulated-signal approach
  as the 5G-ERA signal mapper (IROS'23).  If a real modem feed exists,
  publish it on `<edge>/signal_override` and it takes precedence.
- **Latency / loss / freshness / activation** are REAL: measured from each
  edge's result-topic arrival process (`/res_A`, `/res_B`), which crosses the
  actual network between the PCs.
- **zone_prior**: semantic-map problematic-zone prior.  Default: analytic
  boundary band between the two antennas.  Optional: a signal-mapper
  `pointcloud_data.txt` recorded beforehand (see Sec. 6).

### DDS domain isolation (mandatory)

The relay is a Socket.IO bridge, NOT DDS — the whole point is that ROS
traffic crosses the network only through it.  To guarantee that, the three
PCs run on distinct DDS domains: sim PC `ROS_DOMAIN_ID=0`, middleware PC A
`42`, PC B `43` (exported in every terminal and passed with
`-e ROS_DOMAIN_ID=...` to every container).  Verification: with the edge-B
relay server stopped, `/res_B` on the sim PC must go silent.

### Why DIRECT relay mode (no middleware Task Planner)

The known middleware Task Planner failure (`ActionPlanId`, documented
2026-07-08 in the SUMMIT repo docs) blocks NetApp deployment via
`USE_MIDDLEWARE=true`.  The campaign therefore runs the relay clients in
**direct mode** (`NETAPP_ADDRESS=http://<edge_ip>:5897`), which requires no
middleware task planning and produces identical observation streams.  If the
middleware bug is fixed, Appendix A gives the middleware-managed variant —
the recorded schema does not change.

## 2. Roles

| PC | Instruction file | Duties |
|----|-----------------|--------|
| Sim PC | `protocol/AGENT_SIM_PC.md` | sim, relay clients, scenario driver, recorder, stream collection |
| Middleware PC A | `protocol/AGENT_MIDDLEWARE_PC_A.md` | relay server A + detection NetApp, stays HEALTHY all campaign |
| Middleware PC B | `protocol/AGENT_MIDDLEWARE_PC_B.md` | relay server B + detection NetApp, executes the FAULT INJECTION modes |

## 3. Phase 0 — bring-up & smoke test (once)

1. Middleware PC A and B: bring up relay server + NetApp + `/res → /res_X`
   remap (their instruction files, Sec. 1-3).
2. Sim PC: build & launch the sim headless, start both relay clients,
   verify `/res_A` and `/res_B` stream at ~10 Hz while the camera sees the
   world (instruction file Sec. 1-4).
3. Smoke: run one 30 s crossing recording; check the CSV has all
   `C_edge_*_{signal,latency,loss,freshness,activation,available}` columns
   moving plausibly.  Commit it under `experiments/streams_smoke/`.

## 4. Phase 1 — calibration (before ANY benchmark run)

The DCA strict boundaries and relaxed envelopes must be **calibrated from
trials, not guessed** (paper Secs. III-D, V-C, V-E):

Calibration CSVs go to `experiments/streams_calibration/` — NEVER into
`streams_real/` (the benchmark ingests every `*.csv` in its `--streams`
directory).

1. **Nominal trials (×3)**: robot parked in good edge-A coverage, 60 s each.
   From the CSVs: nominal tension `tau0`, latency/loss/freshness noise floor.
   Set `theta_*` in `experiments/config/dca_params.json` so nominal operation
   has reserve `rhoQ ≈ 1.3–2.0` (comfortable but not infinite).
2. **Boundary stress trials (×3)**: robot parked AT the boundary midpoint,
   60 s each.  From the CSVs: boundary volatility (sets `volatility_ref` and
   the risk envelope `r_bar`), tension range (sets `tau_bar` so that the
   boundary regime is INSIDE the relaxed envelope but strict reserve is
   marginal there).  Two arbitration limits are calibrated from the SAME
   trials, in `dca_params.json` under `arbitrator`:
   - `rs_hysteresis` (delta_RS) — strictly ABOVE the observed
     boundary-oscillation tension swing (max |tau~_A - tau~_B|), so
     anti-phase flicker can never justify a relaxed handoff;
   - `theta_s` — above the boundary-region score range, so an oscillation
     extreme cannot certify a single marginal candidate (CS).
3. **Hard envelope**: confirm with the recorder that a killed edge (stop the
   NetApp) drives `latency → 1.0`, `available → 0` within ~3 s.  The
   ground-truth protection envelope in `dca/baselines.py:HardEnvelope`
   (signal < 0.10, latency > 0.90, freshness > 0.90) must correspond to
   genuinely unusable service — adjust if the real link differs.
4. Re-run `python3 tests/test_contract.py` and the synthetic benchmark after
   any calibration change; all contract tests must stay green.

**House rules** (same as every campaign): one change per run; never edit
code while the campaign is running; calibration is FROZEN before Phase 2.

## 5. Phase 2 — recording campaign (100 runs)

Run numbering: `crossing_000 … crossing_049`, `hovering_000 … hovering_049`.
The per-run recipe (exact commands) is in `AGENT_SIM_PC.md` Sec. 5; fault
modes are coordinated with PC B (its Sec. 3).

Before every session: `python3 ros2_bridge/dca_preflight.py --iface <IFACE>`
on the sim PC must print ALL GREEN (topic rates, leftover-tc check, disk).

**Crossing (50)** — drive A→B through the boundary, 75 s records (sized for
Gazebo RTF down to ~0.5; the benchmark warns per stream if the hard
violation never occurred):

| Mode | Runs | Setup (who does what) |
|------|------|-------|
| clean | 30 | both edges healthy |
| no_alt | 12 | edge-B relay server STOPPED for the whole run (PC B: docker stop / start) |
| degraded | 8 | SIM PC shapes its egress toward IP_B with `tc netem` (delay 250ms ± 50ms, loss 15%) |

**Hovering (50)** — oscillate at the boundary, 40 s records, hover window
`[10, 20]` s after the hover phase starts:

| Mode | Runs | Setup (who does what) |
|------|------|-------|
| clean | 40 | both edges healthy (boundary oscillation is the stressor) |
| jitter | 10 | SIM PC shapes its egress toward IP_B with `tc netem` delay 120ms ± 80ms |

**Fault-injection architecture (updated):** all `tc netem` shaping runs on
the SIM PC (Linux) with per-destination-IP filters — it only affects
traffic toward the chosen edge, works regardless of the edge machines' OS
(the Surface/Windows middleware included), and delaying/dropping the uplink
images observably delays/drops that edge's results.  `no_alt` remains a
PC-B action (stopping the relay server container works fine on Windows).
Recommended role assignment: **the Surface = edge B** (its only duty is
docker stop/start), the stationary Linux box = edge A (must stay healthy).
Exact commands: `AGENT_SIM_PC.md` Sec. 5c.

Between runs: robot repositioned by the driver automatically; if Gazebo
misbehaves, respawn (SUMMIT README) and repeat the run.  A run is INVALID if
a relay client died or the recorder exited early — re-record it, never
patch a CSV.

## 6. Optional — semantic signal map for the zone prior

To ground `zone_prior` in the actual signal-mapper artefact (instead of the
analytic band): before Phase 2, drive the robot around both zones with the
signal mapper running (`era_5g_network_signal_mapper_ros2`, Humble container
is fine), feeding it the simulated color classes from the two-antenna model;
call `/save_pointcloud`, copy `pointcloud_data.txt` to the sim PC, and pass
`--semantic-map pointcloud_data.txt` to the recorder.  This matches the
tutor note: *the semantic map of QoE identifies the problematic zone; prior
knowledge covers the unexpected*.

## 7. Phase 3 — benchmark & Table III

On any PC with this repo (streams synced, e.g. via git):

```bash
python3 experiments/run_benchmark.py \
    --streams experiments/streams_real --tag real
```

Outputs in `experiments/results/real/`:
- `table_iii.tex` — paste over the paper's Table III (`--tag real` omits
  the SYNTHETIC suffix).  `table_iii_scr.tex` adds the proposed SCR column
  (service continuity — see paper/README.md point 4; recommended).
- `results.csv`, `trials.csv` — aggregates + per-trial rows for statistics.
- `logs/DCA-*/**.jsonl` — the replayable governance records `Log_t`
  (paper Sec. V-F); cite these as the traceability artefact.

Sanity checks before pasting:
- Runtime assurance PHR must be ≈ 0 (it is reactive by construction).
- DCA FCR must be 0 (asserts certified iff strict conditions hold).
- If DCA PHR < ~90%, inspect `trials.csv` failures: same-tick spikes are
  honest losses; systematic failures mean calibration drift — STOP and
  recalibrate (that invalidates Phase 2: rerun affected runs).

## 8. Data integrity

- Streams are IMMUTABLE once recorded; benchmark re-runs are free.
- Commit streams + results + `dca_params.json` used, in the same commit.
- The mapping run→mode is recorded in the filename; keep a lab note of
  anything anomalous per run (weather of the network, restarts, etc.).

## Appendix A — middleware-managed mode (optional)

If the Task Planner `ActionPlanId` issue is fixed, replace the direct-mode
client env with (per middleware onboarding):

```
USE_MIDDLEWARE=true MIDDLEWARE_ADDRESS=<IP>:5047 MIDDLEWARE_USER=<UUID>
MIDDLEWARE_PASSWORD=<PW> MIDDLEWARE_TASK_ID=<UUID> MIDDLEWARE_ROBOT_ID=<UUID>
```

Everything downstream (recorder, benchmark) is unchanged.  Note gotchas:
`WAIT_UNTIL_AVAILABLE_TO` (not `WAIT_TIMEOUT`); `EXTENDED_MEASURING` is
enabled by ANY value (leave unset to disable); compression fields must be
identical on both relay sides.

## Appendix B2 — Wi-Fi characterization walks (recommended, 30 min)

The default netem numbers (250 ms / 15 %) are placeholders.  To ground them
in reality: BEFORE the campaign, carry the (portable) Surface to 2-3
weak-Wi-Fi spots of the house while the stack idles, and record 60 s of
`/res_B` arrival with the recorder (or a sustained ping) at each spot.
From those traces read the typical degraded delay/jitter/loss and put THOSE
numbers into the fault commands.  One methodology sentence for the paper:
"fault-injection parameters were calibrated from Wi-Fi degradation traces
measured in a domestic environment."  The machines stay STATIONARY during
all benchmark runs — physical movement is never a run-time variable.

## Appendix C — position-coupled netem (optional, advanced)

`ros2_bridge/dca_netem_coupler.py` couples REAL network impairment to the
VIRTUAL robot position: it reads /odom, computes each edge's radial signal,
and continuously adjusts per-destination netem (delay/jitter/loss grow as
the robot leaves that edge's coverage).  With it, latency/loss in the
recorded streams are both real AND position-dependent in every run — not
only in fault runs.  If used: start it before the driver in EVERY run (all
100, for comparability), calibrate its --max-* ceilings from Appendix B2,
and note its use in the lab log.  Requires passwordless sudo for tc on the
sim PC (one-time):
`echo "$USER ALL=(root) NOPASSWD: $(command -v tc)" | sudo tee /etc/sudoers.d/dca-tc`

## Appendix D — no-Gazebo rehearsal (RUN THIS FIRST on the sim PC)

`bash ros2_bridge/rehearsal.sh` is a ~4-minute dress rehearsal of the whole
recording pipeline with a fake point-robot instead of Gazebo: preflight,
goto/crossing/hovering driver, recorder (incl. the no_alt warm-up path and
`--expect-b-dead`), and the offline benchmark ingesting the produced CSVs,
ending in sanity assertions (RTA reactive, DCA-RR FCR 0).  If it prints
REHEARSAL PASSED, every campaign script is known-good on that machine
before Gazebo or the relays are even started.  The whole kit was validated
end-to-end on 2026-07-10 in a ros:foxy container (Python 3.8), together
with: the relay handshake server 1.4.0 <-> client 1.2.2 with the exact env
JSON of the agent docs (both directions verified with a String topic), and
the exact tc recipe of AGENT_SIM_PC Sec. 5c (add/change/del with
per-destination filter) in a NET_ADMIN container.

## Appendix B — per-message relay latency (advanced)

For paper-grade latency traces beyond result staleness, set
`EXTENDED_MEASURING=true` on BOTH relay sides; join the client/server CSVs
on `key_timestamp` to get one-way per-message latency (relay v1.5.0,
`era_5g_interface` 0.10.1).  Not required for Table III.

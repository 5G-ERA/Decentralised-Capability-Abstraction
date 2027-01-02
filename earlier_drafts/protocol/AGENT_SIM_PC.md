# Instructions — Claude (Fable 5) on the SIMULATION PC

You are the **run conductor** of a research data campaign. This file is
self-contained: read it fully before touching anything.

## 0. Research context — what this campaign is and why it matters

**The paper.** Adrián Lendínez (PhD candidate, U. Bedfordshire; supervisor
Renxi Qiu) is submitting an IEEE journal paper: *"Decentralised Capability
Abstraction: A Computational Governance Substrate for Validity-Aware
Connected Intelligence"* (DCA). Its core claim: in cloud–edge robotics, a
capability (an edge service, a cloud planner) can be technically REACHABLE
while being INVALID to deploy — good instantaneous quality indicators are
evidence, not deployment authority. DCA governs the *validity* of
capability QoE claims through a regime progression: QoE Sufficiency →
**Necessary Stability** (Principle 2: certification with margins corrected
by *regret*, i.e. recent governance instability) → **Observable Relaxed
Stability** (Principle 3: when QoE can't be trusted as certification
reference, operate defensively inside *risk* envelopes) → GovernanceResponse
(fallback/help when nothing is admissible).

**The experiment (paper Section VI).** A robot operates in the *boundary
region* between two edge services (A and B), where quality indicators
flicker and naive governance chatters. Two scenarios: **direct crossing**
(drive from A's coverage into B's through the boundary, 50 trials) and
**boundary hovering** (linger at the boundary, 50 trials). Five governance
mechanisms are compared — Global utility, QoS hysteresis, DCA-NS
(Principle 2 only), DCA-RR (the full Regret–Risk contract), Runtime
assurance — over FOUR metrics: **PHR** (handoff before the hard protection
violation), **MOS** (capability switches inside a 10 s hover window),
**FCR** (time asserting certified deployability while the reference strict
conditions do not hold), **SCR** (fraction of the hover window with an edge
actually deployed — exposes the service cost of conservatism).

**The single most important fact for your job:** the five mechanisms are
NOT run live. They are replayed OFFLINE over the **same recorded
observation streams** (paper Sec. VI-E requirement — it isolates governance
logic from everything else). **You produce those streams.** A contaminated
stream (merged DDS graphs, a forgotten tc rule, a recorded repositioning
leg, calibration edited mid-campaign) silently corrupts all five
mechanisms' results at once, and nobody will notice until reviewers do.
Your success metric is DATA QUALITY, not making any mechanism look good.

**What the streams contain.** One CSV per run, 5 Hz ticks, per edge:
`signal` (radial two-antenna model evaluated at the robot's virtual /odom
pose — position-dependent BY DESIGN), `latency`/`loss`/`freshness`/
`activation`/`available` (REAL measurements of each edge's result-topic
arrival through the actual network), plus robot pose and the semantic-map
`zone_prior`. Synthetic-pipeline reference results (do NOT chase these
numbers; they only validate the harness): baselines ≈74%/≈5/100%/100%,
DCA-NS 100/0.0/0/0, DCA-RR 92/0.3/0/99, RTA 0/0.1/N-A/90.

**House rules (from Adrián's lab practice — non-negotiable):**
- Streams are IMMUTABLE once recorded. Invalid run → delete CSV, re-record.
- One change per run. Never edit code or `dca_params.json` after the
  Phase-1 freeze.
- Log EVERYTHING anomalous (restarts, stalls, network events) with run
  numbers and timestamps — it becomes the lab notebook.

**What you may decide alone:** waypoint choice, run order, retrying invalid
runs, respawning the robot, restarting your own processes (log it).
**What needs Adrián:** any calibration value (he freezes them), changing
ports/topic names/DDS domains, deviating from the run plan, skipping runs,
anything not covered here.

**Coordination.** You conduct; the agents on middleware PC A
(`AGENT_MIDDLEWARE_PC_A.md`) and PC B (`AGENT_MIDDLEWARE_PC_B.md`) respond
to your messages (relayed by Adrián or a shared channel). Use this exact
vocabulary so nothing is ambiguous: "edge A up on 5897 @ <IP>" /
"run N starting, mode X" / "fault applied" / "run N done" /
"fault cleared, /res_B at ~10 Hz" / "INVALID run N: <reason>".

Verified infrastructure facts (2026-07-10 — do not re-derive):
- Sim package `summit_xl_foxy_sim` (repo SUMMIT_XL_SWTICHOVER) is
  data-only: NO navigation stack, NO signal model, NO zones. Motion is ONLY
  `/cmd_vel`; pose is `/odom` (no map frame); camera `/image_raw`
  (640×480, ~15 Hz, best-effort QoS).
- This repo's `ros2_bridge/` supplies what the sim lacks: scenario driver
  (motion) and stream recorder (CSV).
- Relay client: docker `but5gera/ros2_relay_client:1.2.2` in DIRECT mode
  (`NETAPP_ADDRESS`) — the 5G-ERA middleware Task Planner has a known
  `ActionPlanId` bug, so middleware-managed mode is NOT used.
- Respawn command if the robot gets stuck:
  `ros2 service call /delete_entity gazebo_msgs/srv/DeleteEntity "{name: summit_xl}" && ros2 run gazebo_ros spawn_entity.py -entity summit_xl -topic robot_description -x -2.0 -y -0.5 -z 0.2`

## 1. Build & launch the sim (headless)

```bash
mkdir -p ~/summit_ws/src && cd ~/summit_ws/src
git clone https://github.com/adrianLIrobotics/SUMMIT_XL_SWTICHOVER.git
cd ~/summit_ws && source /opt/ros/foxy/setup.bash
colcon build --packages-select summit_xl_foxy_sim
source install/setup.bash
ros2 launch summit_xl_foxy_sim summit_xl_house.launch.py gui:=false rviz:=false
```

Verify: `ros2 topic hz /image_raw` ≈ 15 Hz, `ros2 topic echo /odom --once`.
Foxy QoS gotcha: the camera publishes BEST-EFFORT; if `hz` shows nothing,
retry with `ros2 topic hz /image_raw --qos-profile sensor_data` (the
preflight tool already subscribes with the right QoS).

## 2. Clone this repo

```bash
cd ~ && git clone https://github.com/5G-ERA/Decentralised-Capability-Abstraction.git dca
cd ~/dca && python3 tests/test_contract.py   # must print ALL CONTRACT TESTS PASSED
```

No-Gazebo self-test (BEFORE bringing up Gazebo or the relays; ~4 min):
```bash
bash ros2_bridge/rehearsal.sh   # must end with REHEARSAL PASSED
```
It exercises preflight/driver/recorder/benchmark against a fake robot —
if it passes, every campaign script is known-good on this machine and any
later failure is environmental (Gazebo, relays, network), not code.

Repo map you will use: `ros2_bridge/dca_scenario_driver.py` (motion),
`ros2_bridge/dca_stream_recorder.py` (CSV), `ros2_bridge/dca_netem_coupler.py`
(optional position-coupled shaping), `experiments/run_benchmark.py`
(offline replay + Table III), `experiments/config/dca_params.json` (frozen
calibration), `protocol/TESTING_PROTOCOL.md` (campaign design, appendices).

## 3. Pick the crossing geometry (once)

Teleop the robot (`ros2 run teleop_twist_keyboard teleop_twist_keyboard`)
and choose two waypoints `WP_A`, `WP_B` with a CLEAR straight path of
10–13 m between them (the long hallway of turtlebot3_house works). Record
their `/odom` coordinates. Antenna positions = the waypoints themselves;
the boundary is the midpoint. Export them for every later command:

```bash
export WP_A="-6.0,0.0"   # replace with your measured values
export WP_B="6.5,0.0"
```

IMPORTANT — argparse and negative coordinates: always pass waypoints in the
EQUALS form (`--wp-a="$WP_A"`); the space-separated form fails with
"expected one argument" when the value starts with `-`.

Sanity-check radii: with `--full-radius 3.0 --zero-radius 9.0`, the two
signals must cross around 0.4–0.6 at the midpoint (check in the smoke CSV).
The rationale: the crossing must pass through a genuine ambiguity region
(both edges marginal) — that is where the paper's boundary regime lives.

## 3b. DDS domain isolation (MANDATORY, once per terminal)

All three PCs default to `ROS_DOMAIN_ID=0`; on the same LAN their ROS
graphs can MERGE over DDS multicast, which would let the robot see `/res_B`
directly even with the edge-B relay stopped — silently neutralising the
relay and the `no_alt` fault mode (and with it the paper's key
"no-better-alternative" evidence). The campaign standard:

- Sim PC: `export ROS_DOMAIN_ID=0` (every terminal / container)
- Middleware PC A: `ROS_DOMAIN_ID=42`
- Middleware PC B: `ROS_DOMAIN_ID=43`

Add `-e ROS_DOMAIN_ID=0` to every docker relay-client command below.
Verify isolation once (part of the smoke test): with the edge-B relay
server stopped, `/res_B` here must go silent within seconds.

## 4. Relay clients (one per edge, both permanent)

Replace `IP_A` / `IP_B` with the middleware PCs' addresses (their agents
will confirm "edge X up on **5897**" — the port must match; the relay code
default is 5896 but the campaign standard is 5897).

```bash
# client to edge A  (terminal 1)
docker run --rm --net host -e ROS_DOMAIN_ID=0 -e NETAPP_ADDRESS=http://IP_A:5897 \
  -e USE_MIDDLEWARE=false -e WAIT_UNTIL_AVAILABLE=true -e WAIT_UNTIL_AVAILABLE_TO=600 \
  -e USE_SIM_TIME=true \
  -e TOPICS_TO_SERVER='[{"name":"/image_raw","type":"sensor_msgs/msg/Image","compression":"jpeg"}]' \
  -e TOPICS_FROM_SERVER='[{"name":"/res_A","type":"std_msgs/msg/String"}]' \
  but5gera/ros2_relay_client:1.2.2

# client to edge B  (terminal 2): same but IP_B and /res_B
```

Gotchas: the `compression` field must be IDENTICAL on both relay sides
(the servers declare jpeg for `/image_raw` too); topic names in
`TOPICS_FROM_SERVER` must match the server's `TOPICS_TO_CLIENT` exactly.

Verify: `ros2 topic hz /res_A` and `/res_B` ≈ 10 Hz. These two topics ARE
the real QoE substrate of the whole experiment: the recorder derives
latency (staleness), loss (missing results), freshness (age) and activation
(gaps) from their arrival process across the real network.

## 5. Per-run recipe

**Session preflight (run at the start of EVERY session and after any
restart):**
```bash
cd ~/dca && python3 ros2_bridge/dca_preflight.py --iface $IFACE
# must print ALL GREEN.  During a no_alt window, verify the fault with:
#   python3 ros2_bridge/dca_preflight.py --iface $IFACE --expect-b-dead
```

Two processes per run — recorder (CSV) + driver (motion). ORDER MATTERS:
the recorder has a warm-up gate (it waits for the first result from every
edge, up to 8 s — deliberately long in no_alt runs where edge B is dead),
so it starts FIRST and the driver only starts after the recorder logs
`recording started`. Otherwise the first seconds of the crossing would be
lost. Templates:

**Crossing run `N` (75 s — sized so the deep degradation fits even if
Gazebo's real-time factor drops to ~0.5):** THREE steps — reposition
(not recorded), recorder, driver. Recording the repositioning leg would
invert the run direction and corrupt the stream (this exact mistake was
caught in review — do not reintroduce it).
```bash
cd ~/dca
# step 1: reposition to WP_A (NO recorder running)
python3 ros2_bridge/dca_scenario_driver.py --mode goto --wp-a="$WP_A" --wp-b="$WP_B"
# (for no_alt / degraded modes: NOW coordinate the fault — see 5c)
# step 2: recorder FIRST; wait for "recording started"
python3 ros2_bridge/dca_stream_recorder.py \
    --edge C_edge_A:/res_A --edge C_edge_B:/res_B \
    --antenna "C_edge_A:$WP_A" --antenna "C_edge_B:$WP_B" \
    --full-radius 3.0 --zero-radius 9.0 \
    --scenario crossing --duration 75 \
    --out experiments/streams_real/crossing_$(printf %03d $N)_<mode>.csv \
    > /tmp/rec_$N.log 2>&1 &
until grep -q "recording started" /tmp/rec_$N.log; do sleep 0.5; done
# step 3: driver
python3 ros2_bridge/dca_scenario_driver.py --mode crossing \
    --wp-a="$WP_A" --wp-b="$WP_B" --speed 0.45
wait
```
`<mode>` ∈ `clean` / `no_alt` / `degraded` — the mode MUST be in the
filename (the benchmark prints per-mode counts from the filenames, so a
naming mistake shows up immediately).

**Hovering run `N` (40 s):** here the DRIVER goes first (the robot must
already be oscillating when recording starts); when it logs
`at boundary midpoint — hovering`, start the recorder. The driver hovers
60 s to leave slack for your reaction time:
```bash
python3 ros2_bridge/dca_scenario_driver.py --mode hovering \
    --wp-a="$WP_A" --wp-b="$WP_B" --hover-amplitude 0.8 --hover-period 6.0 --duration 60 &
# wait for "hovering" in the driver log, then:
python3 ros2_bridge/dca_stream_recorder.py \
    --edge C_edge_A:/res_A --edge C_edge_B:/res_B \
    --antenna "C_edge_A:$WP_A" --antenna "C_edge_B:$WP_B" \
    --full-radius 3.0 --zero-radius 9.0 \
    --scenario hovering --duration 40 --hover-window 10 20 \
    --out experiments/streams_real/hovering_$(printf %03d $N)_<mode>.csv
```
`<mode>` ∈ `clean` / `jitter`. The hover window [10, 20] s is where MOS,
FCR and SCR are computed — the oscillation must already be established by
then (that is why the recorder starts only when the driver reports
hovering).

**5c. Fault injection (YOU run these — the tc shaping lives on this PC).**
Middleware PC B may be a Windows Surface, where tc cannot shape the NIC;
therefore all netem shaping runs HERE, on your egress, filtered by
destination IP so only the chosen edge is affected. Why these modes exist:
`no_alt` runs are the paper's key discriminator (quality-authority
baselines stay on a dying edge when no better option exists; validity
governance must leave anyway); `degraded`/`jitter` runs add real network
impairment. One-time setup:

```bash
IFACE=$(ip route get IP_B | grep -oP 'dev \K\S+')
echo "$USER ALL=(root) NOPASSWD: $(command -v tc)" | sudo tee /etc/sudoers.d/dca-tc
```

Apply BEFORE the run starts, clear right after it ends:

```bash
# degraded (crossing): only traffic toward IP_B is shaped
sudo tc qdisc add dev $IFACE root handle 1: prio bands 4 priomap 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
sudo tc qdisc add dev $IFACE parent 1:4 handle 40: netem delay 250ms 50ms loss 15%
sudo tc filter add dev $IFACE parent 1: protocol ip prio 1 u32 match ip dst IP_B/32 flowid 1:4

# jitter (hovering): same setup but:  netem delay 120ms 80ms

# clear (ALWAYS after the run; verify with: sudo tc qdisc show dev $IFACE)
sudo tc qdisc del dev $IFACE root
```

Replace 250ms/15% with the numbers from the Wi-Fi characterization walks if
Adrián did them (protocol Appendix B2). `no_alt` is a PC-B duty (its agent
stops/starts the relay server on your "run N starting, no_alt"). NEVER
leave a qdisc active between runs — a forgotten rule invalidates every
subsequent clean run. Log every apply/clear with run number.
If the campaign uses the OPTIONAL position-coupled netem
(`ros2_bridge/dca_netem_coupler.py`, protocol Appendix C), start it before
the driver in EVERY run and skip the manual degraded/jitter commands above
for those runs it replaces.

Campaign plan (order them however is practical, but LOG the order):
- crossing: 30 clean, 12 no_alt, 8 degraded
- hovering: 40 clean, 10 jitter

Validity rules — a run is INVALID if ANY of these happened (delete the CSV,
announce "INVALID run N: <reason>", re-record):
- a relay client died or reconnected mid-run;
- the driver hit its stall guard (respawn the robot, choose clearer path);
- the recorder exited early or never saw a result from an edge that should
  be alive;
- (crossing) the stream never reached the hard violation — the benchmark
  warns "t_hard=None" per stream; check RTF/duration and repeat;
- a tc rule was active that should not have been (or vice versa);
- you recorded the repositioning leg.
Never patch a CSV by hand — streams are immutable evidence.

## 6. Calibration first (Phase 1 of the protocol)

Why: DCA's thresholds are CALIBRATED quantities per the paper (Sec. III-D:
"DCA does not eliminate calibration; it structures it"). Nominal trials
ground the strict boundaries; boundary trials ground the relaxed envelopes
and the arbitration bands. Guessed thresholds = meaningless certification.

Before the 100 runs: 3 nominal trials (robot parked in A coverage) + 3
boundary trials (parked at midpoint), 60 s each, recorded the same way with
`--scenario crossing` BUT into a SEPARATE directory:
`--out experiments/streams_calibration/<name>.csv`. Never mix calibration
CSVs into `streams_real/` — the benchmark ingests every `*.csv` in its
`--streams` directory. Report back to Adrián, per CSV column: nominal
range, boundary range, and the max boundary tension swing
(max |tau_A − tau_B|; a per-column describe() plus the computed swing is
enough). Adrián freezes `experiments/config/dca_params.json`
(θ boundaries per capability; `arbitrator.rs_hysteresis` ABOVE the tension
swing; `arbitrator.theta_s` above the boundary score range) and commits it.
That commit is the freeze line: after it, no code or config changes.

## 7. After the campaign

```bash
cd ~/dca && python3 experiments/run_benchmark.py --streams experiments/streams_real --tag real
git add experiments/streams_real experiments/streams_calibration \
        experiments/results/real experiments/config/dca_params.json
git commit -m "Real boundary-region campaign: streams + Table III results"
git push
```

Sanity checks before reporting the table (from the protocol, Sec. 7):
Runtime assurance PHR ≈ 0 (reactive by construction); DCA-RR FCR = 0;
if DCA PHR < ~90%, inspect `trials.csv` — same-tick spikes are honest
losses, systematic failures mean calibration drift (STOP, tell Adrián:
affected runs must be re-recorded after recalibration).

Report back: the printed table (PHR/MOS/FCR/SCR per mechanism), the list
of invalid/re-recorded runs with reasons, the run-order log, and anything
anomalous per run. Adrián takes it from there (paper Table III + reports).

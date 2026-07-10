# Instructions — Claude (Fable 5) on the SIMULATION PC

You are running on the simulation PC (Ubuntu 20.04, ROS 2 Foxy, Gazebo 11).
Your job: bring up the Summit XL switchover simulation, connect it to BOTH
edge PCs through relay clients, and record the 100 benchmark streams for
Table III of the DCA paper.  The full campaign design is in
`protocol/TESTING_PROTOCOL.md` (read it first).  Coordinate fault-injection
runs with the agent on middleware PC B (its file: `AGENT_MIDDLEWARE_PC_B.md`).

Facts you must not re-derive (verified from the repos on 2026-07-10):
- The sim package is `summit_xl_foxy_sim` from
  https://github.com/adrianLIrobotics/SUMMIT_XL_SWTICHOVER — data-only
  (URDF/world/launch).  Motion is ONLY via `/cmd_vel`; pose via `/odom`
  (no map frame).  Camera on `/image_raw` (640×480 ~15 Hz, best-effort QoS).
- There is NO signal model and NO zones in the sim: this repo's recorder
  synthesises the radial signal model and the zone prior; latency/loss/
  freshness are REAL (result-topic arrival over the network).
- Relay client: docker `but5gera/ros2_relay_client:1.2.2`, direct mode
  (`NETAPP_ADDRESS`), NOT middleware mode (Task Planner `ActionPlanId` bug).
- Respawn if the robot gets stuck:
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

## 2. Clone this repo

```bash
cd ~ && git clone https://github.com/5G-ERA/Decentralised-Capability-Abstraction.git dca
cd ~/dca && python3 tests/test_contract.py   # must print ALL CONTRACT TESTS PASSED
```

## 3. Pick the crossing geometry (once)

Teleop the robot (`ros2 run teleop_twist_keyboard teleop_twist_keyboard`)
and choose two waypoints `WP_A`, `WP_B` with a CLEAR straight path of
10–13 m between them (the long hallway of turtlebot3_house works).  Record
their `/odom` coordinates.  Antenna positions = the waypoints themselves;
the boundary is the midpoint.  Export them for every later command:

```bash
export WP_A="-6.0,0.0"   # replace with your measured values
export WP_B="6.5,0.0"
```

IMPORTANT — argparse and negative coordinates: always pass waypoints in the
EQUALS form (`--wp-a="$WP_A"`); the space-separated form fails with
"expected one argument" when the value starts with `-`.

Sanity-check radii: with `--full-radius 3.0 --zero-radius 9.0`, the two
signals must cross around 0.4–0.6 at the midpoint (check in the smoke CSV).

## 3b. DDS domain isolation (MANDATORY, once per terminal)

All three PCs default to `ROS_DOMAIN_ID=0`; on the same LAN their ROS graphs
can MERGE over DDS multicast, which would let the robot see `/res_B` directly
even with the edge-B relay stopped — silently neutralising the relay and the
`no_alt` fault mode.  The campaign standard is:

- Sim PC: `export ROS_DOMAIN_ID=0` (and in every terminal / container)
- Middleware PC A: `ROS_DOMAIN_ID=42`
- Middleware PC B: `ROS_DOMAIN_ID=43`

Add `-e ROS_DOMAIN_ID=0` to every docker relay-client command below.  Verify
isolation once: with the edge-B relay server stopped, `/res_B` on the sim PC
must go silent within seconds.

## 4. Relay clients (one per edge, both permanent)

Replace `IP_A` / `IP_B` with the middleware PCs' addresses (their agents
will confirm their servers are up on port **5897** — port must match, the
relay default is 5896 but the shipped env scripts use 5897).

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

Verify: `ros2 topic hz /res_A` and `/res_B` ≈ 10 Hz.

## 5. Per-run recipe

Two processes per run — driver (motion) + recorder (CSV).  Templates:

**Crossing run `N` (60 s):** TWO steps — reposition FIRST (not recorded),
then record the actual A-to-B crossing.  Recording the repositioning leg
would invert the run direction and corrupt the stream.
```bash
cd ~/dca
# step 1: reposition to WP_A (NO recorder running)
python3 ros2_bridge/dca_scenario_driver.py --mode goto --wp-a="$WP_A" --wp-b="$WP_B"
# (for no_alt / degraded modes: NOW tell PC B to apply the fault)
# step 2: crossing + recorder together
python3 ros2_bridge/dca_scenario_driver.py --mode crossing \
    --wp-a="$WP_A" --wp-b="$WP_B" --speed 0.45 &
python3 ros2_bridge/dca_stream_recorder.py \
    --edge C_edge_A:/res_A --edge C_edge_B:/res_B \
    --antenna "C_edge_A:$WP_A" --antenna "C_edge_B:$WP_B" \
    --full-radius 3.0 --zero-radius 9.0 \
    --scenario crossing --duration 60 \
    --out experiments/streams_real/crossing_$(printf %03d $N)_<mode>.csv
wait
```
`<mode>` ∈ `clean` / `no_alt` / `degraded` — the mode MUST be in the
filename (the analysis reads it).  For `no_alt` and `degraded`, tell the
PC-B agent to apply its fault BEFORE you start, and to clear it after.

**Hovering run `N` (40 s):** start the driver first; when it logs
`at boundary midpoint — hovering`, start the recorder:
```bash
python3 ros2_bridge/dca_scenario_driver.py --mode hovering \
    --wp-a="$WP_A" --wp-b="$WP_B" --hover-amplitude 0.8 --hover-period 6.0 --duration 45 &
# wait for "hovering" in the driver log, then:
python3 ros2_bridge/dca_stream_recorder.py \
    --edge C_edge_A:/res_A --edge C_edge_B:/res_B \
    --antenna "C_edge_A:$WP_A" --antenna "C_edge_B:$WP_B" \
    --full-radius 3.0 --zero-radius 9.0 \
    --scenario hovering --duration 40 --hover-window 10 20 \
    --out experiments/streams_real/hovering_$(printf %03d $N)_<mode>.csv
```

**5c. Fault injection (YOU run these — the tc shaping moved to this PC).**
The middleware PC B may be a Windows Surface, where tc cannot shape the
NIC; therefore all netem shaping runs HERE, on your egress, filtered by
destination IP so only the chosen edge is affected.  One-time setup:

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

`no_alt` runs stay a PC-B duty (its agent stops/starts the relay server).
NEVER leave a qdisc active between runs — a forgotten rule invalidates
every subsequent clean run.  Log every apply/clear with run number.
If the campaign uses the OPTIONAL position-coupled netem
(`ros2_bridge/dca_netem_coupler.py`, protocol Appendix C), start it before
the driver in EVERY run and skip the manual degraded/jitter commands above
for those runs it replaces.

Campaign plan (order them however is practical, but LOG the order):
- crossing: 30 clean, 12 no_alt, 8 degraded
- hovering: 40 clean, 10 jitter

Validity rules: a run is INVALID if a relay client died, the driver hit its
stall guard, or the recorder exited early — delete the CSV and re-record.
Never edit code or `dca_params.json` once the campaign started.

## 6. Calibration first (Phase 1 of the protocol)

Before the 100 runs: 3 nominal trials (robot parked in A coverage) + 3
boundary trials (parked at midpoint), 60 s each, recorded the same way with
`--scenario crossing` BUT into a SEPARATE directory:
`--out experiments/streams_calibration/<name>.csv`.  Never mix calibration
CSVs into `streams_real/` — the benchmark ingests every `*.csv` in its
`--streams` directory.  Report the observed nominal/boundary ranges of each
CSV column back to Adrián so the thresholds in
`experiments/config/dca_params.json` can be frozen (that decision is his).

## 7. After the campaign

```bash
cd ~/dca && python3 experiments/run_benchmark.py --streams experiments/streams_real --tag real
git add experiments/streams_real experiments/results/real experiments/config/dca_params.json
git commit -m "Real boundary-region campaign: streams + Table III results"
git push
```

Report back: the printed Table III, any invalid/re-recorded runs, and
anything anomalous per run (edge restarts, stalls, network events).

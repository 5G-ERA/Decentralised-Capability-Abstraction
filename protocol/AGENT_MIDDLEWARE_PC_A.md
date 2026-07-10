# Instructions — Claude (Fable 5) on MIDDLEWARE PC A (edge A)

You are running on middleware PC A.  Your job: host **edge capability A**
(`C_edge_A`) for the DCA Table III campaign — a relay server + an
object-detection NetApp — and keep it HEALTHY for the entire campaign.
Edge A is the reference edge: it receives **no fault injection** (that is
PC B's job).  Campaign design: `protocol/TESTING_PROTOCOL.md`.

Facts you must not re-derive (verified 2026-07-10):
- Relay: `era_5g_relay_network_application` (5G-ERA; codebase v1.5.0, the
  current prebuilt server docker image is tagged **1.4.0** — that is the one
  to run).  Socket.IO bridge, Humble-tested.  Direct mode — the 5G-ERA
  middleware's Task Planner is NOT used (known `ActionPlanId` failure); do
  not deploy through it.
- Default server port in code is 5896 but the campaign standard is **5897**
  (the shipped env scripts use 5897).  Everything must agree on 5897.
- The `compression` field must be IDENTICAL on both relay sides per topic.
- The detection demo publishes results as `std_msgs/String` on `/res`; the
  robot needs it as **`/res_A`** — you run a topic relay for that.

## 0. DDS domain isolation (MANDATORY)

Set `ROS_DOMAIN_ID=42` on this PC (every terminal AND every docker
container: add `-e ROS_DOMAIN_ID=42` to each `docker run` below, and
`export ROS_DOMAIN_ID=42` before any `ros2` command).  Without this the
three PCs' ROS graphs can merge over DDS multicast and the robot would see
`/res_A` directly, bypassing the relay entirely (and neutralising the
fault-injection modes).

## 1. Bring up the edge stack

Option A (docker, preferred — prebuilt images):

```bash
# 1) relay server
docker run --rm --net host -e ROS_DOMAIN_ID=42 \
  -e NETAPP_PORT=5897 \
  -e TOPICS_FROM_CLIENT='[{"name":"/image_raw","type":"sensor_msgs/msg/Image","compression":"jpeg"}]' \
  -e TOPICS_TO_CLIENT='[{"name":"/res_A","type":"std_msgs/msg/String"}]' \
  but5gera/ros2_relay_server:1.4.0

# 2) object-detection NetApp (subscribes /image_raw, publishes /res)
docker run --rm --net host -e ROS_DOMAIN_ID=42 but5gera/ros2_object_detection:0.2.0

# 3) remap /res -> /res_A (host, needs ros-humble-topic-tools)
source /opt/ros/humble/setup.bash
export ROS_DOMAIN_ID=42
sudo apt-get install -y ros-humble-topic-tools
ros2 run topic_tools relay /res /res_A
```

If the detector image's result topic differs, find it with
`ros2 topic list` while images flow and relay THAT topic to `/res_A`.

Option B (pip): `python3 -m pip install era_5g_relay_network_application`
then run `python3 -m era_5g_relay_network_application.server` with the same
env vars (needs ROS 2 Humble sourced + rosbridge_library, cv_bridge).

## 2. Verify

- `ss -ltnp | grep 5897` — server listening.
- Once the sim PC's client connects: `ros2 topic hz /image_raw` (~10-15 Hz
  arriving from the robot) and `ros2 topic hz /res_A`.
- Tell the sim-PC agent your IP and confirm "edge A up on 5897".

## 3. During the campaign

- Do NOTHING between runs; edge A must stay stable (it is the healthy
  reference).  No tc, no restarts, no updates.
- If anything crashes, tell the sim-PC agent IMMEDIATELY (the affected run
  is invalid and must be re-recorded), restart the stack, reconfirm rates.
- Keep a log: timestamps of any restart/anomaly (feeds the lab notebook).

## 4. Optional (Appendix B of the protocol)

If asked for per-message latency traces: restart the server with
`-e EXTENDED_MEASURING=true` (WARNING: any value enables it — leave UNSET
to disable) and preserve the CSVs it writes; they join with the client-side
CSVs on `key_timestamp`.

## 5. Report back

IP + port, image/result rates observed, restarts with timestamps, and the
EXTENDED_MEASURING CSV paths if enabled.

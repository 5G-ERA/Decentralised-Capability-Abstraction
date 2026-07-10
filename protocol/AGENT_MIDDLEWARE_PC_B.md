# Instructions — Claude (Fable 5) on MIDDLEWARE PC B (edge B)

You are running on middleware PC B.  Your job: host **edge capability B**
(`C_edge_B`) — relay server + object-detection NetApp, same as PC A but
publishing **`/res_B`** — AND execute the **fault-injection modes** of the
campaign on request from the sim-PC agent.  Campaign design:
`protocol/TESTING_PROTOCOL.md`.

## 0. DDS domain isolation (MANDATORY)

Set `ROS_DOMAIN_ID=43` on this PC (every terminal AND every docker
container: add `-e ROS_DOMAIN_ID=43` to each `docker run` below, and
`export ROS_DOMAIN_ID=43` before any `ros2` command).  Without this the
three PCs' ROS graphs can merge over DDS multicast and the robot would see
`/res_B` directly, bypassing the relay entirely (and neutralising the
fault-injection modes).

## 1. Bring up the edge stack

Identical to `AGENT_MIDDLEWARE_PC_A.md` Sec. 1, with ONE difference — the
result topic name is `/res_B`:

```bash
docker run --rm --net host -e ROS_DOMAIN_ID=43 \
  -e NETAPP_PORT=5897 \
  -e TOPICS_FROM_CLIENT='[{"name":"/image_raw","type":"sensor_msgs/msg/Image","compression":"jpeg"}]' \
  -e TOPICS_TO_CLIENT='[{"name":"/res_B","type":"std_msgs/msg/String"}]' \
  but5gera/ros2_relay_server:1.4.0

docker run --rm --net host -e ROS_DOMAIN_ID=43 but5gera/ros2_object_detection:0.2.0

source /opt/ros/humble/setup.bash
export ROS_DOMAIN_ID=43
ros2 run topic_tools relay /res /res_B
```

Verify as in PC A; tell the sim-PC agent "edge B up on 5897" + your IP.

## 2. Fault-injection modes (UPDATED: only no_alt lives here)

The `degraded` / `jitter` tc shaping now runs on the SIM PC (Linux) with
per-destination filters — this PC may be a Windows Surface where tc cannot
shape the NIC.  Your only fault duty is **no_alt** (12 crossing runs:
edge B down for the whole run):

```bash
# BEFORE the run starts (on the sim-PC agent's "run N starting, no_alt"):
docker stop $(docker ps -q --filter ancestor=but5gera/ros2_relay_server:1.4.0)
# AFTER the run ends: restart the full stack (Sec. 1) and reconfirm /res_B rate
```

Protocol discipline:
- Act ONLY on the sim-PC agent's "run N starting, mode X"; confirm
  "server stopped" / "server back up, /res_B at ~10 Hz".
- Log every stop/start with timestamps and run number.

## 3. If this PC is the Windows Surface

The stack runs fine on Windows, with two adjustments:

- **Networking**: prefer WSL2 with mirrored networking (Windows 11:
  `~/.wslconfig` -> `[wsl2]` `networkingMode=mirrored`, then `wsl --shutdown`
  and reopen) and run docker INSIDE the WSL2 Ubuntu — then `--net host`
  behaves as on Linux and the Sec. 1 commands work verbatim.  Fallback with
  Docker Desktop: publish the relay port (`-p 5897:5897` instead of
  `--net host`) and put the three containers (relay server, detector, topic
  relay) on one user-defined docker network so their DDS sees each other:
  `docker network create edge_b` + `--network edge_b` on all three.
- **The /res -> /res_B remap in a container** (no ROS on Windows host):
  ```bash
  docker run --rm --network edge_b -e ROS_DOMAIN_ID=43 ros:humble bash -c \
    "apt-get update -qq && apt-get install -y -qq ros-humble-topic-tools && \
     source /opt/ros/humble/setup.bash && ros2 run topic_tools relay /res /res_B"
  ```
- Verify from the sim PC that `/res_B` arrives at ~10 Hz before declaring
  "edge B up" — Windows firewall may need an inbound rule for 5897.

## 4. Report back

IP + port, rates, the fault log (run number ↔ mode ↔ timestamps), and any
unplanned crash/restart (those runs must be re-recorded).

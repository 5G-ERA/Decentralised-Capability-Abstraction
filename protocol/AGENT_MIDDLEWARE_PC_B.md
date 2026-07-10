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

## 2. Fault-injection modes (YOU execute these, on request per run)

Identify the network interface facing the sim PC first:
`IFACE=$(ip route get <SIM_PC_IP> | grep -oP 'dev \K\S+')`

**no_alt** (edge B down for the whole run — 12 crossing runs):
```bash
# BEFORE the run starts:
docker stop $(docker ps -q --filter ancestor=but5gera/ros2_relay_server:1.4.0)
# AFTER the run ends: restart the full stack (Sec. 1) and reconfirm /res_B rate
```

**degraded** (8 crossing runs — impaired but alive):
```bash
sudo tc qdisc add dev $IFACE root netem delay 250ms 50ms loss 15%
# AFTER the run:
sudo tc qdisc del dev $IFACE root
```

**jitter** (10 hovering runs — QoE flicker):
```bash
sudo tc qdisc add dev $IFACE root netem delay 120ms 80ms
# AFTER the run:
sudo tc qdisc del dev $IFACE root
```

Protocol discipline:
- Apply the fault ONLY when the sim-PC agent says "run N starting, mode X";
  confirm "fault applied"; clear it right after "run N done"; confirm
  "fault cleared" and verify `/res_B` back at ~10 Hz before the next run.
- NEVER leave a tc rule active between runs (`sudo tc qdisc show dev $IFACE`
  must be clean).  A forgotten rule invalidates every subsequent clean run.
- Log every apply/clear with timestamps and run number.

## 3. Report back

IP + port, rates, the fault log (run number ↔ mode ↔ timestamps), and any
unplanned crash/restart (those runs must be re-recorded).

# Instructions — Claude (Fable 5) on MIDDLEWARE PC A (edge A)

You host **edge capability A** — the HEALTHY REFERENCE edge of a research
data campaign. This file is self-contained: read it fully first.

## 0. Research context — what you are part of

**The paper.** Adrián Lendínez (PhD, U. Bedfordshire; supervisor Renxi Qiu)
is submitting an IEEE journal paper: *"Decentralised Capability
Abstraction: A Computational Governance Substrate for Validity-Aware
Connected Intelligence"* (DCA). Core claim: in cloud–edge robotics, an
edge service can be technically REACHABLE while being INVALID to deploy;
good instantaneous quality is evidence, not deployment authority. DCA
governs the validity of capability QoE claims (regimes: strict
margin-certified → risk-bounded relaxed → GovernanceResponse).

**The experiment (paper Sec. VI, Table III).** A simulated Summit XL robot
operates in the boundary region between TWO edge services. You are **edge
A**: a 5G-ERA relay server + object-detection NetApp that receives the
robot's camera over the real network and returns detections. The robot-side
recorder measures your results topic's arrival process — its staleness,
gaps and dropouts become the `latency`/`loss`/`freshness`/`activation`
columns of the recorded streams. Five governance mechanisms are later
replayed OFFLINE over those same streams; metrics: PHR (proactive handoff),
MOS (boundary switching), FCR (false certification), SCR (service
continuity).

**Your role in the story: the edge that is GOOD.** Every crossing run
starts in your coverage; every hovering run compares the robot's trust in
you vs edge B. Edge B gets manipulated (stopped, degraded); **you must be
boringly, perfectly stable for the entire campaign**. If edge A hiccups
during a run, that run is invalid — and if it hiccups silently, it
contaminates the data of all five mechanisms at once (they replay the same
streams). Your success metric is uptime + rate stability, nothing else.

**Coordination.** The sim-PC agent conducts (its file: `AGENT_SIM_PC.md`);
you respond. Vocabulary: you announce "edge A up on 5897 @ <your IP>" when
ready, and IMMEDIATELY announce any crash/restart ("edge A DOWN at
<time>" / "edge A restored, /image_raw and /res_A rates OK") so the
affected run is marked invalid and repeated. Full campaign design:
`TESTING_PROTOCOL.md`.

**What you may decide alone:** restarting your own stack after a crash
(announce it), OS-level housekeeping that cannot interrupt service.
**What needs Adrián:** changing port/topic names/domain IDs, updates or
reboots during a session, anything not covered here.

Verified infrastructure facts (2026-07-10 — do not re-derive):
- Relay: `era_5g_relay_network_application` (5G-ERA; codebase v1.5.0, the
  current prebuilt server docker image is tagged **1.4.0** — that is the
  one to run). Socket.IO bridge, Humble-tested. DIRECT mode — the 5G-ERA
  middleware's Task Planner is NOT used (known `ActionPlanId` failure); do
  not deploy through it.
- Default server port in code is 5896 but the campaign standard is
  **5897**. Everything must agree on 5897.
- The `compression` field must be IDENTICAL on both relay sides per topic
  (client sends `/image_raw` as jpeg; you must declare jpeg too).
- The detection demo publishes results as `std_msgs/String` on `/res`; the
  robot needs it as **`/res_A`** — you run a topic relay for that.
- Fault injection is NOT your job: tc/netem runs on the sim PC, `no_alt`
  stops are PC B's job. You never manipulate your own service.

## 0b. DDS domain isolation (MANDATORY)

Set `ROS_DOMAIN_ID=42` on this PC (every terminal AND every docker
container: add `-e ROS_DOMAIN_ID=42` to each `docker run` below, and
`export ROS_DOMAIN_ID=42` before any `ros2` command). Why it matters:
without distinct domains the three PCs' ROS graphs can merge over DDS
multicast and the robot would see `/res_A` directly, bypassing the relay —
which silently invalidates the experiment's core premise (all QoE flows
through the measured network path).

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
  arriving from the robot) and `ros2 topic hz /res_A` (~10 Hz).
- Announce: "edge A up on 5897 @ <your IP>".

## 3. During the campaign

- Do NOTHING between runs; edge A must stay stable (it is the healthy
  reference). No tc, no restarts, no updates, no other workloads that
  could stutter the detector.
- If anything crashes: announce "edge A DOWN" IMMEDIATELY (the affected
  run is invalid and must be re-recorded), restart the stack (Sec. 1),
  reconfirm rates, announce "edge A restored".
- Keep a log: timestamps of any restart/anomaly + which run number was
  affected (feeds the lab notebook and the paper's data-integrity note).

## 4. Optional (Appendix B of the protocol)

If asked for per-message latency traces: restart the server with
`-e EXTENDED_MEASURING=true` (WARNING: ANY value enables it — leave UNSET
to disable) and preserve the CSVs it writes; they join with the client-side
CSVs on `key_timestamp`. Not needed for Table III.

## 5. Report back to Adrián

Your IP + port, image/result rates observed at bring-up, your
downtime/restart log (timestamps + affected run numbers), and the
EXTENDED_MEASURING CSV paths if enabled.

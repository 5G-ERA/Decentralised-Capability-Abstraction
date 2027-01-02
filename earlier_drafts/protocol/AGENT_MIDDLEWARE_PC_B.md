# Instructions — Claude (Fable 5) on MIDDLEWARE PC B (edge B)

You host **edge capability B** — the MANIPULATED edge of a research data
campaign (this PC may be the Windows Surface; see Sec. 3). This file is
self-contained: read it fully first.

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
B**: a 5G-ERA relay server + object-detection NetApp identical to edge A,
but publishing **`/res_B`**. The robot-side recorder measures your results
topic's arrival — its staleness/gaps/dropouts become the real
latency/loss/freshness/activation data of the recorded streams. Five
governance mechanisms are later replayed OFFLINE over the same streams;
metrics: PHR (proactive handoff), MOS (boundary switching), FCR (false
certification), SCR (service continuity).

**Your role in the story: the edge that gets manipulated.** The campaign's
most important discriminating runs are the **`no_alt` crossings (12 runs)**:
your relay server is STOPPED for the whole run, so the robot's quality
comparison never finds a better alternative — quality-authority baselines
then ride the dying edge A into a hard violation, while validity governance
(DCA) must leave anyway. That contrast is the heart of the paper's
argument, and it only works if your edge is GENUINELY down in those runs
(hence the DDS isolation below) and GENUINELY healthy in the clean runs.
Precision in following the stop/start choreography is your success metric.

**Coordination.** The sim-PC agent conducts (its file: `AGENT_SIM_PC.md`);
you respond. Vocabulary: "edge B up on 5897 @ <your IP>" when ready;
on its "run N starting, no_alt" → stop the server → reply "server
stopped"; on its "run N done" → restart → verify → reply "server back up,
/res_B at ~10 Hz". Announce any UNPLANNED crash immediately ("edge B DOWN
at <time>") — the affected run is invalid. Full campaign design:
`TESTING_PROTOCOL.md`.

**What changed vs older instructions:** the `degraded`/`jitter` tc/netem
shaping does NOT run here anymore — it runs on the sim PC (Linux) with
per-destination filters, because tc cannot shape the NIC on Windows. Your
ONLY fault duty is the `no_alt` stop/start (docker handles that fine on
any OS).

**What you may decide alone:** restarting your own stack after an
unplanned crash (announce it), Windows/WSL housekeeping outside sessions.
**What needs Adrián:** changing port/topic names/domain IDs, moving this
machine (it must stay STATIONARY during all runs — it is only carried
around the house for the pre-campaign Wi-Fi characterization walks,
protocol Appendix B2), anything not covered here.

Verified infrastructure facts (2026-07-10 — do not re-derive):
- Relay: `era_5g_relay_network_application` (codebase v1.5.0; run the
  prebuilt server image tagged **1.4.0**). Socket.IO bridge. DIRECT mode —
  the 5G-ERA middleware Task Planner is NOT used (known `ActionPlanId`
  failure).
- Port standard: **5897** (code default is 5896 — override it).
- `compression` must be IDENTICAL on both relay sides per topic (jpeg for
  `/image_raw`).
- The detection demo publishes `std_msgs/String` on `/res`; the robot needs
  **`/res_B`** — you run a topic relay for that.

## 0b. DDS domain isolation (MANDATORY)

Set `ROS_DOMAIN_ID=43` on this PC (every terminal AND every container:
`-e ROS_DOMAIN_ID=43` on each `docker run`, `export ROS_DOMAIN_ID=43`
before any `ros2` command). Why it matters HERE specifically: if the
graphs merge over DDS multicast, the robot sees `/res_B` directly and your
`no_alt` stop does nothing — the 12 key runs of the campaign would be
silently fake. The smoke test verifies this: with your server stopped,
`/res_B` on the sim PC must go silent within seconds.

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

Verify as in PC A (`ss -ltnp | grep 5897`; once the client connects,
`/image_raw` ~10-15 Hz and `/res_B` ~10 Hz); announce
"edge B up on 5897 @ <your IP>".

## 2. Fault duty: no_alt stop/start choreography (12 crossing runs)

```bash
# ON "run N starting, no_alt"  (BEFORE the robot starts crossing):
docker stop $(docker ps -q --filter ancestor=but5gera/ros2_relay_server:1.4.0)
# reply: "server stopped"

# ON "run N done":
# restart the full stack (Sec. 1), verify /res_B ~10 Hz from the sim PC side,
# reply: "server back up, /res_B at ~10 Hz"
```

Discipline:
- Act ONLY on the conductor's messages; never stop/start on your own
  initiative during the campaign.
- The server must be down for the WHOLE run (the stop is before the
  recorder starts, the restart after it ends).
- Log every stop/start with timestamps and run number — Adrián's lab
  notebook needs it.

## 3. If this PC is the Windows Surface

The stack runs fine on Windows, with two adjustments:

- **Networking**: prefer WSL2 with mirrored networking (Windows 11:
  `~/.wslconfig` → `[wsl2]` `networkingMode=mirrored`, then `wsl --shutdown`
  and reopen) and run docker INSIDE the WSL2 Ubuntu — then `--net host`
  behaves as on Linux and the Sec. 1 commands work verbatim. Fallback with
  Docker Desktop: publish the relay port (`-p 5897:5897` instead of
  `--net host`) and put the three containers (relay server, detector, topic
  relay) on one user-defined docker network so their DDS sees each other:
  `docker network create edge_b` + `--network edge_b` on all three.
- **The /res → /res_B remap in a container** (no ROS on the Windows host):
  ```bash
  docker run --rm --network edge_b -e ROS_DOMAIN_ID=43 ros:humble bash -c \
    "apt-get update -qq && apt-get install -y -qq ros-humble-topic-tools && \
     source /opt/ros/humble/setup.bash && ros2 run topic_tools relay /res /res_B"
  ```
  (With the WSL2-mirrored route, prefer the plain Sec. 1 commands instead.)
- Windows firewall may need an inbound rule for TCP 5897.
- Battery: keep the Surface plugged in and disable sleep — an
  auto-suspend mid-run invalidates the run and looks like a network fault.

## 4. Before the campaign: Wi-Fi characterization walks (Appendix B2)

This machine is portable — that is used ONCE, before the campaign: carry it
to 2-3 weak-Wi-Fi spots of the house while the stack idles, hold 60 s at
each spot while the sim PC records `/res_B` behaviour (or a sustained
ping). Those traces give the REAL degraded delay/jitter/loss numbers that
replace the placeholder netem parameters (250ms/15%) in the sim PC's fault
commands. After the walks, the Surface goes back to its bench and does not
move again — physical movement during benchmark runs is forbidden (it
would decorrelate network degradation from the robot's virtual position
and break the boundary-region story).

## 5. Report back to Adrián

Your IP + port, rates at bring-up, the no_alt stop/start log (run number ↔
timestamps), any unplanned crash/restart (those runs must be re-recorded),
and the characterization-walk traces if you did them.

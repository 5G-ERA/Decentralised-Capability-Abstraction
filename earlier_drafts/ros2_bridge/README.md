# ROS 2 bridge (Foxy-compatible)

Two standalone rclpy scripts (no colcon package needed — run with python3
after sourcing ROS 2):

- `dca_stream_recorder.py` — records the DCA benchmark stream schema
  (see `dca/replay.py`) from `/odom` + per-edge result topics.  The signal
  is a radial model around each edge's antenna position (same approach as
  the 5G-ERA signal mapper's simulated rings); latency/loss/freshness/
  activation are measured from the REAL result-arrival process through the
  relay.  `--semantic-map pointcloud_data.txt` grounds the zone prior in a
  signal-mapper artefact.
- `dca_scenario_driver.py` — drives the Summit XL through the crossing /
  hovering scenarios over `/cmd_vel` (the sim has no navigation stack).

Both print `--help` with all knobs.  Full experiment recipes:
`../protocol/AGENT_SIM_PC.md`.

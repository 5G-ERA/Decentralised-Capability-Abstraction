#!/usr/bin/env python3
"""DCA stream recorder — ROS 2 (Foxy+) node, stdlib + rclpy only.

Records the per-capability experience views required by the DCA benchmark
into the stream CSV schema (see dca/replay.py) at a fixed governance tick.
All compared mechanisms later replay the SAME recorded stream offline
(paper Sec. VI-E), so this recorder is the single point where operational
reality enters the benchmark.

What it measures per edge capability (e.g. C_edge_A, C_edge_B):

  signal      radial signal model around the edge's antenna position,
              evaluated at the robot pose (/odom) — the same simulated-signal
              approach as the 5G-ERA signal mapper's ring model.  If you have
              a real modem feed (RSRP -> [0,1]), publish it on
              <edge>/signal_override (std_msgs/Float32) and it wins.
  latency     staleness of the edge's RESULT topic (the relay round-trip
              through the real network): age of the newest result mapped to
              [0,1] between the expected period and the hard horizon.
  loss        fraction of expected results missing in the sliding window.
  freshness   age of the newest result relative to the freshness horizon.
  activation  connection churn: gaps larger than gap_s in the window.
  available   1 if any result was received within avail_timeout.
  zone_prior  semantic-map problematic-zone prior at the robot pose:
              from a signal-mapper pointcloud file (pointcloud_data.txt) if
              given (non-GREEN cells near the robot -> high prior), else the
              analytic boundary band between the two antennas.

Usage (see protocol/AGENT_SIM_PC.md for the full experiment recipe):

  python3 dca_stream_recorder.py \
      --edge C_edge_A:/res_A --edge C_edge_B:/res_B \
      --antenna "C_edge_A:-6.0,0.0" --antenna "C_edge_B:6.5,0.0" \
      --full-radius 3.0 --zero-radius 9.0 \
      --scenario crossing --out streams_real/crossing_000.csv \
      --duration 60 [--hover-window 10 20] [--semantic-map pointcloud_data.txt]

The node runs for --duration seconds, writes the CSV, and exits 0.
"""
from __future__ import annotations

import argparse
import csv
import math
import sys
import time
from collections import deque
from pathlib import Path

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy

from nav_msgs.msg import Odometry
from std_msgs.msg import Float32, String

TICK_HZ = 5.0
VIEW_FIELDS = ("signal", "latency", "loss", "freshness", "activation", "available")


def clip01(v):
    return min(1.0, max(0.0, v))


class EdgeMonitor:
    """Per-edge QoE evidence from its result-topic arrival process."""

    def __init__(self, node: Node, name: str, res_topic: str, args):
        self.name = name
        self.args = args
        self.arrivals = deque()      # wall-clock arrival stamps
        self.sig_override = None
        self.t_start = time.monotonic()   # monitor birth, for window warm-up
        qos = QoSProfile(depth=10, reliability=ReliabilityPolicy.BEST_EFFORT)
        node.create_subscription(String, res_topic, self._on_res, qos)
        node.create_subscription(
            Float32, f"{name}/signal_override", self._on_sig, 10
        )

    def _on_res(self, _msg) -> None:
        self.arrivals.append(time.monotonic())

    def _on_sig(self, msg) -> None:
        self.sig_override = clip01(msg.data)

    def view(self, now: float, robot_xy, antenna_xy) -> dict:
        a = self.args
        win = a.window_s
        while self.arrivals and self.arrivals[0] < now - win:
            self.arrivals.popleft()

        # ---- signal: radial model (or override) --------------------------
        if self.sig_override is not None:
            sig = self.sig_override
        else:
            d = math.hypot(robot_xy[0] - antenna_xy[0], robot_xy[1] - antenna_xy[1])
            sig = clip01(1.0 - (d - a.full_radius) / max(1e-6, a.zero_radius - a.full_radius))

        # ---- result-arrival process --------------------------------------
        age = (now - self.arrivals[-1]) if self.arrivals else float("inf")
        t_exp = 1.0 / a.expected_rate
        latency = clip01((age - t_exp) / max(1e-6, a.latency_horizon - t_exp))
        # effective window: never larger than the monitor's own lifetime,
        # otherwise the first `window_s` seconds of every recording would
        # report near-total loss on a perfectly healthy link.
        eff_win = min(win, max(1e-6, now - self.t_start))
        expected_n = eff_win * a.expected_rate
        loss = clip01(1.0 - len(self.arrivals) / max(1e-6, expected_n))
        freshness = clip01(age / a.freshness_horizon)
        gaps = 0
        arr = list(self.arrivals)
        for t0, t1 in zip(arr, arr[1:]):
            if t1 - t0 > a.gap_s:
                gaps += 1
        activation = clip01(gaps / a.gap_ref)
        available = 1.0 if age <= a.avail_timeout else 0.0
        return {
            "signal": round(sig, 4),
            "latency": round(latency, 4),
            "loss": round(loss, 4),
            "freshness": round(freshness, 4),
            "activation": round(activation, 4),
            "available": available,
        }


class SemanticMapPrior:
    """Zone prior from a signal-mapper pointcloud_data.txt (x y z rgb conf
    [size]) — non-GREEN cells near the robot raise the prior."""

    # The signal mapper packs rgb as struct.pack('BBBB', b, g, r, 0) read as
    # uint32: its saved artefacts encode GREEN as 16776960.0 (r=255,g=255,b=0
    # table used by the map services); one mapper node also emits 65535.0 for
    # GREEN via its alternate colour table.  Accept both.
    GREEN_CODES = (16776960.0, 65535.0)

    def __init__(self, path: Path, radius: float = 1.0):
        self.pts = []
        self.radius = radius
        for line in path.read_text().splitlines():
            parts = line.split()
            if len(parts) >= 4:
                try:
                    x, y, rgb = float(parts[0]), float(parts[1]), float(parts[3])
                    self.pts.append((x, y, rgb))
                except ValueError:
                    continue

    def prior(self, x: float, y: float) -> float:
        near = [p for p in self.pts if math.hypot(p[0] - x, p[1] - y) <= self.radius]
        if not near:
            return 0.0
        bad = sum(1 for p in near if p[2] not in self.GREEN_CODES)
        return clip01(bad / len(near))


class Recorder(Node):
    def __init__(self, args):
        super().__init__("dca_stream_recorder")
        self.args = args
        self.pose = None
        qos = QoSProfile(depth=10, reliability=ReliabilityPolicy.BEST_EFFORT)
        self.create_subscription(Odometry, args.odom, self._on_odom, qos)
        self.edges = {}
        self.antennas = {}
        for spec in args.edge:
            name, topic = spec.split(":", 1)
            self.edges[name] = EdgeMonitor(self, name, topic, args)
        for spec in args.antenna:
            name, xy = spec.split(":", 1)
            x, y = (float(v) for v in xy.split(","))
            self.antennas[name] = (x, y)
        self.semmap = SemanticMapPrior(Path(args.semantic_map)) if args.semantic_map else None
        self.rows = []
        self.t0 = None
        self.timer = self.create_timer(1.0 / TICK_HZ, self._tick)

    def _on_odom(self, msg) -> None:
        self.pose = (msg.pose.pose.position.x, msg.pose.pose.position.y)

    def _analytic_zone_prior(self, x: float, y: float) -> float:
        names = sorted(self.antennas)
        if len(names) < 2:
            return 0.0
        (ax, ay), (bx, by) = self.antennas[names[0]], self.antennas[names[1]]
        da = math.hypot(x - ax, y - ay)
        db = math.hypot(x - bx, y - by)
        return math.exp(-((da - db) ** 2) / (2 * self.args.zone_sigma**2))

    def _tick(self) -> None:
        if self.pose is None:
            return
        now = time.monotonic()
        if self.t0 is None:
            # warm-up gate: recording starts only once EVERY edge has
            # delivered at least one result (or after warmup_max seconds,
            # so a genuinely dead edge cannot block a no_alt-mode run).
            all_alive = all(len(m.arrivals) > 0 for m in self.edges.values())
            if not all_alive and now - min(m.t_start for m in self.edges.values()) < self.args.warmup_max:
                return
            self.t0 = now
            self.get_logger().info("recording started")
        t = now - self.t0
        x, y = self.pose
        if self.semmap is not None:
            zp = self.semmap.prior(x, y)
        else:
            zp = self._analytic_zone_prior(x, y)
        row = {
            "t": round(t, 3), "x": round(x, 3), "y": round(y, 3),
            "scenario": self.args.scenario,
            "hover_t0": self.args.hover_window[0] if self.args.hover_window else -1.0,
            "hover_t1": self.args.hover_window[1] if self.args.hover_window else -1.0,
            "zone_prior": round(zp, 4),
        }
        for name, mon in self.edges.items():
            v = mon.view(now, (x, y), self.antennas.get(name, (0.0, 0.0)))
            for fld in VIEW_FIELDS:
                row[f"{name}_{fld}"] = v[fld]
        self.rows.append(row)
        if t >= self.args.duration:
            self._finish()

    def _finish(self) -> None:
        out = Path(self.args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        caps = sorted(self.edges)
        fields = ["t", "x", "y", "scenario", "hover_t0", "hover_t1", "zone_prior"] + [
            f"{c}_{f}" for c in caps for f in VIEW_FIELDS
        ]
        with open(out, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(self.rows)
        self.get_logger().info(f"wrote {len(self.rows)} ticks -> {out}")
        raise SystemExit(0)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--edge", action="append", required=True,
                    help="NAME:/result_topic (repeat per edge)")
    ap.add_argument("--antenna", action="append", required=True,
                    help="NAME:x,y antenna position in the odom frame")
    ap.add_argument("--odom", default="/odom")
    ap.add_argument("--out", required=True)
    ap.add_argument("--scenario", choices=("crossing", "hovering"), required=True)
    ap.add_argument("--duration", type=float, default=60.0)
    ap.add_argument("--hover-window", nargs=2, type=float, default=None,
                    metavar=("T0", "T1"))
    ap.add_argument("--semantic-map", default=None,
                    help="signal-mapper pointcloud_data.txt for the zone prior")
    ap.add_argument("--full-radius", type=float, default=3.0,
                    help="radius of full signal around the antenna [m]")
    ap.add_argument("--zero-radius", type=float, default=9.0,
                    help="radius where signal reaches 0 [m]")
    ap.add_argument("--zone-sigma", type=float, default=1.5,
                    help="width of the analytic boundary-band prior [m]")
    ap.add_argument("--expected-rate", type=float, default=10.0,
                    help="expected result rate per edge [Hz]")
    ap.add_argument("--latency-horizon", type=float, default=1.0,
                    help="result age mapped to latency pressure 1.0 [s]")
    ap.add_argument("--freshness-horizon", type=float, default=1.5)
    ap.add_argument("--avail-timeout", type=float, default=3.0)
    ap.add_argument("--gap-s", type=float, default=0.5)
    ap.add_argument("--gap-ref", type=float, default=4.0)
    ap.add_argument("--window-s", type=float, default=5.0)
    ap.add_argument("--warmup-max", type=float, default=8.0,
                    help="max wait for first results before recording starts")
    args, ros_args = ap.parse_known_args()
    if args.scenario == "hovering" and args.hover_window is None:
        args.hover_window = (10.0, 20.0)

    rclpy.init(args=ros_args)
    node = Recorder(args)
    try:
        rclpy.spin(node)
    except SystemExit:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()

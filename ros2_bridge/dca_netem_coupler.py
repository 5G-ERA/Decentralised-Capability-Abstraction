#!/usr/bin/env python3
"""Position-coupled network emulation (OPTIONAL, advanced) — ROS 2 Foxy+.

Couples REAL network impairment to the VIRTUAL robot position: reads /odom,
computes each edge's radial signal (same two-antenna model as the recorder),
and shapes the sim PC's egress traffic toward each edge's IP with tc/netem
(delay/jitter/loss grow as the robot leaves that edge's coverage).

Why egress-only shaping works: delaying/dropping the uplink images to an
edge delays/drops that edge's results pipeline, which is exactly what the
recorder measures on /res_X arrival.  All shaping happens on the (Linux)
sim PC with per-destination-IP filters, so it works regardless of the edge
machines' OS (Windows Surface included) and never touches the other edge.

Run it BEFORE the scenario driver and keep it running for the whole run;
Ctrl-C restores a clean qdisc.  Requires passwordless sudo for tc:
    echo "$USER ALL=(root) NOPASSWD: $(command -v tc)" | sudo tee /etc/sudoers.d/dca-tc

Usage:
  python3 dca_netem_coupler.py --iface wlp2s0 \
      --edge "C_edge_A:192.168.1.10:-6.0,0.0" \
      --edge "C_edge_B:192.168.1.11:6.5,0.0" \
      --full-radius 3.0 --zero-radius 9.0 \
      --max-delay-ms 250 --jitter-frac 0.3 --max-loss-pct 15
  (calibrate --max-* from the Wi-Fi characterization walks; see
   protocol/TESTING_PROTOCOL.md Appendix C)
"""
from __future__ import annotations

import argparse
import math
import shutil
import signal
import subprocess
import sys

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy

from nav_msgs.msg import Odometry


def sh(args, check=True, dry=False):
    cmd = ["sudo", "-n", shutil.which("tc") or "tc"] + args
    if dry:
        print("[dry-run]", " ".join(cmd))
        return 0
    r = subprocess.run(cmd, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"tc failed: {' '.join(args)}\n{r.stderr.strip()}")
    return r.returncode


class Coupler(Node):
    def __init__(self, args):
        super().__init__("dca_netem_coupler")
        self.args = args
        self.pose = None
        self.edges = []          # (name, ip, (x, y), band)
        for i, spec in enumerate(args.edge):
            name, ip, xy = spec.split(":", 2)
            x, y = (float(v) for v in xy.split(","))
            self.edges.append((name, ip, (x, y), 4 + i))
        qos = QoSProfile(depth=10, reliability=ReliabilityPolicy.BEST_EFFORT)
        self.create_subscription(Odometry, args.odom, self._on_odom, qos)
        self._setup()
        self.timer = self.create_timer(args.period, self._tick)
        self._last = {}

    def _on_odom(self, msg) -> None:
        p = msg.pose.pose.position
        self.pose = (p.x, p.y)

    # ------------------------------------------------------------------ #
    def _setup(self) -> None:
        a = self.args
        bands = 3 + len(self.edges)
        sh(["qdisc", "del", "dev", a.iface, "root"], check=False, dry=a.dry_run)
        sh(["qdisc", "add", "dev", a.iface, "root", "handle", "1:", "prio",
            "bands", str(bands),
            "priomap"] + ["0"] * 16, dry=a.dry_run)
        for name, ip, _, band in self.edges:
            sh(["qdisc", "add", "dev", a.iface, "parent", f"1:{band}",
                "handle", f"{band}0:", "netem", "delay", "0ms"], dry=a.dry_run)
            sh(["filter", "add", "dev", a.iface, "parent", "1:",
                "protocol", "ip", "prio", "1", "u32",
                "match", "ip", "dst", f"{ip}/32", "flowid", f"1:{band}"], dry=a.dry_run)
            self.get_logger().info(f"shaping {name} -> {ip} on band 1:{band}")

    def teardown(self) -> None:
        sh(["qdisc", "del", "dev", self.args.iface, "root"],
           check=False, dry=self.args.dry_run)
        self.get_logger().info("qdisc restored")

    # ------------------------------------------------------------------ #
    def _signal(self, antenna) -> float:
        a = self.args
        d = math.hypot(self.pose[0] - antenna[0], self.pose[1] - antenna[1])
        return min(1.0, max(0.0, 1.0 - (d - a.full_radius) /
                            max(1e-6, a.zero_radius - a.full_radius)))

    def _tick(self) -> None:
        if self.pose is None:
            return
        a = self.args
        for name, ip, antenna, band in self.edges:
            strain = 1.0 - self._signal(antenna)
            # sub-linear onset, calibrated ceilings from the Wi-Fi walks
            k = strain ** 1.5
            delay = round(a.max_delay_ms * k)
            jitter = max(1, round(delay * a.jitter_frac)) if delay else 0
            loss = round(a.max_loss_pct * k, 1)
            key = (delay, jitter, loss)
            if self._last.get(name) == key:
                continue
            self._last[name] = key
            netem = ["delay", f"{delay}ms"]
            if jitter:
                netem += [f"{jitter}ms"]
            if loss > 0:
                netem += ["loss", f"{loss}%"]
            try:
                sh(["qdisc", "change", "dev", a.iface, "parent", f"1:{band}",
                    "handle", f"{band}0:", "netem"] + netem, dry=a.dry_run)
                self.get_logger().info(
                    f"{name}: strain={strain:.2f} -> delay {delay}ms±{jitter} loss {loss}%")
            except RuntimeError as e:
                self.get_logger().error(str(e))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--iface", required=True, help="egress interface of the sim PC")
    ap.add_argument("--edge", action="append", required=True,
                    help='"NAME:IP:x,y" per edge (antenna position in odom frame)')
    ap.add_argument("--odom", default="/odom")
    ap.add_argument("--full-radius", type=float, default=3.0)
    ap.add_argument("--zero-radius", type=float, default=9.0)
    ap.add_argument("--max-delay-ms", type=float, default=250.0)
    ap.add_argument("--jitter-frac", type=float, default=0.3)
    ap.add_argument("--max-loss-pct", type=float, default=15.0)
    ap.add_argument("--period", type=float, default=1.0)
    ap.add_argument("--dry-run", action="store_true")
    args, ros_args = ap.parse_known_args()

    rclpy.init(args=ros_args)
    node = Coupler(args)
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.teardown()
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Pre-session preflight for the DCA campaign — ROS 2 (Foxy+), sim PC.

Run this BEFORE every recording session (and after any restart).  It checks
everything that has historically ruined runs, and prints a green/red board:

  [1] /odom publishing (sim up, robot spawned)
  [2] /image_raw ~15 Hz (camera plugin alive)
  [3] /res_A ~10 Hz (edge A chain: client -> server -> detector -> remap)
  [4] /res_B ~10 Hz (edge B chain)
  [5] no leftover tc qdisc on the egress interface (forgotten fault rule)
  [6] disk space for streams
  [7] DDS isolation hint (optional, with --expect-b-dead during a no_alt
      window: /res_B must be SILENT; if it still arrives, domains are merged)

Usage:
  python3 dca_preflight.py [--iface wlp2s0] [--seconds 8] [--expect-b-dead]
Exit code 0 = all green; 1 = at least one red.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import time

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy

from nav_msgs.msg import Odometry
from sensor_msgs.msg import Image
from std_msgs.msg import String


class Counter(Node):
    def __init__(self, seconds: float):
        super().__init__("dca_preflight")
        self.counts = {"/odom": 0, "/image_raw": 0, "/res_A": 0, "/res_B": 0}
        qos = QoSProfile(depth=10, reliability=ReliabilityPolicy.BEST_EFFORT)
        self.create_subscription(Odometry, "/odom", lambda m: self._n("/odom"), qos)
        self.create_subscription(Image, "/image_raw", lambda m: self._n("/image_raw"), qos)
        self.create_subscription(String, "/res_A", lambda m: self._n("/res_A"), qos)
        self.create_subscription(String, "/res_B", lambda m: self._n("/res_B"), qos)
        self.deadline = time.monotonic() + seconds

    def _n(self, k):
        self.counts[k] += 1


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--iface", default=None, help="egress interface to check for leftover tc rules")
    ap.add_argument("--seconds", type=float, default=8.0)
    ap.add_argument("--expect-b-dead", action="store_true",
                    help="no_alt window check: /res_B must be silent")
    args, ros_args = ap.parse_known_args()

    rclpy.init(args=ros_args)
    node = Counter(args.seconds)
    while time.monotonic() < node.deadline:
        rclpy.spin_once(node, timeout_sec=0.2)
    node.destroy_node()
    rclpy.shutdown()

    ok = True
    results = []

    def check(name, cond, detail):
        nonlocal ok
        results.append(("PASS" if cond else "FAIL", name, detail))
        ok = ok and cond

    s = args.seconds
    c = node.counts
    check("sim /odom", c["/odom"] / s > 5, f"{c['/odom']/s:.1f} Hz (need >5)")
    check("camera /image_raw", c["/image_raw"] / s > 8, f"{c['/image_raw']/s:.1f} Hz (need >8)")
    check("edge A /res_A", c["/res_A"] / s > 5, f"{c['/res_A']/s:.1f} Hz (need >5)")
    if args.expect_b_dead:
        check("edge B SILENT (no_alt)", c["/res_B"] == 0,
              f"{c['/res_B']} msgs (must be 0 — else DDS domains are MERGED "
              f"or the server was not stopped)")
    else:
        check("edge B /res_B", c["/res_B"] / s > 5, f"{c['/res_B']/s:.1f} Hz (need >5)")

    if args.iface:
        try:
            out = subprocess.run(["tc", "qdisc", "show", "dev", args.iface],
                                 capture_output=True, text=True).stdout
            clean = ("noqueue" in out or "fq_codel" in out or "mq" in out or
                     "pfifo_fast" in out) and "netem" not in out and "prio" not in out
            check("tc clean on " + args.iface, clean, out.strip().splitlines()[0] if out else "?")
        except FileNotFoundError:
            check("tc clean", False, "tc not found")

    free_gb = shutil.disk_usage(".").free / 1e9
    check("disk space", free_gb > 1.0, f"{free_gb:.1f} GB free")

    print("\n=== DCA PREFLIGHT ===")
    for status, name, detail in results:
        print(f"  [{status}] {name:<24} {detail}")
    print("=> " + ("ALL GREEN — record away" if ok else "RED items above — fix BEFORE recording"))
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()

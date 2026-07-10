#!/usr/bin/env python3
"""Fake robot + fake edges — ROS 2 (Foxy+) node for the NO-GAZEBO rehearsal.

Lets you exercise the ENTIRE recording pipeline (preflight, scenario driver,
stream recorder, offline benchmark) on any machine with ROS 2 and no
simulator: a point robot integrates /cmd_vel into /odom (differential-drive
kinematics), and two fake edges publish String results on /res_A and /res_B
at a configurable rate.  Also publishes /image_raw headers-only images at
15 Hz so the preflight camera check passes.

Degradation knobs (to rehearse fault modes without a real network):
  --kill-b            never publish /res_B (rehearses no_alt)
  --b-loss 0.15       drop 15% of /res_B messages (rehearses degraded)
  --b-delay-ms 250    delay /res_B publication (rehearses degraded)

Usage (rehearsal recipe in protocol/TESTING_PROTOCOL.md Appendix D):
  python3 fake_robot.py                  # healthy robot + both edges
  python3 fake_robot.py --kill-b        # edge B dead
"""
from __future__ import annotations

import argparse
import math
import random
import time

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy

from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry
from sensor_msgs.msg import Image
from std_msgs.msg import String


class FakeRobot(Node):
    def __init__(self, args):
        super().__init__("fake_robot")
        self.args = args
        self.x, self.y, self.yaw = args.start_x, args.start_y, 0.0
        self.v, self.w = 0.0, 0.0
        self.rng = random.Random(42)
        qos = QoSProfile(depth=10, reliability=ReliabilityPolicy.BEST_EFFORT)
        self.create_subscription(Twist, "/cmd_vel", self._on_cmd, 10)
        self.pub_odom = self.create_publisher(Odometry, "/odom", qos)
        self.pub_img = self.create_publisher(Image, "/image_raw", qos)
        self.pub_a = self.create_publisher(String, "/res_A", 10)
        self.pub_b = self.create_publisher(String, "/res_B", 10)
        self._pending_b = []          # (due_time, msg) for delayed B results
        self.create_timer(0.05, self._integrate)          # 20 Hz kinematics
        self.create_timer(1.0 / 15.0, self._camera)       # 15 Hz camera
        self.create_timer(1.0 / args.res_rate, self._results)
        self.create_timer(0.01, self._flush_delayed)
        self.get_logger().info(
            f"fake robot at ({self.x:.1f}, {self.y:.1f}); edges: A alive, "
            f"B {'DEAD' if args.kill_b else 'alive'} "
            f"(loss {args.b_loss:.0%}, delay {args.b_delay_ms:.0f} ms)")

    def _on_cmd(self, m: Twist) -> None:
        self.v, self.w = m.linear.x, m.angular.z

    def _integrate(self) -> None:
        dt = 0.05
        self.yaw += self.w * dt
        self.x += self.v * math.cos(self.yaw) * dt
        self.y += self.v * math.sin(self.yaw) * dt
        o = Odometry()
        o.header.frame_id = "odom"
        o.pose.pose.position.x = self.x
        o.pose.pose.position.y = self.y
        o.pose.pose.orientation.z = math.sin(self.yaw / 2.0)
        o.pose.pose.orientation.w = math.cos(self.yaw / 2.0)
        self.pub_odom.publish(o)

    def _camera(self) -> None:
        img = Image()
        img.header.frame_id = "camera_link_optical"
        img.height, img.width, img.encoding = 4, 4, "rgb8"
        img.step = 12
        img.data = bytes(48)
        self.pub_img.publish(img)

    def _results(self) -> None:
        msg = String()
        msg.data = '{"detections": []}'
        self.pub_a.publish(msg)
        if self.args.kill_b:
            return
        if self.rng.random() < self.args.b_loss:
            return
        if self.args.b_delay_ms > 0:
            self._pending_b.append((time.monotonic() + self.args.b_delay_ms / 1000.0, msg))
        else:
            self.pub_b.publish(msg)

    def _flush_delayed(self) -> None:
        now = time.monotonic()
        while self._pending_b and self._pending_b[0][0] <= now:
            _, msg = self._pending_b.pop(0)
            self.pub_b.publish(msg)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start-x", type=float, default=-6.0)
    ap.add_argument("--start-y", type=float, default=0.0)
    ap.add_argument("--res-rate", type=float, default=10.0)
    ap.add_argument("--kill-b", action="store_true")
    ap.add_argument("--b-loss", type=float, default=0.0)
    ap.add_argument("--b-delay-ms", type=float, default=0.0)
    args, ros_args = ap.parse_known_args()

    rclpy.init(args=ros_args)
    node = FakeRobot(args)
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()

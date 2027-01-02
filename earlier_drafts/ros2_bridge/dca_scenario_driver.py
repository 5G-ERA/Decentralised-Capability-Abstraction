#!/usr/bin/env python3
"""DCA scenario driver — ROS 2 (Foxy+) node, stdlib + rclpy only.

The SUMMIT_XL_SWTICHOVER simulation has no navigation stack; this driver
executes the two benchmark scenarios open-loop over /cmd_vel with /odom
feedback (simple go-to-goal P-controller, differential drive):

  goto       reposition to waypoint A and stop (NOT recorded — run this
             BEFORE starting the recorder, so the repositioning leg never
             contaminates a crossing stream).

  crossing   drive from waypoint A to waypoint B at constant cruise speed
             (crossing the edge boundary once), then stop.

  hovering   drive to the midpoint between A and B, then oscillate along
             the A-B axis with the given amplitude/period for the given
             duration (boundary hovering), then stop.

Pick waypoints with a clear line of sight in the world (the turtlebot3_house
hallway works well); the driver has a stall guard but no obstacle avoidance.

Usage (NOTE the equals form for waypoints: argparse rejects a separate
"-6.0,0.0" token as an unknown option):
  python3 dca_scenario_driver.py --mode goto      --wp-a="-6.0,0.0" --wp-b="6.5,0.0"
  python3 dca_scenario_driver.py --mode crossing  --wp-a="-6.0,0.0" --wp-b="6.5,0.0"
  python3 dca_scenario_driver.py --mode hovering  --wp-a="-6.0,0.0" --wp-b="6.5,0.0" \
      --hover-amplitude 0.8 --hover-period 6.0 --duration 30
"""
from __future__ import annotations

import argparse
import math
import time

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy

from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry


def yaw_from_quat(q) -> float:
    return math.atan2(2.0 * (q.w * q.z + q.x * q.y),
                      1.0 - 2.0 * (q.y * q.y + q.z * q.z))


def ang_norm(a: float) -> float:
    while a > math.pi:
        a -= 2 * math.pi
    while a < -math.pi:
        a += 2 * math.pi
    return a


class Driver(Node):
    def __init__(self, args):
        super().__init__("dca_scenario_driver")
        self.args = args
        self.pose = None
        self.yaw = 0.0
        qos = QoSProfile(depth=10, reliability=ReliabilityPolicy.BEST_EFFORT)
        self.create_subscription(Odometry, args.odom, self._on_odom, qos)
        self.pub = self.create_publisher(Twist, args.cmd_vel, 10)
        self.t_start = None
        self.phase = "goto_start"
        self.stall_t = None
        self.stall_pose = None
        self.timer = self.create_timer(0.05, self._tick)

        ax, ay = args.wp_a
        bx, by = args.wp_b
        self.wa, self.wb = (ax, ay), (bx, by)
        self.mid = ((ax + bx) / 2.0, (ay + by) / 2.0)
        n = math.hypot(bx - ax, by - ay)
        self.axis = ((bx - ax) / n, (by - ay) / n)

    def _on_odom(self, msg) -> None:
        p = msg.pose.pose.position
        self.pose = (p.x, p.y)
        self.yaw = yaw_from_quat(msg.pose.pose.orientation)

    # ------------------------------------------------------------------ #
    def _cmd(self, v: float, w: float) -> None:
        m = Twist()
        m.linear.x = v
        m.angular.z = w
        self.pub.publish(m)

    def _goto(self, goal, speed) -> bool:
        """P-controller step toward goal; True when reached."""
        gx, gy = goal
        x, y = self.pose
        d = math.hypot(gx - x, gy - y)
        if d < self.args.goal_tol:
            self._cmd(0.0, 0.0)
            return True
        heading = math.atan2(gy - y, gx - x)
        err = ang_norm(heading - self.yaw)
        # skid-steer: el giro en el sitio no vence la friccion de las 4 ruedas
        # (w_cmd=0.7 -> ~0.01 rad/s reales); si el objetivo queda detras,
        # conducir marcha atras en vez de dar media vuelta
        if abs(err) > math.pi / 2:
            err_b = ang_norm(err - math.pi)
            if abs(err_b) > 0.5:
                self._cmd(0.0, max(-self.args.turn_speed, min(self.args.turn_speed, 1.5 * err_b)))
            else:
                self._cmd(-min(speed, 0.8 * d + 0.1),
                          max(-self.args.turn_speed, min(self.args.turn_speed, 1.2 * err_b)))
            return False
        if abs(err) > 0.5:
            self._cmd(0.0, max(-self.args.turn_speed, min(self.args.turn_speed, 1.5 * err)))
        else:
            self._cmd(min(speed, 0.8 * d + 0.1),
                      max(-self.args.turn_speed, min(self.args.turn_speed, 1.2 * err)))
        return False

    def _check_stall(self) -> None:
        now = time.monotonic()
        if self.stall_pose is None or \
           math.hypot(self.pose[0] - self.stall_pose[0], self.pose[1] - self.stall_pose[1]) > 0.10:
            self.stall_pose = self.pose
            self.stall_t = now
            return
        if now - self.stall_t > self.args.stall_timeout:
            self.get_logger().error(
                "STALL: no progress for %.0f s at (%.2f, %.2f) — aborting run "
                "(respawn the robot and choose clearer waypoints)"
                % (self.args.stall_timeout, self.pose[0], self.pose[1])
            )
            self._cmd(0.0, 0.0)
            raise SystemExit(2)

    # ------------------------------------------------------------------ #
    def _tick(self) -> None:
        if self.pose is None:
            return
        if self.t_start is None:
            self.t_start = time.monotonic()
        t = time.monotonic() - self.t_start
        a = self.args
        self._check_stall()

        if a.mode == "goto":
            if self._goto(self.wa, a.speed):
                self._cmd(0.0, 0.0)
                self.get_logger().info("repositioned at start waypoint")
                raise SystemExit(0)
        elif a.mode == "crossing":
            if self.phase == "goto_start":
                if self._goto(self.wa, a.speed):
                    self.phase = "cross"
                    self.get_logger().info("at start waypoint — crossing now")
            elif self.phase == "cross":
                if self._goto(self.wb, a.speed):
                    self.get_logger().info("crossing complete")
                    self._cmd(0.0, 0.0)
                    raise SystemExit(0)
        else:  # hovering
            if self.phase == "goto_start":
                if self._goto(self.mid, a.speed):
                    self.phase = "hover"
                    self.hover_t0 = time.monotonic()
                    self.get_logger().info("at boundary midpoint — hovering")
            elif self.phase == "hover":
                th = time.monotonic() - self.hover_t0
                if th > a.duration:
                    self._cmd(0.0, 0.0)
                    self.get_logger().info("hovering complete")
                    raise SystemExit(0)
                off = a.hover_amplitude * math.sin(2 * math.pi * th / a.hover_period)
                goal = (self.mid[0] + off * self.axis[0],
                        self.mid[1] + off * self.axis[1])
                self._goto(goal, a.speed)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=("goto", "crossing", "hovering"), required=True)
    ap.add_argument("--wp-a", type=lambda s: tuple(float(v) for v in s.split(",")), required=True)
    ap.add_argument("--wp-b", type=lambda s: tuple(float(v) for v in s.split(",")), required=True)
    ap.add_argument("--speed", type=float, default=0.45)
    ap.add_argument("--turn-speed", type=float, default=0.7)
    ap.add_argument("--goal-tol", type=float, default=0.30)
    ap.add_argument("--duration", type=float, default=30.0, help="hover duration [s]")
    ap.add_argument("--hover-amplitude", type=float, default=0.8)
    ap.add_argument("--hover-period", type=float, default=6.0)
    ap.add_argument("--stall-timeout", type=float, default=12.0)
    ap.add_argument("--odom", default="/odom")
    ap.add_argument("--cmd-vel", default="/cmd_vel")
    args, ros_args = ap.parse_known_args()

    rclpy.init(args=ros_args)
    node = Driver(args)
    try:
        rclpy.spin(node)
    except SystemExit as e:
        raise e
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()

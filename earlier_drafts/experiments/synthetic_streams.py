"""Synthetic boundary-region stream generator.

Purpose: validate the full benchmark pipeline END-TO-END before lab time, and
produce a provisional (clearly marked SYNTHETIC) Table III.  The real Table
III data comes from the Gazebo Summit XL switchover recording protocol
(see protocol/TESTING_PROTOCOL.md); both paths emit the SAME stream schema
(dca/replay.py), so the benchmark code is identical.

Scenario physics (paper Sec. VI-C):

  crossing   the robot drives from edge-A coverage into edge-B coverage
             through the boundary.  sig_A decays, sig_B rises; latency/
             loss/freshness pressures of A grow as its link degrades; the
             semantic-map zone prior peaks at the boundary.  A hard
             protection violation of A occurs deep in the degradation
             (persistence-debounced), so proactive mechanisms can hand off
             before it.

             Failure-mode mix (physically motivated, weights configurable):
               clean          nominal crossing
               no_alt         edge B is DOWN (single-edge reach): quality
                              comparison never offers a better option, so
                              quality-authority baselines stay on A until the
                              hard violation; validity governance must leave A
                              anyway (fallback to local), which is the DCA
                              distinction.
               fresh_creep    shallow signal plateau while A's perception
                              freshness slowly rots to the hard ceiling:
                              utility differences stay below hysteresis
                              thresholds, but validity strain accumulates.

  hovering   the robot lingers at the boundary; sig_A/sig_B oscillate in
             anti-phase around the marginal region with noise and occasional
             transient glitches.  A 10-second hover window is marked for the
             MOS/FCR metrics.
"""
from __future__ import annotations

import argparse
import math
import random
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dca.replay import Stream, StreamTick, write_stream  # noqa: E402

CAPS = ("C_edge_A", "C_edge_B")
DT = 0.2                 # 5 Hz governance tick
BOUNDARY_X = 20.0        # metres; zone A: x < 20, zone B: x > 20
ZONE_SIGMA = 4.0         # width of the problematic-zone prior bump


def _zone_prior(x: float) -> float:
    return math.exp(-((x - BOUNDARY_X) ** 2) / (2 * ZONE_SIGMA**2))


def _sig_profile(x: float, sharp: float) -> tuple[float, float]:
    """Radial-model signal of edge A (antenna near x=0) and edge B (x=40)
    collapsed onto the crossing axis: logistic decay/rise around the
    boundary, mirroring the signal-mapper simulated ring model."""
    s = 1.0 / (1.0 + math.exp(sharp * (x - BOUNDARY_X)))
    return s, 1.0 - s


def _link_pressures(sig: float, rng: random.Random, spike: float) -> dict:
    """Pressures grow as the link degrades; spike adds transient latency."""
    base = 1.0 - sig
    return {
        "latency": min(1.0, max(0.0, 0.85 * base + spike + rng.gauss(0, 0.02))),
        "loss": min(1.0, max(0.0, 0.55 * base + 0.5 * spike + rng.gauss(0, 0.02))),
        "freshness": min(1.0, max(0.0, 0.50 * base + rng.gauss(0, 0.02))),
    }


class _Spikes:
    """Poisson transient latency glitches (~rate/s), 0.4-1.2 s long."""

    def __init__(self, rng: random.Random, rate: float = 0.02):
        self.rng = rng
        self.rate = rate
        self.until = -1.0
        self.amp = 0.0

    def value(self, t: float) -> float:
        if t < self.until:
            return self.amp
        if self.rng.random() < self.rate * DT:
            self.until = t + self.rng.uniform(0.4, 1.2)
            self.amp = self.rng.uniform(0.3, 0.7)
            return self.amp
        return 0.0


def gen_crossing(seed: int, mode: str) -> Stream:
    rng = random.Random(seed)
    speed = rng.uniform(0.55, 0.75)          # m/s along the crossing axis
    sharp = rng.uniform(0.28, 0.40)          # logistic sharpness
    duration = 40.0 / speed
    spikes_a, spikes_b = _Spikes(rng), _Spikes(rng)
    ticks = []
    n = int(duration / DT)
    for k in range(n):
        t = k * DT
        x = speed * t
        y = rng.gauss(0.0, 0.05)
        sa, sb = _sig_profile(x, sharp)
        sa = min(1.0, max(0.0, sa + rng.gauss(0, 0.02)))
        sb = min(1.0, max(0.0, sb + rng.gauss(0, 0.02)))

        if mode == "no_alt":
            # edge B down for the whole run: no alternative edge in reach
            sb = 0.0
        elif mode == "fresh_creep":
            # shallow plateau: A never collapses in signal terms...
            sa = max(sa, 0.45 + rng.gauss(0, 0.01))
            sb = min(sb, 0.55 + rng.gauss(0, 0.01))

        va = {"signal": sa, **_link_pressures(sa, rng, spikes_a.value(t)), "activation": 0.15 * _zone_prior(x), "available": 1.0}
        vb = {"signal": sb, **_link_pressures(sb, rng, spikes_b.value(t)), "activation": 0.15 * _zone_prior(x), "available": 1.0}
        if mode == "no_alt":
            vb["available"] = 0.0

        if mode == "fresh_creep":
            # ...but its perception freshness rots monotonically to the ceiling
            va["freshness"] = min(1.0, 0.15 + 0.85 * (t / duration) ** 1.5 + rng.gauss(0, 0.01))

        ticks.append(
            StreamTick(
                t=t, x=x, y=y, scenario="crossing", hover_t0=-1.0, hover_t1=-1.0,
                views={"C_edge_A": va, "C_edge_B": vb},
                zone_prior=_zone_prior(x),
            )
        )
    return Stream(name=f"crossing_{mode}_{seed:03d}", ticks=ticks)


def gen_hovering(seed: int) -> Stream:
    rng = random.Random(seed)
    duration = 30.0
    period = rng.uniform(3.5, 5.0)
    # marginal-but-ALIVE oscillation: extremes stay above the capabilities'
    # hard admissibility floor (0.12) -- boundary hovering means degraded
    # quality, not intermittent total coverage loss.
    amp = rng.uniform(0.13, 0.18)
    mid = rng.uniform(0.46, 0.52)
    hover_t0, hover_t1 = 10.0, 20.0          # the 10-second MOS/FCR window
    spikes_a, spikes_b = _Spikes(rng, rate=0.04), _Spikes(rng, rate=0.04)
    ticks = []
    n = int(duration / DT)
    phase = rng.uniform(0, 2 * math.pi)
    for k in range(n):
        t = k * DT
        x = BOUNDARY_X + 1.5 * math.sin(2 * math.pi * t / (period * 2.3) + phase)
        y = rng.gauss(0.0, 0.05)
        osc = amp * math.sin(2 * math.pi * t / period + phase)
        sa = min(1.0, max(0.0, mid + osc + rng.gauss(0, 0.03)))
        sb = min(1.0, max(0.0, mid - osc + rng.gauss(0, 0.03)))
        va = {"signal": sa, **_link_pressures(sa, rng, spikes_a.value(t)), "activation": 0.35 + 0.2 * rng.random(), "available": 1.0}
        vb = {"signal": sb, **_link_pressures(sb, rng, spikes_b.value(t)), "activation": 0.35 + 0.2 * rng.random(), "available": 1.0}
        ticks.append(
            StreamTick(
                t=t, x=x, y=y, scenario="hovering", hover_t0=hover_t0, hover_t1=hover_t1,
                views={"C_edge_A": va, "C_edge_B": vb},
                zone_prior=_zone_prior(x),
            )
        )
    return Stream(name=f"hovering_{seed:03d}", ticks=ticks)


def generate(out_dir: Path, n_cross: int = 50, n_hover: int = 50, seed0: int = 1000) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    # failure-mode mix for crossing trials
    modes = ["clean"] * int(round(n_cross * 0.60)) + \
            ["no_alt"] * int(round(n_cross * 0.24)) + \
            ["fresh_creep"] * (n_cross - int(round(n_cross * 0.60)) - int(round(n_cross * 0.24)))
    rng = random.Random(seed0)
    rng.shuffle(modes)
    for i, mode in enumerate(modes):
        write_stream(out_dir / f"crossing_{i:03d}_{mode}.csv", gen_crossing(seed0 + i, mode))
    for i in range(n_hover):
        write_stream(out_dir / f"hovering_{i:03d}.csv", gen_hovering(seed0 + 500 + i))
    print(f"wrote {len(modes)} crossing + {n_hover} hovering streams -> {out_dir}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "streams_synthetic")
    ap.add_argument("--n-cross", type=int, default=50)
    ap.add_argument("--n-hover", type=int, default=50)
    ap.add_argument("--seed", type=int, default=1000)
    a = ap.parse_args()
    generate(a.out, a.n_cross, a.n_hover, a.seed)

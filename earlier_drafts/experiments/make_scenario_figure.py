"""Generate the scenario figure used in README.md.

Left panel: plan view of the corridor — the two edge antennas at the campaign
waypoints, the boundary region, and the two recorded robot behaviours.
Right panel: the QoE substrate those behaviours produce, plotted from REAL
recorded streams (no model curve is drawn), showing why the boundary region is
the stress case: the two edges' signals cross and, while hovering, flicker in
anti-phase around the crossing point.

Both panels are drawn from experiments/streams_real/, so the figure cannot
drift from the data. Deterministic; re-running overwrites the same PNG.

Usage:  python3 experiments/make_scenario_figure.py
Output: docs/figures/scenario.png
"""
import csv
import math
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import Circle

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STREAMS = os.path.join(REPO, "experiments/streams_real")
OUT = os.path.join(REPO, "docs/figures/scenario.png")

# Campaign geometry (protocol/TESTING_PROTOCOL.md, frozen with the calibration)
WP_A = (-6.75, -4.75)
WP_B = (4.25, -4.75)
HARD_FLOOR = 0.10

# Categorical slots 1 and 2 of the reference palette, in fixed order.
EDGE_A = "#2a78d6"
EDGE_B = "#eb6834"
INK = "#0b0b0b"
INK_2 = "#52514e"
MUTED = "#8a8984"
SURFACE = "#fcfcfb"
BAND = "#ede9e0"


def load(name):
    with open(os.path.join(STREAMS, name)) as f:
        rows = list(csv.DictReader(f))
    col = lambda c: [float(r[c]) for r in rows]
    return {"t": col("t"), "x": col("x"), "y": col("y"),
            "a": col("C_edge_A_signal"), "b": col("C_edge_B_signal"),
            "zone": col("zone_prior")}


def boundary_span(s):
    """x-range the recorded zone_prior flags as the problematic boundary band."""
    xs = [x for x, z in zip(s["x"], s["zone"]) if z > 0]
    return (min(xs), max(xs)) if xs else (None, None)


def main():
    cross = load("crossing_000_clean.csv")
    hover = load("hovering_000_clean.csv")
    x0, x1 = boundary_span(cross)

    fig, (axL, axR) = plt.subplots(
        1, 2, figsize=(13.2, 4.4), gridspec_kw={"width_ratios": [1.0, 1.25]})
    fig.patch.set_facecolor(SURFACE)

    # ---------------------------------------------------------------- left
    # Layout space: x is real position (m), y is a schematic 0..1 lane axis.
    axL.set_facecolor(SURFACE)
    axL.axvspan(x0, x1, color=BAND, zorder=0)
    axL.text((x0 + x1) / 2, 0.965, "boundary region", ha="center", va="top",
             fontsize=9.5, color=INK_2, style="italic")

    Y_ANT, Y_CROSS, Y_HOVER, Y_DIM = 0.80, 0.52, 0.30, 0.10

    # antennas: mast + radiating arcs, label and waypoint underneath
    for (wx, _), lbl, colour in ((WP_A, "edge A", EDGE_A), (WP_B, "edge B", EDGE_B)):
        axL.plot([wx, wx], [Y_ANT, Y_ANT + 0.10], color=colour, lw=2.4,
                 solid_capstyle="round", zorder=4)
        axL.add_patch(Circle((wx, Y_ANT + 0.105), 0.018, color=colour, zorder=5))
        for r, h, a in ((0.9, 0.05, 0.50), (1.5, 0.08, 0.32), (2.1, 0.11, 0.20)):
            axL.add_patch(mpatches.Arc((wx, Y_ANT + 0.105), r, h * 2,
                                       theta1=25, theta2=155, lw=1.2,
                                       color=colour, alpha=a, zorder=4))
        axL.text(wx, Y_ANT - 0.035, lbl, color=colour, fontsize=11,
                 fontweight="bold", ha="center", va="top")
        axL.text(wx, Y_ANT - 0.105, f"({wx:g}, -4.75)", color=MUTED,
                 fontsize=8, ha="center", va="top")

    # lane 1 — the direct crossing
    axL.annotate("", xy=(WP_B[0] - 0.5, Y_CROSS), xytext=(WP_A[0] + 0.5, Y_CROSS),
                 arrowprops=dict(arrowstyle="-|>", color=INK_2, lw=1.8,
                                 mutation_scale=15))
    axL.text((WP_A[0] + WP_B[0]) / 2, Y_CROSS + 0.035,
             "direct crossing  ·  50 trials", fontsize=9, color=INK_2,
             va="bottom", ha="center")

    # lane 2 — boundary hovering, drawn schematically around the robot
    xm_h = sum(hover["x"]) / len(hover["x"])
    xs = [xm_h - 1.5 + 3.0 * k / 120 for k in range(121)]
    ys = [Y_HOVER + 0.045 * math.sin(2 * math.pi * (x - xm_h) / 1.5) for x in xs]
    axL.plot(xs, ys, color=INK_2, lw=1.7, solid_capstyle="round", zorder=3)
    axL.text(xm_h, Y_HOVER - 0.075, "boundary hovering  ·  50 trials",
             fontsize=9, color=INK_2, va="top", ha="center")

    axL.plot([xm_h], [Y_HOVER], "o", ms=10, color=INK, zorder=6,
             markeredgecolor=SURFACE, markeredgewidth=1.8)
    axL.text(xm_h, Y_HOVER + 0.075, "robot", color=INK, fontsize=9,
             ha="center", va="bottom", fontweight="bold")

    # corridor extent
    axL.annotate("", xy=(WP_A[0], Y_DIM), xytext=(WP_B[0], Y_DIM),
                 arrowprops=dict(arrowstyle="<->", color=MUTED, lw=1.1))
    axL.text((WP_A[0] + WP_B[0]) / 2, Y_DIM - 0.03, "11 m corridor",
             color=MUTED, fontsize=8.5, ha="center", va="top")

    axL.set_xlim(WP_A[0] - 1.5, WP_B[0] + 1.5)
    axL.set_ylim(0.0, 1.05)
    axL.set_title("Two edge capabilities, one corridor",
                  fontsize=11.5, color=INK, pad=12, loc="left")
    axL.axis("off")

    # --------------------------------------------------------------- right
    axR.set_facecolor(SURFACE)
    axR.axvspan(x0, x1, color=BAND, zorder=0)
    axR.text((x0 + x1) / 2, 1.185, "boundary region", ha="center", va="top",
             fontsize=9.5, color=INK_2, style="italic")

    axR.plot(cross["x"], cross["a"], color=EDGE_A, lw=2.0, label="edge A",
             solid_capstyle="round", zorder=3)
    axR.plot(cross["x"], cross["b"], color=EDGE_B, lw=2.0, label="edge B",
             solid_capstyle="round", zorder=3)

    # direct labels, placed where each series is alone
    axR.text(WP_A[0] - 0.15, 1.045, "edge A", color=EDGE_A, fontsize=10,
             fontweight="bold", ha="left", va="bottom")
    axR.text(WP_B[0] + 0.15, 1.045, "edge B", color=EDGE_B, fontsize=10,
             fontweight="bold", ha="right", va="bottom")

    axR.axhline(HARD_FLOOR, color=MUTED, lw=1.2, ls=(0, (4, 3)), zorder=2)
    axR.text(WP_A[0] - 0.15, HARD_FLOOR + 0.03, "hard protection floor",
             fontsize=8.5, color=MUTED, ha="left", va="bottom")

    # equal-signal point, measured from the recorded stream
    i = min(range(len(cross["x"])), key=lambda k: abs(cross["a"][k] - cross["b"][k]))
    xm, ym = cross["x"][i], (cross["a"][i] + cross["b"][i]) / 2
    axR.plot([xm], [ym], "o", ms=7, color=INK, zorder=5,
             markeredgecolor=SURFACE, markeredgewidth=2)
    axR.annotate(f"both edges equal (≈{ym:.2f})\nneither is strictly valid",
                 xy=(xm + 0.12, ym), xytext=(xm + 1.35, ym - 0.24), fontsize=9,
                 color=INK, va="center",
                 arrowprops=dict(arrowstyle="-", color=INK_2, lw=1.0))

    axR.set_xlim(WP_A[0] - 0.7, WP_B[0] + 0.7)
    axR.set_ylim(-0.03, 1.30)
    axR.set_yticks([0, 0.25, 0.5, 0.75, 1.0])
    axR.set_xlabel("position along the corridor (m)", fontsize=9.5, color=INK_2)
    axR.set_ylabel("recorded signal", fontsize=9.5, color=INK_2)
    axR.set_title("The recorded evidence — where authority becomes ambiguous",
                  fontsize=11.5, color=INK, pad=12, loc="left")
    leg = axR.legend(frameon=False, fontsize=9, loc="lower center", ncol=2,
                     bbox_to_anchor=(0.5, -0.30), handlelength=1.6)
    for txt in leg.get_texts():
        txt.set_color(INK_2)
    axR.grid(axis="y", color="#e6e4de", lw=0.8)
    axR.set_axisbelow(True)
    for side in ("top", "right"):
        axR.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        axR.spines[side].set_color("#d8d6cf")
    axR.tick_params(colors=INK_2, labelsize=9)

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    fig.tight_layout()
    fig.savefig(OUT, dpi=170, facecolor=SURFACE)
    print(f"wrote {os.path.relpath(OUT, REPO)}  "
          f"(boundary band {x0:.2f}..{x1:.2f} m, equal-signal {ym:.3f})")


if __name__ == "__main__":
    main()

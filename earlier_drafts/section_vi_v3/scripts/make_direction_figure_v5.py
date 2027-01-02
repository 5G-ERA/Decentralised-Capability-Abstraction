#!/usr/bin/env python3
"""Direction visual for Renxi, V13 / Protocol-v5 Regret-Risk engine.

Average delivered QoE and ordinary switches per episode, baselines vs proposed,
across the three qualification scenarios, on the held-out evaluation bank.
Reads results/eval_v5.json (produced by run_v5.py --bank eval).
"""
import json, os
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
d = json.load(open(os.path.join(HERE, "results", "eval_v5.json")))

SCEN = ["crossing", "hover", "hover_depart"]
SCEN_LABEL = {"crossing": "Crossing\n(clean handover)",
              "hover": "Hover\n(oscillation-prone)",
              "hover_depart": "Hover + depart\n(persistent acquisition)"}

METHODS = ["Utility", "QoE-Hyst", "RTA", "SU-A", "DCA-S", "DCA-C"]
LABEL = {"Utility": "Global Utility", "QoE-Hyst": "QoE Hysteresis",
         "RTA": "RTA (safety-only)", "SU-A": "SU-A (abstention)",
         "DCA-S": "DCA-S (proposed)", "DCA-C": "DCA-C (proposed)"}
COLOR = {"Utility": "#56B4E9", "QoE-Hyst": "#0072B2", "RTA": "#C7C7C7",
         "SU-A": "#8C8C8C", "DCA-S": "#E69F00", "DCA-C": "#009E73"}
PROPOSED = {"DCA-S", "DCA-C"}

def val(scen, m, key):
    return d["scenarios"][scen]["table"][m][key]

plt.rcParams.update({
    "font.size": 10, "axes.edgecolor": "#B0B0B0", "axes.linewidth": 0.8,
    "axes.grid": True, "grid.color": "#E6E6E6", "grid.linewidth": 0.8,
    "axes.axisbelow": True, "figure.dpi": 130,
})

fig, axes = plt.subplots(1, 2, figsize=(12.6, 5.3))
n = len(METHODS)
x = np.arange(len(SCEN))
w = 0.8 / n

panels = [("mean_qoe", "Average delivered QoE  (higher is better)", axes[0], "%.3f"),
          ("ordinary_switches", "Ordinary switches per episode  (fewer = more stable)", axes[1], "%.2f")]

for key, title, ax, fmt in panels:
    for mi, m in enumerate(METHODS):
        vals = [val(s, m, key) for s in SCEN]
        xs = x + (mi - (n - 1) / 2) * w
        edge = "#333333" if m in PROPOSED else "none"
        lw = 1.1 if m in PROPOSED else 0.0
        ax.bar(xs, vals, w * 0.92, color=COLOR[m], edgecolor=edge, linewidth=lw, zorder=3)
        for xb, v in zip(xs, vals):
            ax.text(xb, v + (0.012 if key == "mean_qoe" else 0.09), fmt % v,
                    ha="center", va="bottom", fontsize=6.6, rotation=90, color="#333333")
    ax.set_title(title, fontsize=11, pad=10)
    ax.set_xticks(x)
    ax.set_xticklabels([SCEN_LABEL[s] for s in SCEN], fontsize=9)
    ax.margins(x=0.02)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)

axes[0].set_ylim(0, 1.02); axes[0].set_ylabel("QoE  (0–1)")
axes[1].set_ylabel("switches / episode")
axes[1].set_ylim(0, max(val(s, m, "ordinary_switches") for s in SCEN for m in METHODS) * 1.22)

handles = [Patch(facecolor=COLOR[m], edgecolor=("#333333" if m in PROPOSED else "none"),
                 linewidth=(1.1 if m in PROPOSED else 0), label=LABEL[m]) for m in METHODS]
fig.legend(handles=handles, loc="upper center", ncol=6, frameon=False, fontsize=8.4,
           bbox_to_anchor=(0.5, 1.005), columnspacing=1.1, handlelength=1.3)
fig.suptitle("DCA V13 Regret–Risk substrate — QoE vs switching, baselines vs proposed",
             fontsize=13, y=1.075, x=0.5)
fig.text(0.5, -0.02,
         "Source: V13 / Protocol-v5 Regret–Risk engine, held-out evaluation bank "
         "(crossing n=60, hover n=60, hover+depart n=80). Multiplicative M^S = R^Q − r^H·C^eff; "
         "development params (Annex A TBD) frozen on the disjoint dev bank, pending independent review.",
         ha="center", fontsize=7.2, color="#666666", wrap=True)
fig.tight_layout(rect=[0, 0.02, 1, 0.94])
for out in [os.path.join(HERE, "figures", "direction_qoe_switch_v5.png"),
            os.path.expanduser("~/Desktop/renxiv4/direction_qoe_switch_v5.png")]:
    fig.savefig(out, bbox_inches="tight", dpi=150)
    print("wrote", out)

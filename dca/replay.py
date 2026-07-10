"""Replayable records (paper Sec. IV-F / V-F) and the stream schema.

The stream file is the contract between the DATA SOURCE (Gazebo Summit XL
switchover simulation, or the physical Valencia setup) and the OFFLINE
governance benchmark.  All compared mechanisms are applied to the same
recorded streams (paper Sec. VI-E), which isolates governance logic from
perception/navigation/communication implementation.

Stream schema (CSV, one row per governance tick, 5 Hz recommended):

    t          float   seconds since run start
    x, y       float   robot pose in the map frame (for zone prior lookup)
    scenario   str     "crossing" | "hovering"
    hover_t0   float   hover-window start (hovering runs; else -1)
    hover_t1   float   hover-window end   (hovering runs; else -1)
    <cap>_signal      float [0,1]  per capability: signal quality (1 = perfect)
    <cap>_latency     float [0,1]  latency pressure
    <cap>_loss        float [0,1]  packet-loss pressure
    <cap>_freshness   float [0,1]  perception-freshness degradation
    <cap>_activation  float [0,1]  activation / handover pressure
    <cap>_available   int {0,1}
    zone_prior float [0,1]  semantic-map problematic-zone prior at (x, y)

Capabilities are discovered from the header (prefix before '_signal').
"""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterator, List, Optional

VIEW_FIELDS = ("signal", "latency", "loss", "freshness", "activation", "available")


@dataclass
class StreamTick:
    t: float
    x: float
    y: float
    scenario: str
    hover_t0: float
    hover_t1: float
    views: Dict[str, Dict[str, float]]
    zone_prior: float

    @property
    def in_hover_window(self) -> bool:
        return self.scenario == "hovering" and self.hover_t0 <= self.t <= self.hover_t1


@dataclass
class Stream:
    name: str
    ticks: List[StreamTick]

    @property
    def scenario(self) -> str:
        return self.ticks[0].scenario if self.ticks else "unknown"

    @property
    def capabilities(self) -> List[str]:
        return sorted(self.ticks[0].views.keys()) if self.ticks else []

    @property
    def dt(self) -> float:
        if len(self.ticks) < 2:
            return 0.2
        return self.ticks[1].t - self.ticks[0].t


def read_stream(path: Path) -> Stream:
    with open(path, newline="") as f:
        reader = csv.DictReader(f)
        caps = sorted(
            {c[: -len("_signal")] for c in (reader.fieldnames or []) if c.endswith("_signal")}
        )
        ticks: List[StreamTick] = []
        for row in reader:
            views = {}
            for cap in caps:
                views[cap] = {
                    fld: float(row.get(f"{cap}_{fld}", 0.0)) for fld in VIEW_FIELDS
                }
            ticks.append(
                StreamTick(
                    t=float(row["t"]),
                    x=float(row.get("x", 0.0)),
                    y=float(row.get("y", 0.0)),
                    scenario=row.get("scenario", "crossing"),
                    hover_t0=float(row.get("hover_t0", -1.0)),
                    hover_t1=float(row.get("hover_t1", -1.0)),
                    views=views,
                    zone_prior=float(row.get("zone_prior", 0.0)),
                )
            )
    return Stream(name=path.stem, ticks=ticks)


def write_stream(path: Path, stream: Stream) -> None:
    caps = stream.capabilities
    fields = ["t", "x", "y", "scenario", "hover_t0", "hover_t1", "zone_prior"] + [
        f"{c}_{f}" for c in caps for f in VIEW_FIELDS
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for tk in stream.ticks:
            row = {
                "t": f"{tk.t:.3f}",
                "x": f"{tk.x:.3f}",
                "y": f"{tk.y:.3f}",
                "scenario": tk.scenario,
                "hover_t0": f"{tk.hover_t0:.3f}",
                "hover_t1": f"{tk.hover_t1:.3f}",
                "zone_prior": f"{tk.zone_prior:.4f}",
            }
            for c in caps:
                for fld in VIEW_FIELDS:
                    row[f"{c}_{fld}"] = f"{tk.views[c].get(fld, 0.0):.4f}"
            w.writerow(row)


class LogWriter:
    """JSONL writer for replayable governance records Log_t."""

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._f = open(path, "w")

    def write(self, record) -> None:
        self._f.write(json.dumps(record.to_dict()) + "\n")

    def close(self) -> None:
        self._f.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

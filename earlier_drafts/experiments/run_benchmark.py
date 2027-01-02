"""Boundary-region governance benchmark (paper Sec. VI-E/VI-F, Table III).

Applies ALL compared mechanisms to the SAME recorded observation streams and
computes PHR / MOS / FCR exactly as defined in the paper.  Works identically
on synthetic streams (experiments/synthetic_streams.py) and on streams
recorded from the Gazebo Summit XL switchover setup
(ros2_bridge/dca_stream_recorder.py) — the stream schema is the contract.

Usage:
    python3 experiments/run_benchmark.py                       # synthetic
    python3 experiments/run_benchmark.py --streams DIR --tag real
Outputs (in --out):
    table_iii.tex        LaTeX table body for the paper
    results.csv          per-mechanism aggregate metrics
    trials.csv           per-trial raw metrics (for statistics/figures)
    logs/<mech>/<stream>.jsonl   replayable DCA governance records
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dca.baselines import GlobalUtility, HardEnvelope, QoSHysteresis, RuntimeAssurance  # noqa: E402
from dca.evaluator import CapabilityConfig  # noqa: E402
from dca.governor import DcaGovernor, GovernorConfig  # noqa: E402
from dca.metrics import (  # noqa: E402
    BenchmarkResult,
    CrossingTrialResult,
    HoverTrialResult,
    to_latex_table,
)
from dca.replay import LogWriter, Stream, read_stream  # noqa: E402
from dca.types import ReasonCode  # noqa: E402

EDGES = ("C_edge_A", "C_edge_B")
FALLBACK = "C_local"
HARD = HardEnvelope()          # ground-truth hard protection envelope
HARD_PERSIST_S = 0.6           # debounce: violation must persist to count


# --------------------------------------------------------------------------- #
# mechanism factories: fresh state per trial (paper: trials are independent)   #
# --------------------------------------------------------------------------- #
def make_dca(variant: str, params: dict) -> DcaGovernor:
    """Build a DCA governor from the frozen calibration file.  The optional
    'arbitrator' section (l_g, theta_s, rs_hysteresis, ...) makes the
    arbitration calibration freezable WITHOUT code edits — the house rule
    forbids touching code once the campaign has started."""
    from dca.arbitrator import ArbitratorConfig
    caps = [CapabilityConfig(name=e, **params.get(e, {})) for e in EDGES]
    arb = ArbitratorConfig(**params.get("arbitrator", {}))
    return DcaGovernor(GovernorConfig(capabilities=caps, variant=variant,
                                      arbitrator=arb, fallback_capability=FALLBACK))


def mechanisms(params: dict):
    return {
        "Global utility": lambda: GlobalUtility(EDGES, FALLBACK),
        "QoS hysteresis": lambda: QoSHysteresis(EDGES, FALLBACK, hysteresis=params.get("hysteresis", 0.15)),
        "DCA-NS": lambda: make_dca("NS", params.get("dca", {})),
        "DCA-RR": lambda: make_dca("RR", params.get("dca", {})),
        "Runtime assurance": lambda: RuntimeAssurance(EDGES, FALLBACK, envelope=HARD),
    }


# --------------------------------------------------------------------------- #
# per-stream helpers                                                            #
# --------------------------------------------------------------------------- #
def initial_edge(stream: Stream) -> str:
    """Noise-robust initial edge: argmax of the MEAN signal over the first
    2 s of the stream (a single noisy first tick must not flip which edge
    counts as 'initially deployed' for the PHR ground truth)."""
    horizon = stream.ticks[0].t + 2.0
    acc = {e: [] for e in EDGES}
    for tk in stream.ticks:
        if tk.t > horizon:
            break
        for e in EDGES:
            acc[e].append(tk.views.get(e, {}).get("signal", 0.0))
    return max(EDGES, key=lambda e: sum(acc[e]) / max(1, len(acc[e])))


def hard_violation_time(stream: Stream, edge: str) -> Optional[float]:
    """t_hard: first PERSISTENT hard-envelope violation of the initially
    deployed edge (debounced over HARD_PERSIST_S)."""
    run = 0.0
    start = None
    for tk in stream.ticks:
        if HARD.violated(tk.views.get(edge, {})):
            if start is None:
                start = tk.t
            run = tk.t - start
            if run >= HARD_PERSIST_S:
                return start
        else:
            start = None
    return None


def task_uncertainty(view: Dict[str, float]) -> float:
    """u_{i,t}: task-level uncertainty grounded in freshness/loss pressure."""
    return min(1.0, 0.15 + 0.5 * view.get("freshness", 0.0) + 0.3 * view.get("loss", 0.0))


def strict_ok_reference(stream: Stream, params: dict) -> List[bool]:
    """Ground-truth strict-certification status per tick, from a reference
    DCA checker on the same stream (used by FCR for ALL mechanisms)."""
    gov = make_dca("RR", params.get("dca", {}))
    ok = []
    for tk in stream.ticks:
        u = {e: task_uncertainty(tk.views[e]) for e in tk.views}
        rec = gov.tick(tk.t, tk.views, u, tk.zone_prior)
        ok.append(rec.kappa["eta"] in (ReasonCode.CM.value, ReasonCode.CS.value))
    return ok


# --------------------------------------------------------------------------- #
# benchmark loop                                                                #
# --------------------------------------------------------------------------- #
def run_stream(mech, stream: Stream, log_path: Optional[Path] = None):
    """Run one mechanism over one stream; returns per-tick trace:
    (t, active, switched, asserts_certified)."""
    trace = []
    prev_active = None
    writer = LogWriter(log_path) if log_path is not None else None
    for tk in stream.ticks:
        u = {e: task_uncertainty(tk.views[e]) for e in tk.views}
        if isinstance(mech, DcaGovernor):
            rec = mech.tick(tk.t, tk.views, u, tk.zone_prior)
            if writer is not None:
                writer.write(rec)
        else:
            mech.tick(tk.t, tk.views, u, tk.zone_prior)
        active = mech.active
        switched = prev_active is not None and active != prev_active
        trace.append((tk.t, active, switched, mech.asserts_certified()))
        prev_active = active
    if writer is not None:
        writer.close()
    return trace


def evaluate(streams_dir: Path, out_dir: Path, params: dict, tag: str) -> List[BenchmarkResult]:
    streams = sorted(streams_dir.glob("*.csv"))
    if not streams:
        raise SystemExit(f"no stream files in {streams_dir}")
    out_dir.mkdir(parents=True, exist_ok=True)
    results = {name: BenchmarkResult(mechanism=name) for name in mechanisms(params)}
    trial_rows = []

    for spath in streams:
        stream = read_stream(spath)
        scenario = stream.scenario
        init = initial_edge(stream)
        t_hard = hard_violation_time(stream, init) if scenario == "crossing" else None
        strict_ok = strict_ok_reference(stream, params) if scenario == "hovering" else None
        # note: the reference checker is a fresh DCA-RR instance; the DCA-RR
        # mechanism follows the identical deterministic trajectory, so its
        # measured FCR is structurally 0, while DCA-NS (whose regret history
        # can diverge after the variants split) is MEASURED like everyone.
        dt = stream.dt

        for name, factory in mechanisms(params).items():
            mech = factory()
            log_path = None
            if name.startswith("DCA"):
                log_path = out_dir / "logs" / name.replace(" ", "_") / f"{stream.name}.jsonl"
            trace = run_stream(mech, stream, log_path)

            if scenario == "crossing":
                # t_handoff: first departure from the initially deployed
                # edge, counted only once the mechanism has actually
                # deployed it.  A mechanism that never deploys the degrading
                # edge at all avoided the hazard pre-emptively: proactive.
                t_handoff = None
                deployed_init = False
                for t, active, _, _ in trace:
                    if active == init:
                        deployed_init = True
                    elif deployed_init and active is not None:
                        t_handoff = t
                        break
                if not deployed_init:
                    t_handoff = trace[0][0] if trace else None
                res = CrossingTrialResult(t_handoff=t_handoff, t_hard=t_hard)
                results[name].crossing.append(res)
                trial_rows.append({
                    "stream": stream.name, "scenario": scenario, "mechanism": name,
                    "t_handoff": t_handoff, "t_hard": t_hard,
                    "proactive": int(res.proactive), "n_switch": "", "t_false_cert": "",
                })
            else:
                n_switch = 0
                t_false = 0.0
                t_hover = 0.0
                t_edge = 0.0
                for k, (t, active, switched, certif) in enumerate(trace):
                    tk = stream.ticks[k]
                    if not tk.in_hover_window:
                        continue
                    t_hover += dt
                    if active in EDGES:
                        t_edge += dt
                    if switched:
                        n_switch += 1
                    # False certification (paper Sec. VI-F): asserting
                    # certified deployability while the reference DCA
                    # strict-certification conditions (ONE shared ground
                    # truth per stream) are unsatisfied.  Measured for ALL
                    # certifying mechanisms, DCA variants included.
                    if certif and strict_ok is not None and not strict_ok[k]:
                        t_false += dt
                certifies = not isinstance(mech, RuntimeAssurance)
                results[name].hovering.append(
                    HoverTrialResult(n_switch=n_switch, t_false_cert=t_false,
                                     t_hover=t_hover, certifies=certifies,
                                     t_edge=t_edge)
                )
                trial_rows.append({
                    "stream": stream.name, "scenario": scenario, "mechanism": name,
                    "t_handoff": "", "t_hard": "", "proactive": "",
                    "n_switch": n_switch, "t_false_cert": round(t_false, 2),
                })

    # ---- data-quality warnings (lab smoothness: catch bad runs EARLY) ----
    no_hard = sorted({r["stream"] for r in trial_rows
                      if r["scenario"] == "crossing" and r["t_hard"] in (None, "")})
    if no_hard:
        print(f"\n[WARN] {len(no_hard)} crossing stream(s) never reached a hard "
              f"violation (t_hard=None) — recording too short (Gazebo RTF?) or "
              f"degradation incomplete; PHR is trivialised for them:")
        for s in no_hard:
            print(f"       - {s}")
    mode_counts = {}
    for spath2 in streams:
        parts = spath2.stem.split("_")
        scen = "crossing" if spath2.stem.startswith("crossing") else "hovering"
        # mode = everything after the numeric run index (handles no_alt etc.)
        mode = "clean"
        for j, p in enumerate(parts):
            if p.isdigit():
                mode = "_".join(parts[j + 1:]) or "clean"
                break
        mode_counts[(scen, mode)] = mode_counts.get((scen, mode), 0) + 1
    print("\nper-mode stream counts (check against the campaign plan):")
    for (scen, mode), n in sorted(mode_counts.items()):
        print(f"   {scen:<9} {mode:<10} {n}")

    # ---- outputs ---------------------------------------------------------
    ordered = [results[n] for n in
               ("Global utility", "QoS hysteresis", "DCA-NS", "DCA-RR", "Runtime assurance")]
    n_trials = len(streams)
    suffix = " (SYNTHETIC pipeline validation)" if tag == "synthetic" else ""
    (out_dir / "table_iii.tex").write_text(to_latex_table(ordered, n_trials, suffix) + "\n")
    # proposed 4-metric variant: adds the Service Continuity Ratio column
    (out_dir / "table_iii_scr.tex").write_text(
        to_latex_table(ordered, n_trials, suffix, with_scr=True) + "\n")

    with open(out_dir / "results.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["mechanism", "PHR", "MOS", "FCR", "SCR", "n_crossing", "n_hovering", "tag"])
        for r in ordered:
            fcr = r.fcr
            w.writerow([r.mechanism, f"{r.phr:.3f}", f"{r.mos:.2f}",
                        "NA" if fcr is None else f"{fcr:.3f}", f"{r.scr:.3f}",
                        len(r.crossing), len(r.hovering), tag])

    with open(out_dir / "trials.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(trial_rows[0].keys()))
        w.writeheader()
        w.writerows(trial_rows)

    print(f"\n=== Table III ({tag}, {n_trials} trials) ===")
    print(f"{'Mechanism':<20} {'PHR':>6} {'MOS':>6} {'FCR':>6} {'SCR':>6}")
    for r in ordered:
        fcr = r.fcr
        fcr_s = "   N/A" if fcr is None else f"{100*fcr:>5.0f}%"
        print(f"{r.mechanism:<20} {100*r.phr:>5.0f}% {r.mos:>6.1f} {fcr_s} {100*r.scr:>5.0f}%")
    print(f"\noutputs -> {out_dir}")
    return ordered


def main() -> None:
    here = Path(__file__).parent
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--streams", type=Path, default=here / "streams_synthetic")
    ap.add_argument("--out", type=Path, default=here / "results")
    ap.add_argument("--config", type=Path, default=here / "config" / "dca_params.json")
    ap.add_argument("--tag", default="synthetic")
    a = ap.parse_args()

    params = {}
    if a.config.exists():
        params = json.loads(a.config.read_text())

    if not a.streams.exists() and a.tag == "synthetic":
        from synthetic_streams import generate
        generate(a.streams)

    evaluate(a.streams, a.out / a.tag, params, a.tag)


if __name__ == "__main__":
    main()

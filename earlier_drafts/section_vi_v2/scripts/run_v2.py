"""Driver: replay all 9 comparators + the retrospective strict reference over the
archived 100 streams, compute every Section VI / protocol metric, emit tables.

    python3 scripts/run_v2.py --rate 5 --overlap proposed --calib C2
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Dict, List

from sec6v2 import (ALL_CANDS, CFG, LOCAL, METHODS, REMOTES, DCAC, DCAS, Engine,
                    SignalMap, StrictReference, Tick, build_evidence, qoe_of,
                    set_contract)

ROOT = Path(__file__).resolve().parents[1]
STREAMS = Path("/home/ros/dca/experiments/streams_real")   # ARCHIVED, read-only


# ------------------------------------------------------------------ helpers --
def load_stream(p: Path, rate: int) -> List[dict]:
    rows = list(csv.DictReader(p.open()))
    if rate == 5:
        return rows
    step = int(round(5.0 / rate))                 # 5 Hz -> 2 Hz uses nearest-sample
    keep, want, i = [], 0.0, 0
    dt = 1.0 / rate
    for r in rows:
        if float(r["t"]) + 1e-9 >= want:
            keep.append(r)
            want += dt
    return keep


def episode_meta(p: Path) -> dict:
    stem = p.stem                                  # crossing_030_no_alt
    kind, idx, mode = stem.split("_", 2)           # maxsplit: 'no_alt' keeps its underscore
    return {"episode_id": stem, "scenario": kind, "index": int(idx), "mode": mode}


def uncertainty(mode: str) -> float:
    return CFG["noise"]["stream_condition_to_u"][mode]


def hard_protection_time(ev: List[Tick], initial: str, persist_s: float,
                         dt: float) -> float:
    """Ground truth (noise-free map): first sustained instant at which the INITIAL
    candidate falls below the 2 MB/s protection threshold."""
    need = max(1, int(round(persist_s / dt)))
    run = 0
    for k in ev:
        if k.map_qos[initial] < 2.0 or not k.selectable(initial):
            run += 1
            if run >= need:
                return k.t
        else:
            run = 0
    return float("inf")


# ------------------------------------------------------------------- replay --
def replay_episode(rows: List[dict], meta: dict, rate: int, smap: SignalMap,
                   overlap_mode: str, seed: int):
    u = uncertainty(meta["mode"])
    ev = build_evidence(rows, u, smap, seed, overlap_mode)
    dt = 1.0 / rate
    L = int(round(CFG["timing"]["switch_penalty_seconds"] * rate))
    H = int(round(CFG["timing"]["expected_qoe_horizon_seconds"] * rate))
    W = int(round(CFG["timing"]["stability_window_seconds"] * rate))

    ref = StrictReference(L, H, W)
    ref_dec = [ref.decide(k) for k in ev]
    v_strict_ref = [d.regime == "strict" for d in ref_dec]      # V_t^{S,ref}

    out = {}
    for cls in METHODS:
        m = cls(L, H, W)
        out[cls.name] = [m.decide(k) for k in ev]
    return ev, out, ref_dec, v_strict_ref, u


def scored_slice(ev: List[Tick], meta: dict, rate: int):
    """Paper Sec. VI-A: each hover episode has a 10 s scored interval (we take the
    final 10 s, after the 5 s stability window has filled)."""
    if meta["scenario"] != "hovering":
        return slice(0, 0)
    n = len(ev)
    k = int(round(CFG["populations"]["hover_scored_interval_s"] * rate))
    return slice(max(0, n - k), n)


# ------------------------------------------------------------------ metrics --
def conditional_valid(ev, decs, i0, i1) -> bool:
    """Independently frozen retrospective conditional contract (paper Sec. VI-B):
    over the contiguous conditional interval, the retained candidate stayed
    available, never breached the hard boundary, and its REALISED (map) QoE was
    blocked at most 20% of the time."""
    c = decs[i0].selected
    blocked = 0
    for i in range(i0, i1):
        k = ev[i]
        if not k.selectable(c):
            return False
        if k.map_qoe[c] < 0.5:
            blocked += 1
    return blocked / max(1, i1 - i0) <= CFG["stability"]["max_blocked_fraction_for_strict"]


def uc_pairs(ev, L, H, W, u, smap) -> (int, int):
    """Empirical uncertainty coverage (paper eq. 82): does the uncertainty the
    substrate EXPOSES actually cover the true perceived-vs-map score error?
    Exposed bound: the swing in expected experienced QoE consistent with the
    perceived QoS being off by +/- u.  L_G = 1 (frozen arbitrator Lipschitz)."""
    lg = 1.0
    ok = tot = 0
    for k in ev:
        for c in REMOTES:
            q_p, q_m = k.perc_qos[c], k.map_qos[c]
            lo, hi = q_p / (1.0 + u), q_p / max(1e-9, 1.0 - u)
            eps = max(abs(qoe_of(hi) - qoe_of(q_p)), abs(qoe_of(lo) - qoe_of(q_p)))
            err = abs(qoe_of(q_p) - qoe_of(q_m))
            tot += 1
            ok += int(err <= lg * eps + 1e-12)
    return ok, tot


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rate", type=int, default=5)
    ap.add_argument("--overlap", default="proposed", choices=["proposed", "protocol"])
    ap.add_argument("--calib", default="C3", choices=["C2", "C3", "C5"])
    ap.add_argument("--contract", default="proposed", choices=["proposed", "protocol"])
    ap.add_argument("--cond", default="retain_only",
                    choices=["retain_only", "defensive", "relaxed", "acquire_or_retain"])
    ap.add_argument("--qoe", default="step", choices=["step", "linear"])
    ap.add_argument("--tag", default=None)
    a = ap.parse_args()
    tag = a.tag or f"{a.calib}_{a.contract}_{a.cond}_{a.overlap}_qoe{a.qoe}_{a.rate}hz"
    set_contract(a.contract, a.cond, a.qoe)

    smap = SignalMap(a.calib)
    files = sorted(STREAMS.glob("*.csv"))
    assert len(files) == 100, f"expected 100 archived streams, found {len(files)}"

    names = [c.name for c in METHODS]
    acc = {n: defaultdict(float) for n in names}
    phr_hit = defaultdict(int)
    mos_tot = defaultdict(int)
    n_cross = n_hover = 0
    uc_ok = uc_tot = 0
    ov_ticks = tot_ticks = 0
    per_ep = []

    for p in files:
        meta = episode_meta(p)
        rows = load_stream(p, a.rate)
        ev, decs, ref_dec, vref, u = replay_episode(
            rows, meta, a.rate, smap, a.overlap, seed=1000 + meta["index"] +
            (500 if meta["scenario"] == "hovering" else 0))
        dt = 1.0 / a.rate
        L = int(round(CFG["timing"]["switch_penalty_seconds"] * a.rate))
        H = int(round(CFG["timing"]["expected_qoe_horizon_seconds"] * a.rate))
        W = int(round(CFG["timing"]["stability_window_seconds"] * a.rate))

        ov_ticks += sum(1 for k in ev if k.overlap)
        tot_ticks += len(ev)
        o, t_ = uc_pairs(ev, L, H, W, u, smap)
        uc_ok += o; uc_tot += t_

        if meta["scenario"] == "crossing":
            n_cross += 1
            init = decs["Global Utility"][0].selected
            t_hard = hard_protection_time(ev, init if init in REMOTES else "C_edge_A",
                                          0.6, dt)
            for n in names:
                alt = [c for c in REMOTES if c != init]
                alt = alt[0] if alt else None
                proactive = any(d.selected == alt and k.t < t_hard
                                for d, k in zip(decs[n], ev))
                phr_hit[n] += int(proactive)
        else:
            n_hover += 1
            sl = scored_slice(ev, meta, a.rate)
            for n in names:
                d = decs[n][sl]
                sw = sum(1 for i in range(1, len(d))
                         if d[i].selected != d[i - 1].selected
                         and d[i].selected in REMOTES and d[i - 1].selected in REMOTES)
                mos_tot[n] += sw

        # tick-level accumulators over the scored population of each scenario
        sl = scored_slice(ev, meta, a.rate) if meta["scenario"] == "hovering" \
            else slice(0, len(ev))
        for n in names:
            D, E, V = decs[n][sl], ev[sl], vref[sl]
            A = acc[n]
            if meta["scenario"] == "hovering":
                A["n_scored"] += len(D)
                A["scr"] += sum(1 for d in D if d.selected in REMOTES)
                A["local"] += sum(1 for d in D if d.selected == LOCAL)
                A["lock"] += sum(1 for d in D if d.lock_active)
                A["qoe"] += sum(d.experienced_qoe for d in D)
                A["resp"] += sum(1 for d in D if d.regime == "response")
                A["strict_claims"] += sum(1 for d in D if d.asserts_strict)
                A["ref_invalid"] += sum(1 for v in V if not v)
                A["far_num"] += sum(1 for d, v in zip(D, V) if d.asserts_strict and not v)
                # conditional intervals -> CVR
                i = 0
                while i < len(D):
                    if D[i].asserts_conditional:
                        j = i
                        while j < len(D) and D[j].asserts_conditional \
                                and D[j].selected == D[i].selected:
                            j += 1
                        A["cond_claims"] += (j - i)
                        if conditional_valid(E, D, i, j):
                            A["cvr_num"] += (j - i)
                        i = j
                    else:
                        i += 1
            # WRR over clear-preference ticks (both scenarios)
            for d, k in zip(D, E):
                if k.clear and k.stronger_map is not None:
                    A["clear_ticks"] += 1
                    if d.selected in REMOTES and d.selected != k.stronger_map:
                        A["wrr_num"] += 1

    rows_out = []
    for n in names:
        A = acc[n]
        f = lambda k, d: (A[k] / d) if d else None
        rows_out.append({
            "method": n,
            "PHR": phr_hit[n] / n_cross,
            "MOS": mos_tot[n] / n_hover,
            "SCR": f("scr", A["n_scored"]),
            "RR": f("resp", A["n_scored"]) if n in ("SU-A", "SU-A+Risk", "DCA-S", "DCA-C") else None,
            "LocalRate": f("local", A["n_scored"]),
            "MeanQoE_exp": f("qoe", A["n_scored"]),
            "LockRate": f("lock", A["n_scored"]),
            "FAR": f("far_num", A["ref_invalid"]) if n != "RTA" else None,
            "CER": f("far_num", A["strict_claims"]) if n != "RTA" else None,
            "CVR": f("cvr_num", A["cond_claims"]) if A["cond_claims"] else None,
            "WRR": f("wrr_num", A["clear_ticks"]),
            "n_scored": int(A["n_scored"]),
            "ref_invalid": int(A["ref_invalid"]),
            "strict_claims": int(A["strict_claims"]),
            "cond_claims": int(A["cond_claims"]),
            "clear_ticks": int(A["clear_ticks"]),
        })

    outd = ROOT / "results" / tag
    outd.mkdir(parents=True, exist_ok=True)
    with (outd / "tables.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows_out[0].keys()))
        w.writeheader(); w.writerows(rows_out)

    summary = {
        "tag": tag, "calibration": a.calib, "contract": a.contract, "overlap_rule": a.overlap,
        "rate_hz": a.rate, "n_crossing": n_cross, "n_hover": n_hover,
        "overlap_tick_fraction": ov_ticks / tot_ticks,
        "UC": uc_ok / uc_tot, "UC_pairs": uc_tot,
    }
    (outd / "summary.json").write_text(json.dumps(summary, indent=2))

    fmt = lambda v: "  N/A" if v is None else f"{v:5.3f}"
    print(f"\n=== {tag} | overlap ticks {100*ov_ticks/tot_ticks:.1f}% | UC {uc_ok/uc_tot:.3f} ===")
    print(f"{'Method':22} {'PHR':>6} {'MOS':>6} {'SCR':>6} {'RR':>6} {'Local':>6} "
          f"{'QoEexp':>7} {'Lock':>6} {'FAR':>6} {'CER':>6} {'CVR':>6} {'WRR':>6}")
    for r in rows_out:
        print(f"{r['method']:22} {r['PHR']:6.2f} {r['MOS']:6.2f} {fmt(r['SCR'])} "
              f"{fmt(r['RR'])} {fmt(r['LocalRate'])} {fmt(r['MeanQoE_exp']):>7} "
              f"{fmt(r['LockRate'])} {fmt(r['FAR'])} {fmt(r['CER'])} {fmt(r['CVR'])} "
              f"{fmt(r['WRR'])}")
    print(f"\n-> {outd}")


if __name__ == "__main__":
    main()

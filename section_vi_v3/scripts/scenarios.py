"""Trajectory bank (protocol s14). Seeded and reproducible: every method sees
exactly the same stochastic route and observations (s18)."""
import math
import random

from dca_v3 import Params, coverage, CLOUD, EDGE


def _stream(xs, vs, p: Params, rng, atten=None):
    """Map -> perceived QoS. atten(t, i) -> MB/s subtracted from provider i."""
    t, qC, qE = [], [], []
    dt = 1.0 / p.fs
    for k, (x, v) in enumerate(zip(xs, vs)):
        tt = k * dt
        c, e = coverage(x, p)
        if atten:
            c -= atten(tt, CLOUD)
            e -= atten(tt, EDGE)
        qC.append(max(0.0, c + rng.gauss(0, p.sigma_q)))
        qE.append(max(0.0, e + rng.gauss(0, p.sigma_q)))
        t.append(tt)
    return {"t": t, "x": list(xs), "v": list(vs), "qC": qC, "qE": qE}


def crossing(seed, p: Params, T=40.0, x0=-1.0, x1=1.0):
    """s14.1 expected A-to-B navigation: monotonic, one boundary crossing."""
    rng = random.Random(seed)
    n = int(T * p.fs)
    v = (x1 - x0) / T
    xs = [x0 + v * (k / p.fs) for k in range(n)]
    tr = _stream(xs, [v] * n, p, rng)
    tr["scenario"] = "crossing"
    tr["seed"] = seed
    return tr


def hover(seed, p: Params, T=60.0, d_lo=0.18, d_hi=0.30):
    """s14.2 admissible random broad-boundary hover.

    A random walk concentrates near the midline, where neither provider has a
    meaningful advantage, so it never exercises the ordinary switching layer.
    s14.2 asks for *repeated boundary and preferred-provider reversals*: the
    motion must shuttle across the boundary and dwell far enough on each side
    that one provider is genuinely preferred, at random speeds with dwell and
    stop-start. Depth stays <= 0.30 m so the weak remote holds ~2.3 MB/s and
    both remain ordinarily admissible (safety layer stays out of the hover).
    """
    rng = random.Random(seed)
    n = int(T * p.fs)
    dt = 1.0 / p.fs
    xs, vs = [], []
    x, k = rng.uniform(-0.05, 0.05), 0
    side = rng.choice([-1, 1])

    def hold(dur):
        nonlocal k
        for _ in range(int(dur * p.fs)):
            if k >= n:
                return
            xs.append(x)
            vs.append(0.0)
            k += 1

    while k < n:
        if rng.random() < 0.15:
            hold(rng.uniform(11.0, 16.0))    # long calm dwell -> context exits (s9)
            continue
        side = -side                          # cross the boundary
        target = side * rng.uniform(d_lo, d_hi)
        speed = rng.uniform(0.06, 0.16)
        while k < n and abs(x - target) > 1e-3:
            if rng.random() < 0.02:
                hold(rng.uniform(0.5, 1.5))   # stop-start
                continue
            step = speed * dt
            d = 1.0 if target > x else -1.0
            x = target if abs(target - x) <= step else x + d * step
            xs.append(x)
            vs.append(d * speed)
            k += 1
        hold(rng.uniform(1.5, 5.0))           # dwell on this side
    tr = _stream(xs[:n], vs[:n], p, rng)
    tr["scenario"] = "hover"
    tr["seed"] = seed
    return tr


def hover_depart(seed, p: Params, T_h=45.0, T_d=35.0, depth=0.45):
    """s14.3 random risky hover, then an undisclosed persistent departure.

    The departure must terminate INSIDE the ordinarily-admissible band. If it
    ends outside (the abandoned remote falling under 2.0 MB/s), the safety veto
    performs the handover for free and a never-switch policy acquires the target
    anyway -- which is precisely the failure mode s14.3 exists to prevent. At
    depth 0.45 the abandoned remote settles at ~2.04 MB/s (QoE 0.507), so only
    an ordinary experience-driven switch can acquire the departure.
    """
    rng = random.Random(seed + 100000)
    h = hover(seed, p, T=T_h)
    side = rng.choice([CLOUD, EDGE])                  # hidden from the controller
    target = -depth if side == CLOUD else depth       # Cloud is favoured at x<0
    n = int(T_d * p.fs)
    dt = 1.0 / p.fs
    x = h["x"][-1]
    v = (target - x) / T_d
    xs = [x + v * (k * dt) for k in range(n)]
    d = _stream(xs, [v] * n, p, rng)
    off = h["t"][-1] + dt
    tr = {
        "t": h["t"] + [off + tt for tt in d["t"]],
        "x": h["x"] + d["x"], "v": h["v"] + d["v"],
        "qC": h["qC"] + d["qC"], "qE": h["qE"] + d["qE"],
        "scenario": "hover_depart", "seed": seed,
        "depart_side": side, "depart_t": off,
    }
    return tr


def safety_stress(seed, p: Params, case, T=60.0):
    """s14.4 targeted safety stress. case in {cloud_unsafe, edge_unsafe,
    dual_outage, local_recovery}."""
    rng = random.Random(seed + 200000)
    n = int(T * p.fs)
    dt = 1.0 / p.fs
    xs = [0.05 * math.sin(2 * math.pi * (k * dt) / 30.0) for k in range(n)]
    vs = [0.0] + [(xs[i] - xs[i - 1]) / dt for i in range(1, n)]

    def atten(tt, i):
        if case == "cloud_unsafe":
            return 4.0 if (20.0 <= tt < 40.0 and i == CLOUD) else 0.0
        if case == "edge_unsafe":
            return 4.0 if (20.0 <= tt < 40.0 and i == EDGE) else 0.0
        if case == "dual_outage":
            return 4.0 if 25.0 <= tt < 30.0 else 0.0
        if case == "local_recovery":
            # both down, then Edge comes back well above the 2.4 recovery bar
            if 20.0 <= tt < 32.0:
                return 4.0
            return 0.0
        return 0.0

    tr = _stream(xs, vs, p, rng, atten=atten)
    tr["scenario"] = f"safety_{case}"
    tr["seed"] = seed
    return tr


BANKS = {
    # development bank (calibration) and evaluation bank (frozen) never overlap
    "dev": range(1000, 1400),
    "eval": range(9000, 9400),
}

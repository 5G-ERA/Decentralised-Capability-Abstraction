# Review of the Joint Experiment / Data-Management / Reproducibility Protocol

**To:** Renxi Qiu · **From:** Adrian Lendinez · **Date:** 14 July 2026
**Re:** protocol v13-Jul-2026 + paper V12.2, applied to the archived 100-stream campaign

---

## 1. Your direct question: yes, the signal-quality map is already there

> *"the assumption is that you can set the signal quality map with the range of QoS
> signals specified in the document"*

**Confirmed — and it is stronger than an assumption.** The archived campaign's stream
recorder *already* computes the signal channel as a deterministic, noise-free lookup of a
two-antenna radial model evaluated at the robot's `/odom` pose. That is precisely a
signal-quality map in the sense of your §3. We recovered its parameters exactly from the
data and the source:

| | |
|---|---|
| model | `s_i(p) = clip01(1 − (‖p − ant_i‖ − 3.0) / 6.0)` |
| antennas | `C_edge_A = (−6.75, −4.75)`, `C_edge_B = (4.25, −4.75)` |
| determinism | verified: identical pose → identical value (residual 1.5e-3 = CSV rounding) |

It rasterises to a versioned map with metadata and SHA-256, and `signal → MB/s` is a
frozen affine link budget we can set to whatever range you want. **§3 is satisfiable today.**

## 2. No new experiments are needed

Everything the protocol asks for per tick — map QoS, ε samples, perceived QoS, QoE, region
flags, switch lock, stability window, all nine comparators, the retrospective strict
reference, and all twelve metrics — is a **deterministic function of the recorded pose plus
the frozen map plus archived noise**. The 100 streams carry `(t, x, y)` at 5 Hz. So the
whole protocol re-derives offline.

This is also what the paper already says (Sec. VI-A):

> *"The observation streams are reused from the completed campaign, but all revised
> comparator, DCA, reference, authority-validity, uncertainty, reconstruction, and
> sensitivity results are regenerated."*

The archived episode conditions even map cleanly onto your two noise labels:

| archived condition | n | protocol label |
|---|---|---|
| hover clean | 40 | 10% (u = 0.05) |
| hover **jitter** | 10 | **20% (u = 0.10)** — jitter physically *was* perceived-signal perturbation |
| crossing clean | 30 | 10% |
| crossing unavailable-alternative | 12 | 10%, availability 0 on one remote |
| crossing degraded | 8 | 10%, real measured latency/loss degradation |

The 12 unavailable-alternative and 8 degraded episodes keep their meaning because we retain
the **real measured** availability / latency / freshness from the physical 5G-ERA relay as
the hard-admissibility gates — exactly the `e_t = [m_sig, m_lat, m_loss, m_fresh, m_act]`
of paper Sec. VI-A. The map supplies the signal channel; the physical network still supplies
the rest.

A working replay engine over all 100 archived streams is in `section_vi_v2/`.

---

## 3. The problem: as specified, the protocol cannot produce Table II/III

We implemented your protocol faithfully and ran it. **No configuration produces a coherent
result.** Every one is degenerate, and the degeneracies are algebraic, not accidental.

### Defect 1 — the strict-eligibility threshold is unsatisfiable on a switch

§10.2 puts `expected_experienced_qoe >= 0.5` inside the strict **eligibility** list, and
SU-A's `absolute_acceptance_threshold = 0.5` is applied the same way. But the expected value
of a candidate that *requires a switch* is

```
E_switch(q) = (L·0.25 + (H−L)·q) / H          L = 2 s, H = 5 s
E_switch(0.5) = 0.400
```

and in general `E_switch(0.5) = 0.5 − 0.25·(L/H) < 0.5` **for every finite horizon**.

> A candidate at QoE 0.5 can therefore **never** be certified or accepted unless the method
> is already on it.

In a boundary region where no candidate reaches QoE 1 (i.e. QoS ≥ 5 MB/s), DCA-S, DCA-C and
SU-A abstain **permanently**: SCR = 0, MOS = 0, CVR undefined. We measured exactly this.

§18.2's remedy ("increase the expected-QoE horizon from 5 s to 6 s or 8 s") **cannot** fix
it: E_switch(0.5) → 0.5 from below as H → ∞, and never reaches it.

**Fix.** Admissibility is a property of the *candidate* (raw QoE ≥ 0.5 — equivalently
QoS ≥ 2 MB/s, which is already in the list). The switch penalty is a property of the
*transition* and belongs only in the ranking.

### Defect 2 — DCA-C's conditional branch can never fire

§10.2 allows conditional authority only over the **"current remote"**. §20.1 says strict
authority is not issued during the warm-up window. So DCA opens *every* episode with no
strict authority, falls to the response target (`C_local`), and the precondition
`current in [cloud, edge]` is then false — permanently. Once DCA responds to Local at any
point (e.g. the incumbent dips below 2 MB/s), only the strict branch can ever re-acquire a
remote.

**Measured: DCA-C is bit-for-bit identical to DCA-S in every configuration we ran.**
CVR has a zero denominator in all 100 episodes.

> The strict-vs-contextual ablation — the core of Section VI, and the reason DCA-C exists —
> is **structurally empty**.

This also contradicts the paper's own Sec. V, where the contextual branch is a *defensive
selection* over candidates (argmin τ̃), not a retention of the incumbent.

### Defect 3 — the guard `best − current ≤ 0.25` sits in a dead gap

With the 3-level step QoE and the 2 s / 5 s penalty, the only **attainable** values of
`best − current` are `{0.00, 0.20, 0.40, 0.70}`:

| incumbent QoE | alternative QoE | E_retain | E_switch | best−current | guard ≤ 0.25 |
|---|---|---|---|---|---|
| 0.5 | 0.5 | 0.50 | 0.40 | −0.10 | ✅ holds |
| 0.5 | 1.0 | 0.50 | 0.70 | **0.20** | ✅ holds |
| **0.0** | **0.5** | 0.00 | 0.40 | **0.40** | ❌ **yields** |
| **0.0** | **1.0** | 0.00 | 0.70 | **0.70** | ❌ **yields** |

The threshold 0.25 falls in the dead gap between 0.20 and 0.40.

> Conditional retention can fire **only** when the incumbent is at QoE 0.5 and the
> alternative at QoE 1.0 — and **never when the incumbent is blocked**, which is precisely
> the case it exists to absorb.

### Defect 4 — "conditional" is not a relaxed regime

Paper Sec. V makes the contextual regime an **Observable Relaxed Stability** envelope
(χᴿ ⪯ χ̄ᴿ). Protocol §10.2 instead re-applies the *strict, instantaneous* bar (expected
QoE ≥ 0.5 **and** no RTA trigger) to the incumbent. So the branch cannot hold a candidate
through the transient dips it exists to absorb. When we implement it as written, DCA-C
thrashes remote↔Local: **LockRate 0.98, MeanQoE_exp 0.254** (i.e. it is in switch lock
almost always, and experiences barely more than the Local fallback).

The conditional branch needs its own *windowed*, *looser* bound — which the protocol does
not give it.

### Defect 5 — the step QoE removes the margin structure DCA needs, and Δ_RS is gone

Under the 3-level step, `E_retain(q) = q > E_switch(q) = 0.1 + 0.6q` for every `q > 0.25`.

> **Two candidates in the same QoE class are strictly interchangeable. No method can ever
> discriminate within a class.**

Oscillation is therefore possible *only* when the perceived classes differ, which requires
the operating point to sit within ±u of a class threshold — at which point the class becomes
a coin flip at every tick and every utility-maximising method thrashes. We measure
LockRate 0.65–0.78 for the baselines: this is *noise-driven class flapping*, not the
physical boundary oscillation the paper is about.

Meanwhile the archived v1 substrate **did** produce the paper's result (DCA MOS 0.0 vs
baselines MOS 12.8) because it used **continuous QoE margins** plus an explicit
**regime-switch hysteresis Δ_RS = 0.35**, calibrated in Phase 1 to sit above the measured
boundary-oscillation swing (0.303). Protocol §10.2 has no such hysteresis at all — and
without it, DCA oscillates as badly as Global Utility.

### The variant matrix

Nine comparators × the archived 100 streams, across three map calibrations and every
reading of the ambiguous clauses:

| configuration | DCA-S SCR | DCA-C SCR | DCA-C MOS | CVR | DCA FAR | baseline FAR | verdict |
|---|---|---|---|---|---|---|---|
| C2 · protocol | 0.000 | 0.000 | 0.00 | N/A | 0.000 | 0.955 | DCA-C ≡ DCA-S, ablation empty |
| C3 · protocol | 0.000 | 0.000 | 0.00 | N/A | 0.000 | 0.989 | DCA-C ≡ DCA-S, ablation empty |
| C5 · protocol | 0.969 | 0.969 | 3.60 | N/A | 0.213 | 1.000 | DCA-C ≡ DCA-S, ablation empty |
| C3 · +defect-1 fix | 0.160 | 0.160 | 0.00 | N/A | 0.022 | 0.987 | DCA-C ≡ DCA-S, ablation empty |
| C3 · +conditional acquire | 0.160 | 0.989 | **4.34** | 1.000 | 0.022 | 0.987 | **DCA oscillates worse than the baselines** |
| C3 · +relaxed envelope | 0.160 | 0.986 | **3.46** | **0.054** | 0.022 | 0.987 | conditional retentions retrospectively invalid |

*(C2 / C3 / C5 place the boundary band at 2.0 / 2.45 / 5.0 MB/s respectively.)*

Every configuration is either an empty ablation, or **falsifies the paper's headline claim**
that DCA suppresses boundary oscillation.

---

## 4. What we recommend

1. **Keep the deterministic MB/s signal map.** It is a clear improvement and we can build,
   version and checksum it today.
2. **Keep the 3-level step QoE for *reporting*** — MeanQoE_exp, switch-lock 0.25,
   fail-safe 0.5. It is a fine experience model.
3. **But run the *decision* arithmetic on a QoE that preserves ordering within a class.**
   A piecewise-linear model through the *same anchors* (2 MB/s → 0.5, 5 MB/s → 1.0) keeps
   every threshold in the protocol meaningful while restoring the margin structure the DCA
   substrate needs.
4. **Move the 0.5 admissibility bar off the switch-penalised value** onto the candidate's
   own QoE (Defect 1).
5. **Give the conditional branch a relaxed, windowed envelope**, and let it *retain or
   restore the incumbent*; acquiring a *new* candidate stays with the strict branch
   (Defects 2–4).
6. **Restore a regime-switch hysteresis** — but **retune it jointly with the switch penalty**.
   They now live on the same scale, and v1's Δ_RS = 0.35 (calibrated on normalised margins)
   is too large here: combined with the 2 s penalty it makes proactive handoff arithmetically
   impossible, and we measure PHR(DCA) = 0. This retuning is a decision for you, not one we
   should make unilaterally.
7. **Decouple `overlap_risk` from the noise bound.** `d_t ≤ 2u` gives a **37 cm** band on our
   geometry (the hover episodes span 100 cm), so the three +Risk baselines and DCA-C's
   conditional branch barely see it. A frozen *geometric* threshold ties the overlap region
   to the map, which is what Sec. VI means by "boundary region".

## 5. Open questions

- **Scenario set.** §9.1 asks for 25 Cloud→Edge + 25 Edge→Cloud + 40 overlap hover + 10
  poor-remote hover. The paper's Sec. VI-A specifies 50 crossings + 50 hovers, *reused*.
  We have 50 crossings in **one** direction and 50 hovers at the boundary — **no reverse
  crossings and no poor-remote hover**. If §9.1 governs, we need ≈35 new Gazebo runs
  (~2–3 h). Importantly these need **none** of the edge/relay/middleware infrastructure —
  only Gazebo — so they are cheap. Which governs?
- **Candidate naming.** Paper: Ω = {C_edge,A, C_edge,B, C_local}. Protocol: {C_cloud,
  C_edge, C_local}. Physically we have two edges, not a cloud. Pure relabelling, but the
  tables must agree.
- **RTA** is defined in §10.2 but absent from the evidence-access matrix (§11.2) and from
  templates C1/C2. Comparator, or safety overlay? We followed the paper (comparator row,
  FAR/CER = N/A).
- **Availability.** §2.1 fixes it to 1.0; the paper keeps 12 unavailable-alternative
  episodes. We kept the real measured availability.
- **`d_t` is 0/0** when both remotes are dead. We froze `d_t := 0`.
- **Tick 0.** Is the initial assignment a "switch" that incurs the 2 s lock? We treated it as
  free; otherwise every episode carries a constant LockRate artefact.
- **Rate.** The paper says "100 immutable **5 Hz** streams"; the protocol fixes 2 Hz. We keep
  your time constants exact *in seconds* and derive ticks at 5 Hz, and run a 2 Hz decimation
  as a predeclared sensitivity check.

## 6. Caveat

Defects 1, 3 and 5 are algebraic and hold under any reading. Defects 2 and 4 depend on what
DCA selects during warm-up and under the response regime, which the protocol does not
specify; we tried every reading we could construct, and the variant matrix above reports all
of them. If you intended a reading we missed, tell us and we will re-run — the engine takes
about a minute over all 100 streams.

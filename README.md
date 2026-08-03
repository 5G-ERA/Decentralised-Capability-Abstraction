# Decentralised Capability Abstraction (DCA)

**Executable grounding for the DCA manuscript** — the governance engines, the
experimental protocol, the recorded data, and every script that turns that data
into the paper's tables.

Pure-standard-library Python. No dependencies except the optional ROS 2 bridge
(and `matplotlib` / `reportlab` if you want the figures and PDF reports).

---

## The problem in one paragraph

A connected robot can offload perception or planning to nearby edge services,
and those services can be perfectly *reachable* while being *invalid to deploy*:
latency has drifted past the timing budget, results have gone stale, calibration
no longer holds. Good instantaneous quality indicators (QoE) are **evidence, not
deployment authority**. DCA formalises the missing layer — a meta-level decision
about whether to keep the active capability, switch, fall back, ask for help,
defer, or declare that nothing available is sufficient — and makes every such
decision reconstructable after the fact.

The sharpest test of that idea is the **boundary region between two edge
services**, where quality indicators for the two edges flicker in anti-phase, a
naive controller chatters, and — worse — keeps *certifying* whichever edge
momentarily looks best. If the thesis works anywhere, it must work there.

![The boundary-region scenario: two edge capabilities along an 11 m corridor, and the recorded signal evidence showing where neither edge is strictly valid](docs/figures/scenario.png)

*The experimental scenario. **Left:** two edge capabilities serve one corridor
from opposite ends; the robot either crosses from A to B or hovers on the
boundary. **Right:** the signal evidence actually recorded during a clean
crossing. Outside the boundary region one edge is clearly the valid choice.
Inside it the two are indistinguishable — they cross at ≈0.58, well above the
hard protection floor, so both look perfectly deployable while neither is
strictly valid. That is the gap between* reachable *and* deployable *that DCA
governs. Regenerate with `python3 experiments/make_scenario_figure.py`.*

## Two levels of abstraction — DCA and E-DCA

The manuscript develops two related levels, and the distinction runs through
this repository:

- **DCA** — *Decentralised Capability Abstraction*: a generic, interface-driven
  governance abstraction that mathematically scopes and justifies simplification
  across capability-owned meanings. It replaces dependence on one complete global
  model with an envelope-bounded factorisation of capability and joint
  interfaces. Four properties — *Contextual Span*, *Semantic Locality*, *Semantic
  Composition* and *Authority Partitioning* — are individually necessary for the
  envelope-wide closed-loop interface-sufficiency guarantee, and *Meta-Decision
  Resolvability* (MDR) provides runtime reconstruction of realised decisions and
  transitions.
- **E-DCA** — *Experience-Grounded DCA*: realises that scoped simplification as a
  computational abstraction of subjective experience. A Bellman-inspired
  decomposition motivates revision through a persisted state and signed current
  and prospective impacts, including switching consequences; the resulting
  Subjective Experience Revision Equation recursively updates capability-relative
  experience and derives preference among supported capabilities.

So E-DCA does not replace DCA — it is what makes DCA executable. The repository
is named for the framework and contains both: `dca/` and `experiments/` ground
the abstraction and its benchmark, `section_vi_v4/` implements E-DCA.

## Where things are

| Path | What it is |
|---|---|
| [`section_vi_v4/`](section_vi_v4/) | **The engine under active development** — E-DCA, plus every development result for the v7 protocol |
| [`experiments/`](experiments/) | The boundary-region campaign: 100 recorded streams, Table III, the final report |
| [`dca/`](dca/) | The original governance library (Regret–Risk contract, evaluator, arbitrator, baselines, metrics) |
| [`protocol/`](protocol/) | Campaign protocol and per-machine operator instructions |
| [`ros2_bridge/`](ros2_bridge/) | ROS 2 Foxy nodes: stream recorder, scenario driver, preflight, netem coupler |
| [`REPRODUCIBILITY.md`](REPRODUCIBILITY.md) | **How to reproduce everything**, and the exact platform it was produced on |
| [`deliveries/`](deliveries/) | Dated supervisor deliverables (report + cover note) |
| [`paper/`](paper/) | Manuscript algorithm floats and suggested amendments |
| [`section_vi_v2/`](section_vi_v2/), [`section_vi_v3/`](section_vi_v3/) | Superseded engines, kept for the record |

## Quickstart

**Sanity check the original contract (seconds, no ROS):**

```bash
python3 tests/test_contract.py                # contract invariants of Sec. IV-V
python3 experiments/run_benchmark.py          # synthetic 100-trial Table III
```

**Reproduce the current study (under a minute, no ROS, no network):**

```bash
cd section_vi_v4/scripts
python3 run_table_iii.py --n 30               # Tables II and III, six methods
python3 run_noise_robustness.py --n 30 --check  # noise robustness, ±0…20%
python3 run_table_v_b.py                      # Table V-B, successor witness
python3 replay_mdr.py                         # independent MDR replay + faults
```

**Replay the recorded campaign (deterministic, from archived streams):**

```bash
python3 experiments/run_benchmark.py \
        --streams experiments/streams_real --tag real
cat experiments/results/real/table_iii.tex
```

The full command list, with what each script writes, is in
[`REPRODUCIBILITY.md`](REPRODUCIBILITY.md).

---

## Two bodies of evidence

The repository contains two studies. They answer different questions, were
produced by different means, and carry different reproducibility guarantees —
telling them apart is the key to navigating the rest of this repository.

| | **Study A — boundary-region campaign** | **Study B — E-DCA simulation study** |
|---|---|---|
| Question | Do the mechanisms behave as the theory predicts on *real* network data? | How do six governance methods compare under *matched, repeatable* conditions? |
| Method | 100 physical trials on three machines, replayed offline | Seeded simulation, 200 s trials, six methods |
| Produces | Table III of the original manuscript | Tables II–V of the restructured manuscript |
| Reproducible here | Replay yes; re-recording needs the hardware | Completely, bit-exact |
| Lives in | `experiments/` | `section_vi_v4/` |

### Study A — the boundary-region campaign

A simulated SUMMIT XL operates between two edge detection services running on
two separate machines, over a real network. 100 immutable observation streams
were recorded — 50 direct crossings and 50 boundary-hovering trials, across
clean, `no_alt`, `degraded` and `jitter` conditions — and five governance
mechanisms were then replayed **offline over the same streams**.

That offline replay is the point, not a shortcut: it isolates governance logic
from perception, navigation and networking, so any difference between mechanisms
comes from the decision logic alone. The campaign's success criterion was
therefore the **integrity of the data**, explicitly not making any mechanism look
good.

The result reproduces every qualitative prediction of the theory: the
QoE-authority baselines falsely certify boundary operation 100% of the time and
chatter; runtime assurance is purely reactive; both DCA variants never falsely
certify, suppress micro-chattering entirely, and hand off proactively in 98% of
crossings.

Start with [`protocol/TESTING_PROTOCOL.md`](protocol/TESTING_PROTOCOL.md) for the
design, and `experiments/FINAL_REPORT/` for the results.

### Study B — the E-DCA simulation study

The manuscript has since been restructured as **"Decentralised Capability
Abstraction for Connected Intelligence Governance" (V4)**, which introduces the
two levels described above. Study A's engine and data remain valid as recorded
evidence; the engine under development is **E-DCA**, the experience-grounded
realisation.

A 1-D corridor with one antenna per edge; capabilities Local, Edge1 and Edge2;
200 s trials with phases stable → hovering → sustained change → recovery. Six
methods are compared on matched trajectories: QoE-Max, fixed-utility, three
E-DCA ablations, and a shared global-state predictor.

Everything is generated by named scripts into machine-readable CSVs from a frozen
configuration — **manual transcription into the manuscript is prohibited by the
protocol**. Seeds are derived by SHA-256 so runs reproduce across processes and
machines.

## Project status

**Development-side work for the v7 protocol is complete:** Tables II and III for
all six methods, the speed sweep and crossover analysis, the transfer-margin
boundary study, noise robustness from ±0 to ±20%, the suppression attribution,
the counterfactual-horizon evidence, and Table V-B (the controlled successor
witness with four versioned representation projections).

**The held-out evaluation bank (seeds 9000–9299) has never been executed.** It
stays that way until the development parameters are signed off and the
configuration is frozen, per the protocol's gate. Everything in
`section_vi_v4/results/` is development-bank evidence, and the two tables that
depend on held-out data are absent rather than provisional.

Latest deliverable: [`deliveries/2026-08-03/`](deliveries/2026-08-03/) — the
noise-robustness extension and the remaining development results, with the open
decisions listed in its cover note.

## Reproducibility

[`REPRODUCIBILITY.md`](REPRODUCIBILITY.md) is the dedicated specification, and
the right entry point for anyone auditing the work. It covers:

- the **experimental platform** — three machines, their roles, wired network
  topology, and the mandatory DDS domain isolation that makes the fault modes
  meaningful;
- the **software stack** with versions, and precisely which 5G-ERA components
  were in the loop (relay network application, object-detection NetApp, in direct
  mode) and which were **not** (the middleware Task Planner, blocked by a known
  defect) — so no reader infers the campaign validates the orchestration path;
- the **experimental design**, fault modes and per-mode trial counts;
- the **calibration and freeze procedure**, with SHA-256 pins of the frozen
  artefacts;
- the **determinism guarantees**, seed banks and held-out gate of Study B;
- the exact **commands** that regenerate every table;
- the **known deviations and threats to validity**.

Two verification procedures are built into the code rather than performed by
hand. `run_noise_robustness.py --check` re-derives overlapping sweep cells and
asserts they reproduce the archived results exactly. `replay_mdr.py` is an
independent replayer that consumes only the persisted decision record and the
frozen mappings, checks nine invariants at 1e-6 tolerance, and injects 25 fault
types across four classes — it caught a real engine defect during development.

## Key ideas, and where they live in the code

- **QoE is evidence, not authority.** Baselines treat quality indicators as
  deployment authority; DCA certifies claims through a regime progression
  (reserve → margin → relaxed envelope) and records *why* each decision was
  permitted, as reason codes plus replayable logs.
- **Regret** (Principle 2) is computed from the governance history itself —
  switch-over, margin collapse, fallback: *"if I switch a couple of times very
  fast I will have regret"*.
- **Risk** (Principle 3) is observable contextual strain, including the
  semantic-map problematic-zone prior: *"the prior knowledge can actually solve
  the unexpected"*.
- **Relaxed stability** requires *sustained* envelope exceedance — transient
  spikes are tolerated; the defensive relaxed selection is argmin tension within
  a calibrated stability band; re-entry from GovernanceResponse requires a
  recovered strict set. These three refinements are documented at the point of
  implementation and as suggested manuscript amendments in
  [`paper/README.md`](paper/README.md).
- **SCR (Service Continuity Ratio)** is reported alongside the manuscript's three
  metrics because PHR/MOS/FCR share a blind spot: a policy that retreats to
  fallback immediately and never returns scores a perfect 100/0/0 while
  delivering zero edge service. SCR is what separates DCA-RR from the maximally
  conservative DCA-NS at equal FCR.
- **Calibration is data, not code.** All arbitration thresholds live in
  [`experiments/config/dca_params.json`](experiments/config/dca_params.json) and
  are frozen before any benchmark run; the E-DCA equivalent is
  [`section_vi_v4/config/frozen_candidate_v1.json`](section_vi_v4/config/frozen_candidate_v1.json).

### Manuscript ↔ code (original engine, Study A)

| Manuscript | Code |
|---|---|
| Claims `z_it`, `kappa_t`, `Log_t`, reason codes `eta` (Sec. V-A/V-F) | [`dca/types.py`](dca/types.py) |
| **Principle 2** — Regret `zeta^G`, corrected `tau~`, budget `eps` (Sec. V-B) | [`dca/regret.py`](dca/regret.py) |
| Local QoE reserve `rhoQ`, strict gate, score `S` (Sec. V-C/V-D) | [`dca/evaluator.py`](dca/evaluator.py) |
| Margin `mu`, robustness `R_DCA` (Prop. 4, Sec. V-D) | [`dca/arbitrator.py`](dca/arbitrator.py) |
| **Principle 3** — Risk `Risk^W`, `chi^R`, envelopes (Sec. V-E) | [`dca/risk.py`](dca/risk.py) |
| GovernanceResponse + priority order (Sec. V-F/V-G) | [`dca/arbitrator.py`](dca/arbitrator.py) |
| DCA-NS / DCA-RR variants, `e→Q→Z→B→kappa→d→Log` schema (Sec. IV-F, VI-D) | [`dca/governor.py`](dca/governor.py) |
| Baselines: global utility, QoS hysteresis, runtime assurance (Sec. VI-D) | [`dca/baselines.py`](dca/baselines.py) |
| PHR / MOS / FCR (Sec. VI-F) + proposed SCR | [`dca/metrics.py`](dca/metrics.py) |
| Table III generator (same streams for all mechanisms, Sec. VI-E) | [`experiments/run_benchmark.py`](experiments/run_benchmark.py) |
| Algorithm floats for the manuscript | [`paper/algorithm_principle2.tex`](paper/algorithm_principle2.tex), [`paper/algorithm_principle3.tex`](paper/algorithm_principle3.tex) |

### Manuscript ↔ code (E-DCA, Study B)

| Manuscript | Code |
|---|---|
| World, trajectories, subjective experience (SRE), prospective Risk, shared arbiter | [`section_vi_v4/scripts/edca_core.py`](section_vi_v4/scripts/edca_core.py) |
| Table II (design record) and Table III (six methods) | [`section_vi_v4/scripts/run_table_iii.py`](section_vi_v4/scripts/run_table_iii.py) |
| Speed sweep and crossover analysis | [`section_vi_v4/scripts/run_speed_sweep.py`](section_vi_v4/scripts/run_speed_sweep.py) |
| Transfer-margin boundary study | [`section_vi_v4/scripts/run_margin_boundary.py`](section_vi_v4/scripts/run_margin_boundary.py) |
| Noise robustness, ±0…20% | [`section_vi_v4/scripts/run_noise_robustness.py`](section_vi_v4/scripts/run_noise_robustness.py) |
| Attribution of transfer suppression | [`section_vi_v4/scripts/run_suppression_attribution.py`](section_vi_v4/scripts/run_suppression_attribution.py) |
| Counterfactual-horizon evidence | [`section_vi_v4/scripts/run_cf_horizon.py`](section_vi_v4/scripts/run_cf_horizon.py) |
| Table V-B, controlled successor witness | [`section_vi_v4/scripts/run_table_v_b.py`](section_vi_v4/scripts/run_table_v_b.py) |
| MDR replay and fault injection (Table V-A machinery) | [`section_vi_v4/scripts/replay_mdr.py`](section_vi_v4/scripts/replay_mdr.py) |

## Working conventions

These are enforced, not aspirational, and they are why the results can be
audited:

1. **Recorded data is immutable.** A run that violated a precondition was deleted
   and re-recorded, never repaired.
2. **Calibration is frozen before evaluation**, and pinned by hash. No code or
   configuration changes after the freeze line.
3. **Tables are generated, never transcribed.** Every published number comes from
   a CSV written by a named script.
4. **Held-out data stays held out** until the configuration is frozen.
5. **Seeds are derived deterministically** (SHA-256, never a per-process hash),
   and every sweep emits a seed manifest.

## Related 5G-ERA repositories

- Simulation: [SUMMIT_XL_SWTICHOVER](https://github.com/adrianLIrobotics/SUMMIT_XL_SWTICHOVER)
- Relay: [relay_network_application](https://github.com/5G-ERA/relay_network_application)
- Semantic signal map (IROS'23): [signalQualityNetworkApplicationRos2](https://github.com/5G-ERA/signalQualityNetworkApplicationRos2)
- Middleware: [middleware](https://github.com/5G-ERA/middleware)

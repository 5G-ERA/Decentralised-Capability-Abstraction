# Decentralised Capability Abstraction (DCA)

This repository holds the code, prompts, configurations and records for the paper

> R. Qiu, D. Pham, A. Lendinez Ibanez and D. Li, **"Decentralised Capability Abstraction: Establishing Structural
> Governance Across Independently Owned Capabilities"**, prepared for *IEEE Transactions on Systems, Man, and
> Cybernetics: Systems*.

The paper cites the tag **`dca-publication-reproducible`** (Supplementary Section S1.11). Every result it reports can be
recomputed from that tag without a model call, without network access and without credentials (see
[Reproducing the results](#reproducing-the-results)).

---

## What the paper is about:

Systems assembled from independently owned agents, tools and controllers must determine at runtime which capability may
act, although no party has a complete model of the others. DCA is a mathematical formalism of structural governance for
decision processes whose representation is constructed at runtime, from capability-owned interfaces, under a declared
**release** that states what is permitted. DCA is a problem formalism, not a decision method. A utility, an MDP policy or
an agentic orchestrator can choose among the permitted decisions.

The paper proves the following:

- **An exact test** (Propositions 1 and 2). A representation can govern exactly when all situations that it makes
  indistinguishable share a permitted decision with compatible successors. The paper calls this closed-loop
  resolvability.
- **Sufficient conditions** (Theorem 1). Four conditions, *Contextual Span*, *Semantic Locality*, *Semantic Composition*
  and *Authority Partitioning*, suffice to recover every declared governance target.
- **Necessary conditions** (Proposition 4). Each condition is necessary wherever its facts alone change a declared
  target. Without those facts, no decision method can recover that target.
- **Revision** (Proposition 8). Keeping or revising the release is a decision process of the same kind, one level up.
  The same theory therefore applies to revisions by self-improving agents (Section VI).

The proofs are in the paper and in Supplementary Section S3, and there is no code for them. This repository implements
the demonstration of Section V.

## The demonstration (Section V and Supplementary S1, S2 and S4):

![Two edge capabilities serve one corridor from opposite ends; in the boundary region their recorded signals cross at about 0.58, well above the protection floor, so both look deployable while neither is strictly valid](docs/figures/scenario.png)

*The setting behind the demonstration. **Left:** two edge capabilities serve one corridor from opposite ends, and the
robot either crosses from one to the other or hovers on the boundary. **Right:** the signal of each edge recorded
during a clean crossing. Outside the boundary region one edge is clearly the valid choice. Inside it, the two signals
cross at about 0.58, well above the hard protection floor. Both edges therefore look deployable, while neither is
strictly valid. This is where authority becomes ambiguous, and where history can favour an edge that current evidence
no longer supports. The figure comes from the earlier boundary-region campaign, with real recorded signals (see
[Earlier material](#earlier-material)). The paper's demonstration simulates the same kind of setting, with Edge1, Edge2
and Local. Regenerate it with `python3 experiments/make_scenario_figure.py`.*

The demonstration is a simulated local–edge robot system. A robot moves over a map served by two edge servers, Edge1
and Edge2, which have different owners. An onboard capability, Local, executes the fallback. Three arms are compared
under one release:

- **Fixed-eligibility loop:** the capabilities that may act are settled before deployment.
- **Agentic:** a manager agent decides at runtime from the reports of one agent per capability.
- **DCA:** the capabilities that may act are established at every boundary from their interfaces.

There are two experiments:

- **E1** compares DCA with the fixed-eligibility loop, together with the condition ablations, at releases A, B and C.
  It uses 450 held-out trajectories in four families (S-base, S-dip, S-load, S-asym), that is, 90,000 boundaries per
  release, and no language model. Both arms use the same deterministic resolver, **E-DCA**. E-DCA is one possible
  resolver. It is not part of DCA, nor the best performer in every family (Results S2.5).
- **E2** compares DCA with the agentic loop, using the same manager, language model and rules in both arms. It ran
  under release C on 20 held-out trajectories. It is complemented by a replicate of four trajectories and a check with
  the Magentic framework. All agents and managers use `moonshotai.kimi-k2.5` on Amazon Bedrock, at temperature 0, with
  at most 2048 output tokens.

The fixed-eligibility loop violated the release at 1,437 of 4,601 boundaries where context had changed, and DCA at none.
Given the same data, DCA raised the share of agentic decisions with verified grounds from 0.126 to 0.994 (Table III).

The paper's code was written under earlier names, and they remain in the paths. The folder `section_vi_v4/` is named
after a section of an earlier draft. Its engine is `edca_core.py`. These names are kept because the frozen code and the
records refer to them.

## Where things are:

| In the paper | In this repository |
|---|---|
| Protocol S1: system, families, releases, arms, measures | `section_vi_v4/scripts/` and `section_vi_v4/config/`, frozen at tag `dca-v2.3-freeze` |
| Table S1.8: the script for each part of the protocol | `section_vi_v4/scripts/`; the exact tests, `e2_tests_exacto.py`, are in `section_vi_v4/post_freeze/` |
| Hashes of every script, prompt and configuration of the held-out run | `section_vi_v4/results/freeze_record.json` |
| Results S2 and Table III | `section_vi_v4/results/heldout/` (`NOTE_on_provenance.md` says which script wrote each file) |
| Every record of the E2 run, with the request and response of each model call | `section_vi_v4/results/heldout/e2_records/` (`reservado/`, `replica/`, `magentic_reservado/`) |
| Results S2.10, development runs of S-dip 1500 | `section_vi_v4/results/dev_e2_records_S-dip_1500/` |
| Results S2.11, the interface at a held-out boundary | `section_vi_v4/results/heldout/boundary_S-dip_9400_t60.json` |
| Results marked †, from scripts written after the freeze | `section_vi_v4/post_freeze/` (its `README.md` gives the command for each) |
| The two replayers of Results S2.3 | `section_vi_v4/scripts/replay_s.py` and `section_vi_v4/scripts/replay_independent.mjs` |

`section_vi_v4/results/` also keeps development reports from earlier versions of the protocol. Only `results/heldout/`
supports a claim of the paper.

## The tags:

| Tag | What it is |
|---|---|
| `dca-publication-reproducible` | **The version the paper cites.** It contains the frozen code plus everything that came after it: the held-out results, every E2 record, the records behind Results S2.10 and the scripts written after the freeze. `scripts/` and `config/` are unchanged from the freeze. |
| `dca-v2.3-freeze` | The code, configuration and prompts frozen on 1 December 2026, before the held-out run. The held-out run was launched from this commit, and its gate refuses the held-out seeds anywhere else. |
| `dca-v2.3-postfreeze`, `dca-v2.3-reproducible` | Earlier tags of the same work, kept so that existing references still resolve. |

"v2.3" is the version of the manuscript when the code was frozen.

## Reproducing the results:

```bash
git clone https://github.com/5G-ERA/Decentralised-Capability-Abstraction.git dca
cd dca
git checkout dca-publication-reproducible
bash section_vi_v4/post_freeze/reproduce_v2.3.sh /tmp/dca_v2.3_reproduction
```

The script needs git, Python 3 (standard library only) and Node.js, and takes about eight minutes. It adds a worktree of
`dca-v2.3-freeze` beside the clone and recomputes every held-out result from the stored records, with the frozen code.
It then compares each output with the committed file.
[`section_vi_v4/REPRODUCE_V2.3.md`](section_vi_v4/REPRODUCE_V2.3.md) lists what each step recomputes and what the
comparison is expected to report.

E1 is deterministic given its seeds, and the stored E2 records replay exactly. A new E2 run calls a hosted model, which
can vary between runs even at temperature 0. Such a run should therefore reproduce the results statistically, not
decision by decision (Supplementary Section S1.11).

## Earlier material:

Everything below comes from earlier drafts of the manuscript, which framed the work differently. Those drafts described
a governance layer with an experience-grounded realisation (E-DCA), and they reported a boundary-region campaign
recorded with a simulated SUMMIT XL over a real network. The current paper does not use any of this material, and the
code of `section_vi_v4/` imports none of it. It is kept for the record and is not maintained.

| Path | What it was |
|---|---|
| `experiments/`, `protocol/`, `ros2_bridge/` | The boundary-region campaign: recorded streams, protocol and ROS 2 nodes |
| `dca/`, `tests/`, `pyproject.toml` | The original governance library (Regret–Risk contract) |
| `section_vi_v2/`, `section_vi_v3/` | Superseded engines |
| `paper/`, `docs/` | Algorithm floats and reports for earlier drafts |
| [`REPRODUCIBILITY.md`](REPRODUCIBILITY.md) | How to reproduce those earlier studies |

Related 5G-ERA repositories, used by the earlier campaign:

- Simulation: [SUMMIT_XL_SWTICHOVER](https://github.com/adrianLIrobotics/SUMMIT_XL_SWTICHOVER)
- Relay: [relay_network_application](https://github.com/5G-ERA/relay_network_application)
- Semantic signal map (IROS'23): [signalQualityNetworkApplicationRos2](https://github.com/5G-ERA/signalQualityNetworkApplicationRos2)
- Middleware: [middleware](https://github.com/5G-ERA/middleware)

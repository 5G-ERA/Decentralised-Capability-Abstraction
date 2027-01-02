# Decentralised Capability Abstraction (DCA)

This repository holds the code, prompts, configurations and records for the paper

> R. Qiu, D. Pham, A. Lendinez Ibanez and D. Li, **"Decentralised Capability Abstraction: Establishing Structural
> Governance Across Independently Owned Capabilities"**, prepared for *IEEE Transactions on Systems, Man, and
> Cybernetics: Systems*.

The paper cites the archived version of the tag `dca-publication-reproducible` (Supplementary Section S1.11). Every
held-out result can be recomputed from the stored records without a model call, network access or credentials, once the
repository has been cloned (see [Reproducing the results](#reproducing-the-results)).

**Contents:** [The paper](#what-the-paper-is-about) · [The demonstration](#the-demonstration-section-v-and-supplementary-s1-s2-and-s4) · [Where things are](#where-things-are) · [Tags](#the-tags) · [Reproducing the results](#reproducing-the-results) · [AI tools](#use-of-ai-tools) · [Licence](#licence)

---

## What the paper is about:

The paper studies how to govern a system whose parts belong to different owners, when nobody holds a full model of all
of them. It gives an exact test for when this is possible (Propositions 1 and 2), four conditions that are enough to
guarantee it for everything the release declares, up to a check on successors (Theorem 1), a result on what cannot be
left out (Proposition 4), and an extension to changing the rules themselves (Proposition 8). See the paper for the
precise statements.

The proofs are in the paper and in Supplementary Section S3, and there is no code for them. This repository implements
the demonstration of Section V.

## The demonstration (Section V and Supplementary S1, S2 and S4):

The code simulates a robot that travels through an area covered by two edge servers, Edge1 and Edge2, run by different
owners, with an onboard fallback called Local. It implements three arms, all under one release:

- **Fixed-eligibility loop:** which capabilities may act is decided once, before deployment.
- **Agentic:** at run time, a manager agent chooses, using reports from one agent for each capability.
- **DCA:** at each boundary, which capabilities may act is worked out again from their interfaces.

There are two experiments:

- **E1** compares DCA with the fixed-eligibility loop, together with the other ablations, at release C. The reference
  resolver is also run at releases A and B. E1 uses no language model: 450 held-out trajectories from four families
  (S-base, S-dip, S-load, S-asym) give 90,000 boundaries per release. DCA and the fixed-eligibility loop both use
  **E-DCA**, a deterministic resolver. It is not part of DCA, and it is not the best resolver in every family
  (Results S2.5).
- **E2** compares DCA with the agentic loop; both arms have the same manager, language model and rules. It ran under
  release C on 20 held-out trajectories, with a replicate of four trajectories and a check with the Magentic framework
  beside it. Every agent and manager in E2 calls `moonshotai.kimi-k2.5` through Amazon Bedrock, with temperature 0 and
  an output limit of 2048 tokens. Neither arm filters the manager's decisions through a gate.

In E1, at the 4,601 boundaries where the context had changed, the fixed-eligibility loop broke the release 1,437 times
and DCA never did. In E2, on the same trajectories for both arms, the share of agentic decisions whose grounds could be
verified was 0.126 in the agentic loop and 0.994 under DCA (Table III).


## Where things are:

The paper's code, configuration and records are all in `section_vi_v4/`; the table below identifies the
relevant paths. Material from earlier drafts of the manuscript, which the paper does not use, is kept apart in
[`earlier_drafts/`](earlier_drafts/README.md).

The paths keep the names of earlier drafts: `section_vi_v4/` is named after a section of an earlier draft, and its
engine is `edca_core.py`. The frozen code and the records refer to these names, so they stay.

| In the paper | In this repository |
|---|---|
| Protocol S1: system, families, releases, arms, measures | `section_vi_v4/scripts/` and `section_vi_v4/config/`, frozen at tag `dca-v2.3-freeze` |
| Table S1.8: the script for each part of the protocol | `section_vi_v4/scripts/`; the exact tests, `e2_tests_exacto.py`, are in `section_vi_v4/post_freeze/` |
| Hashes of every script, prompt and configuration of the held-out run | `section_vi_v4/results/freeze_record.json` |
| Results S2 and Table III | `section_vi_v4/results/heldout/` (`NOTE_on_provenance.md` says which script wrote each file) |
| Every record of the E2 run, with the request and response of each model call | `section_vi_v4/results/heldout/e2_records/` (`reservado/`, `replica/`, `magentic_reservado/`) |
| Results S2.10, development runs of S-dip 1500 | `section_vi_v4/results/dev_e2_records_S-dip_1500/`, listed in `section_vi_v4/results/s2_10_listing.json` |
| Results S2.11, the interface at a held-out boundary | `section_vi_v4/results/heldout/boundary_S-dip_9400_t60.json` |
| Results marked †, from scripts written after the freeze | `section_vi_v4/post_freeze/` (its `README.md` gives the command for each) |
| The two replayers of Results S2.3 | `section_vi_v4/scripts/replay_s.py` and `section_vi_v4/scripts/replay_independent.mjs`; their comparison, `section_vi_v4/results/independent_replay_at_tag.txt` |

`section_vi_v4/results/` also keeps development reports from earlier versions of the protocol. The files behind the
paper's results are the ones named in this table.

## The tags:

| Tag | What it is |
|---|---|
| `dca-publication-reproducible` | **The version the paper cites:** the frozen code, with `scripts/` and `config/` unchanged, plus the held-out results, every E2 record, the S2.10 records and the scripts written after the freeze. |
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

![How the reproduction script works: a clone at the publication tag adds a worktree of the freeze tag, whose held-out gate opens only in a clean checkout; E1, E2 and Results S2.3, S2.10 and S2.11 are recomputed from the stored records; compare_reproduction.py compares each output with the committed result](docs/figures/reproduction_flow.png)

*What `reproduce_v2.3.sh` does. The recomputation calls no model and uses no network: the E2 and S2.10 steps replay
the stored model requests and responses. The comparison covers the result files listed in `REPRODUCE_V2.3.md`, not
every file in the repository. Drawn with archify from `docs/figures/reproduction_flow.workflow.json`.*

The script needs git, Bash, Python 3.9 or later (standard library only) and Node.js. It writes into the directory given
(by default `/tmp/dca_v2.3_reproduction`) and adds a worktree of `dca-v2.3-freeze` at `../dca-freeze`, or at `$FREEZE`
if set, because the held-out gate opens only in a clean checkout of that tag. It recomputes every held-out result from
the stored records, with the frozen code and the scripts written after the freeze, and compares each output with the
committed file. A run from a fresh clone on 30 December 2026 (Python 3.14.7, Node.js 26.5.0) took 7 min 7 s: of 39
committed result files, 35 were identical and 4 equal apart from the script hash they record.
[`section_vi_v4/REPRODUCE_V2.3.md`](section_vi_v4/REPRODUCE_V2.3.md) lists what each step recomputes, and what the
comparison checks and does not check.

Run the script from a clone of this repository. The archived copy on Zenodo is a snapshot without the Git history,
which the script needs.

E1 is deterministic given its seeds, and the stored E2 records replay exactly. A new E2 run calls a hosted model, whose
answers may differ from one run to the next even at temperature 0, so it should match the results statistically rather
than decision by decision (Supplementary Section S1.11).

## Use of AI tools:

Claude (Anthropic), used through Claude Code, helped write the code and documentation of this repository. Most commits
name it in a `Co-Authored-By` line, as Claude Opus 5, Claude Opus 5.5 or Claude Fable 5, which is why GitHub lists
Claude as a contributor. In the earlier boundary-region campaign (see [`earlier_drafts/`](earlier_drafts/README.md)), Claude
Fable 5 agents also conducted the runs, following the instructions in `earlier_drafts/protocol/`.

GPT-6 Astra (OpenAI), used through Codex, reviewed the documentation against the paper and the code, and reviewed the
replacement of local-network identifiers.

Kimi K2.5, the language model in E2, is part of the experiment, not a writing or review tool.

## Licence:

- **Code: Apache-2.0** ([`LICENSE`](LICENSE)): the software, scripts, configurations and prompts in `section_vi_v4/`
  (including `post_freeze/`) and in `earlier_drafts/` (`dca/`, `tests/`, `ros2_bridge/`, `experiments/`, `section_vi_v2/`
  and `section_vi_v3/`).
- **Data, figures and documentation: CC BY 4.0** ([`LICENSE-DATA`](LICENSE-DATA)): the results and records under
  `section_vi_v4/results/` (every E2 record included) and `earlier_drafts/section_vi_v*/results/`, the recorded
  streams, results and reports of `earlier_drafts/experiments/`, the reports in `earlier_drafts/docs/`, the documents in
  `earlier_drafts/protocol/`, the algorithm floats in `earlier_drafts/paper/`, the figures and all documentation, the
  Markdown files included.

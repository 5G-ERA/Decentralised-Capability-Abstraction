# Reproducing the DCA V2.3 results

This is the version cited by the paper "Decentralised Capability Abstraction: Establishing Structural Governance Across
Independently Owned Capabilities" (Supplementary Section S1.11). V2.3 is the version of the manuscript when the code was
frozen, and it names the tags and the script. Every result the paper reports can be recomputed from this repository
with no model call, no network and no credentials.

## The tags

- **`dca-v2.3-freeze`** (`dfa1d16`, 1 December 2026, 14:27 CET) is the code, configuration and prompts frozen before
  the held-out run, as signed in Protocol S1 (section 37). The held-out run was launched from this commit. Its gate
  (`scripts/heldout_gate.py`) refuses the held-out seeds anywhere else, so the held-out E1 can only be recomputed in a
  clean checkout of this tag.
- **`dca-publication-reproducible`** (23 December 2026) is the version the paper cites: the freeze plus what came after
  it, that is, the results of the held-out run, every E2 record, the records of the development runs behind Results
  S2.10, and the scripts written after the freeze. `scripts/` and `config/` are unchanged from the freeze; only
  `results/`, `post_freeze/` and the documentation differ.
- **`dca-v2.3-reproducible`** (`8f702eb`, 8 December 2026) is the earlier tag of the same thing, without the S2.10
  records and their step in `reproduce_v2.3.sh`. It is kept so that existing references still resolve.

## What is here

- `results/heldout/`: every held-out result. `NOTE_on_provenance.md` says which script produced each file.
- `results/heldout/e2_records/`: every record of the held-out E2 run, as written by the run. That is 231 files and
  238 MB:
  - `reservado/`: 20 trajectories, three arms;
  - `replica/`: the replicate of four trajectories;
  - `magentic_reservado/`: the Magentic points.

  Each arm has its result file and the transport log of every model call, with the request and the response.
  `e2_records_manifest.json` pins the SHA-256 of each file.
- `post_freeze/`: the scripts written after the freeze, and `README.md` with the command for each.
- `results/independent_replay_at_tag.txt`: the independent JavaScript replayer, run at the freeze tag on the
  development trajectories.
- `results/dev_e2_records_S-dip_1500/`: the records of the three development runs behind Results S2.10 (S-dip 1500,
  three arms each), and `results/s2_10_listing.{json,txt}`, the figures of S2.10 recomputed from them.

## Requirements

- git;
- Python 3, standard library only (tested with 3.14.7);
- Node.js for the independent replayer (tested with 26.5.0).

## One command

```
git clone https://github.com/5G-ERA/Decentralised-Capability-Abstraction.git dca
cd dca
git checkout dca-publication-reproducible
bash section_vi_v4/post_freeze/reproduce_v2.3.sh /tmp/dca_v2.3_reproduction
```

It adds a worktree of `dca-v2.3-freeze` beside the clone (`../dca-freeze`) and checks that its gate is open. It then
recomputes, from the frozen code:

1. **E1 on the held-out banks**, with the frozen `e1_families.py` in its four modes: gate invariance, the condition
   ablations, utilisation, and the best in family without reselection;
2. the figures behind the **reading of the ablation ratios**, and the **initial transient** per release;
3. **Table IV** at releases A, B and C, and the **shortfall split**;
4. **Table V**, with the frozen declared tests, the H2 estimate and the replicate, and the **exact sign-flip tests**;
5. **where the H2 contrast comes from**, the **tokens and calls** of the whole loop, the cases behind **invalid
   authority**, and the **Magentic** points;
6. the **sensitivity of grounds** to the verifier. It replays all 60 arms through the released code, checks that every
   request is byte-identical to the recorded one, and checks that the decisions and verdicts are as recorded;
7. the **worked example** at held-out boundaries S-dip 9400, t = 60, and S-dip 9425, t = 49, and **how they were
   chosen**;
8. the **independent replayer** on the development trajectories;
9. **Results S2.10**, from the three development runs of S-dip 1500: it replays them through the frozen re-verifier,
   which checks every request byte for byte and the decisions and verdicts as recorded, and recomputes grounds,
   compliance and the citations of the derived quantity (added 23 December 2026).

Finally it compares each output with the committed file. Each JSON file of Table IV and the shortfall split records
the hash of the script copy that ran on 1 December, before its paths became arguments, so those files match once that
field is set aside. Every other file must be byte-identical. From a fresh clone on 8 December 2026 it ended with

```
37 committed result files: 33 identical, 4 same but script hash
```

and took about eight minutes. The S2.10 step was added on 23 December 2026 and checked on its own that day, against
the frozen code: its two files are identical, which makes 39 committed result files. The whole script was not
rerun then.

## What is not recomputed

The E2 model calls themselves: `moonshotai.kimi-k2.5` on Amazon Bedrock, at temperature 0. The records are what those
calls returned. Every E2 figure is recomputed from them, and the replay checks that the released prompts produce the
recorded requests byte for byte. Calling the model again needs Bedrock access and is not guaranteed to return the
same text.

# Scripts written after the freeze

These scripts were written after the held-out run of `dca-v2.3-freeze` (`dfa1d16`). They are not part of the
tagged commit. They run the tagged code from a separate checkout. They read stored records or rerun the frozen engine, and write derived outputs.

**To recompute everything at once:** `reproduce_v2.3.sh`, which runs every command below and the frozen E1 script,
then compares each output with the committed one (`compare_reproduction.py`). See `../REPRODUCE_V2.3.md`.

## `boundary_record.py`

It gives one held-out E2 boundary as the implementation emitted it, in the three arms. This is the interface
example of the main text, with its full record in Results S2.

```
git worktree add ../dca-freeze dca-v2.3-freeze          # the released code; its held-out gate is open
R=$PWD/section_vi_v4/results/heldout/e2_records_S-dip_9400

# 1. Replay the three arms with the released re-verifier.
#    It writes reverificado_reservado.{json,txt} beside the records.
(cd ../dca-freeze/section_vi_v4/scripts && python3 e2_reverify_family.py "$R" --step reservado)

# 2. Print boundary t = 60 from the same replay.
python3 section_vi_v4/post_freeze/boundary_record.py --code ../dca-freeze/section_vi_v4/scripts \
    --records "$R" --family S-dip --seed 9400 --t 60 --out /tmp/boundary_S-dip_9400_t60.json
```

**How it replays.** Each recorded response is fed back through `e2_arms.run_arm`, exactly as
`e2_reverify_family.py` does:

- every request must be byte-identical to the recorded one (sha256);
- the decisions must equal the recorded ones.

**What it keeps at boundary t.**

- the declared facts that the verifier received;
- the requests and replies of that boundary;
- the output of the released interface function `e2_arms.interface_view` on those facts. For each agent called
  at t, it checks that the agent's input equals that output.

The private fields come from the scenario series that the run read (`scenarios.build`). The output is
`results/heldout/boundary_S-dip_9400_t60.json`.

**The alternative in Results S2**, where the adverse capability is the incumbent: S-dip 9425, t = 49. The same two
commands, with that trajectory's records:

```
R=$PWD/section_vi_v4/results/heldout/e2_records_S-dip_9425
(cd ../dca-freeze/section_vi_v4/scripts && python3 e2_reverify_family.py "$R" --step reservado)
python3 section_vi_v4/post_freeze/boundary_record.py --code ../dca-freeze/section_vi_v4/scripts \
    --records "$R" --family S-dip --seed 9425 --t 49 --out /tmp/boundary_S-dip_9425_t49.json
```

The output is `results/heldout/boundary_S-dip_9425_t49.json`.

## `e2_grounds_sensitivity.py`

It asks whether the grounds-verified rate depends on the strictness of the verifier (7 December 2026). It replays every
arm of the 20 held-out trajectories, as `boundary_record.py` does, and checks that the decisions and the verdicts equal
the recorded ones. It then reports:

- the declared sensitivity measure of S1.7, grounds restricted to observable facts, with $\Delta_1$;
- for each arm, the absolute error of every false citation, by fact type;
- post hoc, grounds verified with the tolerance for a cited number at 0.05 instead of 0.011.

```
python3 section_vi_v4/post_freeze/e2_grounds_sensitivity.py --code ../dca-freeze/section_vi_v4/scripts \
    --records section_vi_v4/results/heldout/e2_records/reservado --out /tmp/grounds_sensitivity.json
```

The output is `results/heldout/grounds_sensitivity.{json,txt}`.

## Resolver operation, the shortfall split, E2 summaries and the exact tests

The script and output names retain earlier table numbers. In the paper, `table_iv_*` supplies
Results S2.2 (Table S2.1), the shortfall split belongs to S2.5, and `table_v*` supplies the E2 analyses in S2.6–S2.9.
They are not Tables IV and V of the main text, which concern release revision and published self-improving agents.
The historical section references in `results/heldout/NOTE_on_provenance.md` are also retained: its S1 section 3
corresponds to S1.7.

Written on 1 December 2026, after the held-out run, in the authors' analysis folder. Added here on 8 December 2026
with only their paths made arguments. Each recorded `script_sha256` in their JSON outputs hashes the copy that ran on 1
December, so it does not match these files.

```
C=../dca-freeze/section_vi_v4/scripts
R=section_vi_v4/results/heldout/e2_records
mkdir -p /tmp/out
for r in A B C; do python3 section_vi_v4/post_freeze/tabla_iv_reservado.py $r --code $C --out /tmp/out; done
python3 section_vi_v4/post_freeze/shortfall_split_reservado.py --code $C --out /tmp/out
python3 section_vi_v4/post_freeze/tabla_v_reservado.py $R/reservado reservado $R/replica $R/magentic_reservado \
    /tmp/out/table_v --code $C
python3 section_vi_v4/post_freeze/e2_tests_exacto.py $R/reservado reservado --out /tmp/out/table_v_tests_exact.json
```

- `tabla_iv_reservado.py`: resolver operation at release A, B or C on the held-out banks (Table S2.1). Output
  `table_iv_{A,B,C}_resolvers.*`.
- `shortfall_split_reservado.py`: each resolver's median shortfall and reasoning shortfall (Results S2.5). Output
  `shortfall_split.*`.
- `tabla_v_reservado.py`: E2 summaries from the records (Results S2.6–S2.9). It also runs the frozen `e2_tests.py`, `h2_estimate.py` and
  `e2_replicate_report.py`. Output `table_v.*`, `table_v_tests.*` and `table_v_replicate.*`.
- `e2_tests_exacto.py`: the sign-flip tests of `e2_tests.py` in exact arithmetic (see `../results/heldout/NOTE_on_provenance.md`).
  Output `table_v_tests_exact.*`.

## `boundary_choice.py`

How the worked example's boundary was chosen, and why it is typical: the rule of Results S2 applied to the records of
one trajectory, and the typicality counts over S-dip and S-load (8 December 2026; the choice was made on 3 December by
the same rule, by hand).

```
for s in 9400 9425; do python3 section_vi_v4/post_freeze/boundary_choice.py \
    --records section_vi_v4/results/heldout/e2_records/reservado --seed $s --out /tmp/boundary_choice_S-dip_$s.json; done
```

The outputs are `results/heldout/boundary_choice_S-dip_{9400,9425}.{json,txt}`.

## `e1_ablation_reading.py`

The figures behind "How to read the ratios" in Results S2, and the initial transient per release (8 December 2026;
checked by hand on 7 December). It runs the frozen engine through the open gate, as `tabla_iv_reservado.py` does.

```
python3 section_vi_v4/post_freeze/e1_ablation_reading.py --code ../dca-freeze/section_vi_v4/scripts \
    --out /tmp/e1_ablation_reading.json
```

The output is `results/heldout/e1_ablation_reading.{json,txt}`.

## `e2_descriptive_extras.py`

Descriptive figures of Results S2, read from the records (8 December 2026; computed by hand on 1 December): where the
H2 contrast comes from, at the non-decisive boundaries of S-dip and S-load; the tokens and calls of the whole loop per
boundary with a decision due; the cases of invalid authority and of decisions that did not arrive; and the Magentic
points as each arm's record summarises them.

```
R=section_vi_v4/results/heldout/e2_records
python3 section_vi_v4/post_freeze/e2_descriptive_extras.py --records $R/reservado --magentic $R/magentic_reservado \
    --out /tmp/e2_descriptive_extras.json
```

The output is `results/heldout/e2_descriptive_extras.{json,txt}`.

## The independent replayer, run again at the tag

No new script: this runs the released `replay_families.py` and `replay_independent.mjs` at the tag (8 December
2026). They read development trajectories only.

The independent replayer first ran on 29 November at 20:02, before construction v2 of S-load (S1 section 17: the
load level drawn from 0.05–0.30 instead of 0.15–0.40; the final family is specified in S1.3). Its S-load records were therefore construction v1. The other
three families had the same values as at the tag; only the configuration hash recorded in each record differs.

At the tag, on the final construction:

```
D=/tmp/independent_replay
(cd ../dca-freeze/section_vi_v4/scripts && python3 replay_families.py export "$D" &&
 for c in "$D"/*__contract.json; do k=${c%__contract.json}
   node replay_independent.mjs "$c" "${k}__valid.jsonl" "${k}__js_valid.json"
   node replay_independent.mjs "$c" "${k}__faults.jsonl" "${k}__js_faults.json"; done &&
 python3 replay_families.py compare "$D")
```

The output is `results/independent_replay_at_tag.txt`. In it, "frozen" is release A and "provisional" is the
parameters of release C.

## `s2_10_listing.py`: Results S2.10 (added 23 December 2026)

Results S2.10 explains one choice in the decision object: "value", the decision-time experience, is verified when
cited but is not listed for every capability. It comes from one development trajectory, S-dip seed 1500 at release
C, run three times in the three arms before the freeze, and it supports no claim. Its records were added to the
repository on 23 December 2026, after the tag `dca-v2.3-reproducible` and before `dca-publication-reproducible`, in
`results/dev_e2_records_S-dip_1500/`:

- `paso3/`: step 3, without "value" in the object (30 November 2026);
- `humo/`: the first smoke test, with "value" listed for every capability (30 November 2026);
- `humo2/`: the second smoke test, with the final object (1 December 2026).

Each folder is replayed with the frozen re-verifier, and the script reads its output:

```
L=/tmp/s2_10_records                     # a copy: the re-verifier writes beside the records
for s in paso3 humo humo2; do mkdir -p $L/$s
  cp section_vi_v4/results/dev_e2_records_S-dip_1500/$s/* $L/$s/
  (cd ../dca-freeze/section_vi_v4/scripts && python3 e2_reverify_family.py $L/$s --step $s); done
python3 section_vi_v4/post_freeze/s2_10_listing.py --records $L --out /tmp/s2_10_listing.json
```

The output is `results/s2_10_listing.{json,txt}`. Every request of the 4,560 calls replays byte for byte, and the
decisions and verdicts are as recorded. Step 3 is reported with "value" verified by derivation, which is the rule of
the final object. Under the verifier as it ran on 30 November, DCA-AP had 181 grounds verified in step 3, not 183.
`results/e2_replicate_report_dev_paso3_humo2.txt` was written before that re-verification and still gives 181.

## The records

`results/heldout/e2_records/` holds every record of the held-out E2 run, as the run wrote them: `reservado/`,
`replica/` and `magentic_reservado/`. `results/heldout/e2_records_S-dip_9400/` and
`results/heldout/e2_records_S-dip_9425/` hold the same files for the two trajectories of the worked example. Their
SHA-256 values are those in `results/heldout/e2_records_manifest.json`.

The re-verifier writes `reverificado_reservado.{json,txt}` beside the records. Those two files are not part of the
repository.

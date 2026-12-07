# Scripts written after the freeze

These scripts were written after the held-out run of `dca-v2.3-freeze` (`dfa1d16`). They are not part of the
tagged commit. They run the tagged code from a separate checkout, and they only read records.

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

## The records

`results/heldout/e2_records_S-dip_9400/` and `results/heldout/e2_records_S-dip_9425/` hold the three arms' records of
held-out trajectories S-dip 9400 and S-dip 9425, as the run wrote them. Their SHA-256 values are those in
`results/heldout/e2_records_manifest.json`. The other trajectories' records are not in the repository.

The re-verifier writes `reverificado_reservado.{json,txt}` beside the records. Those two files are not part of the
repository.

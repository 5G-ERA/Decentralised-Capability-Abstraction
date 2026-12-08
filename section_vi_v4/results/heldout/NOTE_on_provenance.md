# Provenance of the held-out results

The held-out bank was run once, from the commit tagged `dca-v2.3-freeze` (`dfa1d16`), with the gate open, on
1 December 2026, times in CET:

- E1, with its outputs written between 14:28 and 14:32;
- E2, from 14:38, in four shards;
- the replicate and the Magentic points, ending at 21:41.

**From the frozen scripts at the tag.**

- `e1_families_{gate,ablations,utilisation,best_eval}_heldout.*`: `launch_heldout.py e1`.
- `table_v_tests.*`: `e2_tests.py`. `table_v_replicate.*`: `e2_replicate_report.py`. The H2 estimate
  (`h2_estimate.py`) is printed in `table_v.txt`.

**Computed after the run.** These come from the records and the engine at the tag, with no model call, by scripts
written after the freeze. They are in `post_freeze/` since 8 December 2026, with only their paths made arguments:

- `table_iv_{A,B,C}_resolvers.*`: `tabla_iv_reservado.py`;
- `shortfall_split.*`: `shortfall_split_reservado.py`;
- `table_v.*`: `tabla_v_reservado.py`, which also runs the three frozen E2 scripts above;
- `table_v_tests_exact.*`: `e2_tests_exacto.py`;
- `boundary_choice_S-dip_{9400,9425}.*` (8 December 2026): `post_freeze/boundary_choice.py`. How the boundaries of
  the worked example were chosen, and why they are typical; chosen by hand on 3 December by the same rule.
- `e1_ablation_reading.*` (8 December 2026): `post_freeze/e1_ablation_reading.py`. The overlaps and sets behind the
  reading of the ablation ratios in Results S2, and the initial transient per release; checked by hand on 7 December,
  now from a script.
- `e2_descriptive_extras.*` (8 December 2026): `post_freeze/e2_descriptive_extras.py`. Where the H2 contrast comes
  from, the tokens and calls of the whole loop, the cases of invalid authority and of decisions that did not arrive,
  and the Magentic points: figures of Results S2 computed by hand on 1 December, now from a script. It reads the
  records only.
- `grounds_sensitivity.*` (7 December 2026): `post_freeze/e2_grounds_sensitivity.py`. It gives the declared
  sensitivity measure of S1 section 3 (grounds restricted to observable facts), the error of the false citations by fact
  type, and, post hoc, grounds verified at a tolerance of 0.05. It replays every arm from the full records.

**E1, recomputed on 7 December 2026.** E1 was run again from a fresh clone of the tag, with no model call, and gave the
same results:

- `e1_families.py` in its four modes gives the eight `e1_families_*_heldout.*` files byte-identical;
- the two post-freeze scripts give `table_iv_{A,B,C}_resolvers.*` and `shortfall_split.*` identical, except for the
  recorded `script_sha256`, which changed only because the copy that ran was pointed at that clone.

**`table_v_tests_exact.*` and the frozen test.** The frozen `e2_tests.py` sums the $2^{20}$ sign patterns in floating
point. For grounds verified, the rounding error made it miss the observed pattern itself, and it printed p = 0. The
smallest possible value is $1/2^{20}$. The exact recomputation gives that value and changes no verdict. `e2_tests.py`
is left as frozen.

**The E2 records.** Together they take 238 MB, in 231 files.

- All of them are in `e2_records/` since 8 December 2026: `reservado/` (the 20 trajectories, three arms each),
  `replica/` (the replicate) and `magentic_reservado/` (the Magentic points). Each arm has its result file and the
  transport log of every model call.
- `e2_records_manifest.json` gives the SHA-256 of every record, as written by the run. Its note, written on 1 December,
  says the records are not in the repository; that was true until 8 December. Every file in `e2_records/` matches
  its hash.
- `e2_records_S-dip_9400/` and `e2_records_S-dip_9425/` hold the same files for those two trajectories, for the
  worked example.

**`boundary_S-dip_9400_t60.json`** is the interface example: one held-out boundary, in the three arms, replayed from
the released code by `post_freeze/boundary_record.py`. **`boundary_S-dip_9425_t49.json`** is the alternative given in
Results S2, where the adverse capability is the incumbent. The commands are in `post_freeze/README.md`.

**Reproducing all of it.** `post_freeze/reproduce_v2.3.sh` recomputes every file listed here, with no model call,
and compares each with the committed one. See `../../REPRODUCE_V2.3.md`.

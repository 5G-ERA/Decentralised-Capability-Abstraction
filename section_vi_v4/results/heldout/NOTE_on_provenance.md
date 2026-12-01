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
written outside this commit (in the authors' analysis folder, not yet in the repository):

- `table_iv_{A,B,C}_resolvers.*`: `tabla_iv_reservado.py`;
- `shortfall_split.*`: `shortfall_split_reservado.py`;
- `table_v.*`: `tabla_v_reservado.py`, which also runs the three frozen E2 scripts above;
- `table_v_tests_exact.*`: `e2_tests_exacto.py`.

**`table_v_tests_exact.*` and the frozen test.** The frozen `e2_tests.py` sums the $2^{20}$ sign patterns in floating
point. For grounds verified, the rounding error made it miss the observed pattern itself, and it printed p = 0. The
smallest possible value is $1/2^{20}$. The exact recomputation gives that value and changes no verdict. `e2_tests.py`
is left as frozen.

**The E2 records** (238 MB) are not in this repository. `e2_records_manifest.json` gives the SHA-256 of each of
them.

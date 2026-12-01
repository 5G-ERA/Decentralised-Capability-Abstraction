# legacy/

`mdr_table_v_committed_2026-07-29.json` and `.txt` are the fault table as committed up to
`f333c64` (sha256 `20045d6f5a1f6315…`): 1424 injected faults, 31 strata.

It does not reproduce from the committed code and configuration. It was generated before the
hover amplitude was fixed at 0.6 m (30 July 2026). Re-running `replay_mdr.py --rounds 2` with
`hover_amp = null` (legacy 1–2 m draw; configuration hash `f551e9299ef8a59b` under today's
code) reproduces its class counts (360 / 300 / 540 / 224 = 1424) but gives 32 strata, not 31;
that difference is unexplained. This file supports no claim.

The current table is `../mdr_table_v.json` (sha256 `0f618abd522f5048…`), regenerated on 29 November 2026
with `replay_mdr.py` at its defaults from `frozen_candidate_v1.json` (configuration hash
`4dd36c4427c85b3c`, hover amplitude 0.6 m): 18000/18000 valid records, 4921/4921 injected
faults (configuration 1260, evidence/support 1050, experience/impact 1890,
authority/transition 721), 12 strata.

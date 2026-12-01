# Note on a label in the held-out E1 outputs

Written 2026-12-01 14:32 CET, after the held-out E1 run from the tagged commit dca-v2.3-freeze (dfa1d16).

`e1_families_ablations_heldout.txt` heads each family with "N development trajectories". That word is fixed text
in `e1_families.ablations` of the frozen code, which was written for the development banks. The trajectories in
these files are the HELD-OUT banks read through `scenarios.heldout_bank` with the gate open: S-base 300
(seeds 9000-9299), S-dip 50 (9400-9449), S-load 50 (9350-9399), S-asym 50 (9300-9349). The frozen code is not
changed to fix the word; the numbers are unaffected.

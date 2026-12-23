#!/usr/bin/env bash
# Recompute every result of the DCA V2.3 evaluation that the repository records, from the records and the frozen
# code, with no model call and no network, and compare each output with the committed one.
#
#   bash section_vi_v4/post_freeze/reproduce_v2.3.sh [OUT_DIR]
#
# Run it from a clone of this repository. It adds a worktree of dca-v2.3-freeze beside the clone (../dca-freeze,
# or $FREEZE), because the held-out gate opens only in a clean checkout of that tag. Needs Python 3 (standard
# library only) and Node.js. About eight minutes on the authors' Mac (8 December 2026); E1 is the long part.
set -euo pipefail
REPO=$(git rev-parse --show-toplevel)
OUT=$(mkdir -p "${1:-/tmp/dca_v2.3_reproduction}" && cd "${1:-/tmp/dca_v2.3_reproduction}" && pwd)
FREEZE=${FREEZE:-$REPO/../dca-freeze}
[ -d "$FREEZE" ] || git -C "$REPO" worktree add "$FREEZE" dca-v2.3-freeze
C=$(cd "$FREEZE/section_vi_v4/scripts" && pwd)
H=$REPO/section_vi_v4/results/heldout
R=$H/e2_records
PF=$REPO/section_vi_v4/post_freeze
python3 -c "import sys; sys.path.insert(0, '$C'); import heldout_gate as g; assert g.is_open(), g.why_closed()"

echo "== E1, held-out (frozen script)"
(cd "$C" && for m in gate ablations utilisation best_eval; do python3 e1_families.py $m --held-out --out "$OUT" > /dev/null; done)

echo "== E1: the figures behind the reading of the ablation ratios, and the initial transient"
python3 "$PF/e1_ablation_reading.py" --code "$C" --out "$OUT/e1_ablation_reading.json" > /dev/null

echo "== Table IV at A, B and C, and the shortfall split"
for r in A B C; do python3 "$PF/tabla_iv_reservado.py" $r --code "$C" --out "$OUT" > /dev/null; done
python3 "$PF/shortfall_split_reservado.py" --code "$C" --out "$OUT" > /dev/null

echo "== Table V, with the frozen tests, the H2 estimate and the replicate; the exact tests"
python3 "$PF/tabla_v_reservado.py" "$R/reservado" reservado "$R/replica" "$R/magentic_reservado" "$OUT/table_v" \
    --code "$C" > /dev/null
python3 "$PF/e2_tests_exacto.py" "$R/reservado" reservado --out "$OUT/table_v_tests_exact.json" > /dev/null

echo "== Where the H2 contrast comes from, and the cost of the whole loop"
python3 "$PF/e2_descriptive_extras.py" --records "$R/reservado" --magentic "$R/magentic_reservado" --out "$OUT/e2_descriptive_extras.json" > /dev/null

echo "== Sensitivity of grounds to the verifier"
python3 "$PF/e2_grounds_sensitivity.py" --code "$C" --records "$R/reservado" \
    --out "$OUT/grounds_sensitivity.json" > /dev/null

echo "== Worked example at two held-out boundaries, and how they were chosen"
for s in 9400 9425; do python3 "$PF/boundary_choice.py" --records "$R/reservado" --seed $s \
    --out "$OUT/boundary_choice_S-dip_$s.json" > /dev/null; done
python3 "$PF/boundary_record.py" --code "$C" --records "$H/e2_records_S-dip_9400" --family S-dip --seed 9400 --t 60 \
    --out "$OUT/boundary_S-dip_9400_t60.json" > /dev/null
python3 "$PF/boundary_record.py" --code "$C" --records "$H/e2_records_S-dip_9425" --family S-dip --seed 9425 --t 49 \
    --out "$OUT/boundary_S-dip_9425_t49.json" > /dev/null

echo "== Independent replayer, development trajectories"
D=$OUT/independent_replay
(cd "$C" && python3 replay_families.py export "$D" > /dev/null &&
 for c in "$D"/*__contract.json; do k=${c%__contract.json}
   node replay_independent.mjs "$c" "${k}__valid.jsonl" "${k}__js_valid.json" > /dev/null
   node replay_independent.mjs "$c" "${k}__faults.jsonl" "${k}__js_faults.json" > /dev/null; done &&
 python3 replay_families.py compare "$D" > /dev/null)
cp "$D/comparison_families.txt" "$OUT/independent_replay_at_tag.txt"

echo "== S2.10, development: listing a derived quantity (S-dip 1500, three runs; added 23 December 2026)"
L=$OUT/s2_10_records
for s in paso3 humo humo2; do
  mkdir -p "$L/$s"
  cp "$REPO/section_vi_v4/results/dev_e2_records_S-dip_1500/$s"/resultado_* \
     "$REPO/section_vi_v4/results/dev_e2_records_S-dip_1500/$s"/transporte_* "$L/$s/"
  (cd "$C" && python3 e2_reverify_family.py "$L/$s" --step $s > /dev/null)
done
python3 "$PF/s2_10_listing.py" --records "$L" --out "$OUT/s2_10_listing.json" > /dev/null

echo "== Comparison with the committed results"
python3 "$PF/compare_reproduction.py" "$REPO/section_vi_v4/results" "$OUT"

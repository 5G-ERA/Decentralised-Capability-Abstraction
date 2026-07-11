#!/usr/bin/env bash
# Hovering clean secuencial: torre congelada (proceso unico), edge-A cadencia autonoma,
# heal SOLO client A por-run. Guardarrail 3-INVALID.
START=$1; TOTAL=$2
SCRATCH="/tmp/claude-1000/-home-ros/247f1b63-2559-4913-a21a-61e97bfa1cac/scratchpad"
BUS="http://192.168.1.148:8484/campaign"
DONE=0
while [ $DONE -lt $TOTAL ]; do
  S=$((START+DONE)); CNT=$((TOTAL-DONE)); [ $CNT -gt 4 ] && CNT=4
  bash $SCRATCH/run_batch_hovering.sh $S $CNT clean
  INV=$(tail -$CNT ~/dca/experiments/campaign_run_order.log | grep -c INVALID)
  if [ "$INV" -ge 3 ]; then
    curl -s -m 8 -H "Title: sim-pc" --data-raw "HOVERING PAUSADO: $INV INVALID en batch h$S — reviso" $BUS > /dev/null
    echo "HOV_ABORT batch $S"; exit 3
  fi
  DONE=$((DONE+CNT))
done
echo "HOVERING_ALL_DONE $START-$((START+TOTAL-1))"

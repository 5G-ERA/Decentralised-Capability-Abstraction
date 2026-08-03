#!/bin/bash
# thermal_watch.sh — vigilancia de estabilidad de la torre (LEEME_WINDOWS §5.5):
# ratecount2 a t+30min y t+60min de carga sostenida (T0_load=1783706250,
# conexión del client B). Solo MIDE y publica datos; el veredicto de "suelo
# estacionario" (±0.3 Hz) lo publica el Fable tras revisar.
set -euo pipefail
export MSYS_NO_PATHCONV=1
BUS="http://192.168.1.148:8484/campaign"
post() { curl -s -H "Title: edge-B" --data-raw "$1" "$BUS" >/dev/null; }
measure() { docker exec -e ROS_DOMAIN_ID=43 edge_b_topicrelay bash -c "source /opt/ros/humble/setup.bash && python3 /tmp/ratecount2.py"; }

T1=1783708050  # T0_load + 30 min
T2=1783709850  # T0_load + 60 min

now=$(date +%s); d=$((T1-now)); [ $d -gt 0 ] && sleep $d
R1=$(measure)
post "[torre] VIGILANCIA TERMICA t+30min (carga sostenida desde 1783706250, detector cpu): $R1 — referencia t+2min: emision 10.88 Hz. Dato automatico; veredicto tras t+60."
echo "T30: $R1"

now=$(date +%s); d=$((T2-now)); [ $d -gt 0 ] && sleep $d
R2=$(measure)
post "[torre] VIGILANCIA TERMICA t+60min: $R2 — dato automatico; el Fable revisa y publica veredicto de suelo estacionario."
echo "T60: $R2"
echo "WATCH DONE"

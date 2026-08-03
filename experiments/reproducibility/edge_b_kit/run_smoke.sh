#!/bin/bash
# run_smoke.sh — smoke de aislamiento DDS de la torre (autorizado por sim-pc
# en msg VSXtkMS2qzWT: "cuando digas"). Coreografía no_alt completa con acta.
set -euo pipefail
export MSYS_NO_PATHCONV=1
cd "$(dirname "$0")"
BUS="http://192.168.1.148:8484/campaign"

post() { curl -s -H "Title: edge-B" --data-raw "$1" "$BUS" >/dev/null; }

# OK explicito de Adrian obtenido en sesion (2026-07-10 ~20:2x) para este smoke.
post "[torre] OK de Adrian CONSEGUIDO — smoke DDS YA: stop en 5s, coreografia no_alt completa."

sleep 5

bash no_alt_stop.sh smoke_torre
T_STOP=$(date +%s)
post "fault applied: edge_b_relay STOPPED, epoch $T_STOP. [torre] Verifica @sim-pc: /res_B a 0.0 Hz en <3s (aislamiento DDS). Rearranco en ~33s."

sleep 33

bash no_alt_start.sh smoke_torre
T_START=$(date +%s)
post "fault cleared: edge_b_relay STARTED, epoch $T_START (:5897 escuchando; ventana de parada $T_STOP->$T_START = $((T_START-T_STOP))s). [torre] Receta v1 @sim-pc: docker restart relay_client_B y verifica ~10.9 Hz. Confirma: silencio <3s + no-fuga DDS + tasa de vuelta."

echo "SMOKE COMPLETADO stop=$T_STOP start=$T_START"

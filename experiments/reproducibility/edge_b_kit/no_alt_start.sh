#!/bin/bash
# no_alt_start.sh <run_id> — rearrancar el relay server DESPUES de "run N done".
# Tras arrancar: verificar puerto y pedir al sim PC confirmacion de /res_B ~10 Hz.
RUN=${1:?uso: no_alt_start.sh <run_id>}
docker start edge_b_relay >/dev/null
# Reactivar el auto-rebirth watcher (regla v4)
rm -f "$(dirname "$0")/NO_ALT_ACTIVE.flag"
sleep 3
# Port check via /dev/tcp: Git Bash (Windows) no trae nc
if (echo > /dev/tcp/localhost/5897) 2>/dev/null; then STATE="edge_b_relay arriba, :5897 escuchando"; else STATE="FALLO: :5897 no escucha"; fi
TS=$(date '+%Y-%m-%d %H:%M:%S %z')
echo "$TS | $RUN | no_alt START | $STATE" | tee -a "$(dirname "$0")/no_alt_log.txt"
# Receta no_alt v1 (smoke 2026-07-10): el client B NO reconecta solo
# (BadNamespaceError). Tras anunciar 'fault cleared', sim-pc debe hacer
# docker restart relay_client_B y verificar ~9 Hz antes de la siguiente run.
echo "RECORDATORIO: sim-pc debe restartear relay_client_B y verificar ~9 Hz"

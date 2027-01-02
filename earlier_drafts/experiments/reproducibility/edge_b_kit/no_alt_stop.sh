#!/bin/bash
# no_alt_stop.sh <run_id> — parar el relay server ANTES de que el robot empiece
# el crossing (orden del conductor: "run N starting, no_alt").
# Solo se para el relay server; detector y topic-relay siguen (el corte que ve
# el robot es la caida del bridge socket.io, como pide el protocolo).
RUN=${1:?uso: no_alt_stop.sh <run_id>}
# Flag para pausar el auto-rebirth watcher (regla v4): el relay DEBE quedar
# parado toda la run no_alt — sin esto el watcher lo resucitaría mid-run.
touch "$(dirname "$0")/NO_ALT_ACTIVE.flag"
docker stop edge_b_relay >/dev/null
TS=$(date '+%Y-%m-%d %H:%M:%S %z')
echo "$TS | $RUN | no_alt STOP | edge_b_relay parado" | tee -a "$(dirname "$0")/no_alt_log.txt"

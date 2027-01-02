#!/bin/bash
# auto_rebirth_watcher.sh — REGLA v4 (orden del conductor 2026-07-11 ~01:25):
# rebirth del relay B al detectar CUALQUIER disconnect de client en sus logs.
# Señal 100% local, cero dependencia del bus. PAUSADO mientras exista
# NO_ALT_ACTIVE.flag (el relay debe quedar parado toda la run no_alt).
# Cada rebirth queda en no_alt_log.txt (cuaderno de Adrián).
DIR="$(cd "$(dirname "$0")" && pwd)"
FLAG="$DIR/NO_ALT_ACTIVE.flag"
LOG="$DIR/no_alt_log.txt"
echo "watcher v4 armado $(date '+%F %T %z')"
while true; do
  # --since 0s: solo líneas nuevas (re-attach sin replay = sin restarts espurios)
  docker logs -f --since 0s edge_b_relay 2>&1 | grep --line-buffered "disconnected from /data namespace" | while read -r _; do
    if [ -f "$FLAG" ]; then
      echo "$(date '+%F %T %z') | auto_rebirth | disconnect detectado pero NO_ALT_ACTIVE: ignorado" >> "$LOG"
      continue
    fi
    docker restart edge_b_relay >/dev/null 2>&1
    echo "$(date '+%F %T %z') | auto_rebirth | disconnect de client -> relay renacido (regla v4)" >> "$LOG"
    sleep 12  # cooldown: drena líneas del proceso viejo
  done
  sleep 3  # re-attach tras caída del stream (restart propio o stop no_alt)
done

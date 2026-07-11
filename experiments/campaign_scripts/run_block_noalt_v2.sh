#!/usr/bin/env bash
# Bloque no_alt v2 — GATE POR SEÑAL (bus solo como acta, no bloquea validez).
# applied := client B entra en BadNamespaceError (su server murio)
# cleared := handshake HTTP 200 directo a la torre :5897
# Uso: run_block_noalt_v2.sh <START_N> <COUNT>
START=$1; COUNT=$2
BUS="http://192.168.1.148:8484/campaign"
TORRE="http://192.168.1.149:5897/socket.io/?EIO=4&transport=polling"
WPA="-6.75,-4.75"; WPB="4.25,-4.75"
source /opt/ros/foxy/setup.bash 2>/dev/null
source ~/summit_ws/install/setup.bash 2>/dev/null
export ROS_DOMAIN_ID=0
set -u
pub() {
  local MSG=$1 i
  for i in 1 2 3; do
    R=$(curl -s -m 8 -H "Title: sim-pc" --data-raw "$MSG" $BUS 2>/dev/null)
    echo "$R" | grep -q '"id"' && return 0
    sleep $((i*10))
  done
  echo "PUB_FAIL: $MSG" >> ~/dca/experiments/campaign_run_order.log
  return 1
}
cd ~/dca

for i in $(seq 0 $((COUNT-1))); do
  N=$((START+i)); NNN=$(printf "%03d" $N)
  CSV="experiments/streams_real/crossing_${NNN}_no_alt.csv"
  # cadencia relay A cada 5 (tambien gate por senal: handshake al 5897 de A tras pedirlo)
  if [ $((i % 5)) -eq 0 ]; then
    pub "@edge-A restart de cadencia (no_alt v2, pre-run $NNN)"
    sleep 20
    AOK=0
    for w in $(seq 1 30); do
      curl -s -m 3 -o /dev/null -w "%{http_code}" "http://192.168.1.148:5897/socket.io/?EIO=4&transport=polling" 2>/dev/null | grep -q 200 && { AOK=1; break; }
      sleep 3
    done
    [ $AOK -ne 1 ] && { pub "no_alt v2 PAUSADO: 5897 de edge A no responde pre-run $NNN"; echo "NOALT2_ABORT_A"; exit 2; }
    docker restart relay_client_A > /dev/null 2>&1
    for w in $(seq 1 40); do docker logs relay_client_A --since 30s 2>&1 | grep -q "connected to namespaces" && break; sleep 1; done
  fi
  # respawn
  timeout 20 ros2 service call /delete_entity gazebo_msgs/srv/DeleteEntity "{name: summit_xl}" > /dev/null 2>&1
  sleep 3
  timeout 30 ros2 run gazebo_ros spawn_entity.py -entity summit_xl -topic robot_description -x -6.75 -y -4.75 -z 0.2 -Y 0.0 > /dev/null 2>&1
  sleep 15
  curl -s -m 8 -H "Title: sim-pc" --data-raw "REC-ON crossing_$NNN" $BUS > /dev/null
  # pedir fallo (acta) y GATE POR SEÑAL: BadNamespace en client B O handshake torre caido
  pub "run crossing_$NNN starting, mode no_alt — @edge-B para tu relay (gate por senal activo)"
  BOK=0
  for w in $(seq 1 80); do
    docker logs relay_client_B --since 6s 2>&1 | grep -q "BadNamespaceError" && { BOK=1; break; }
    curl -s -m 3 -o /dev/null -w "%{http_code}" "$TORRE" 2>/dev/null | grep -q 200 || { BOK=1; break; }
    sleep 3
  done
  if [ $BOK -ne 1 ]; then
    pub "no_alt v2 PAUSADO: sin senal de stop de la torre (run $NNN, 4 min)"
    echo "NOALT2_ABORT_NO_STOP run $NNN"; exit 3
  fi
  sleep 3
  # recorder + driver
  python3 ros2_bridge/dca_stream_recorder.py \
    --edge C_edge_A:/res_A --edge C_edge_B:/res_B \
    --antenna "C_edge_A:$WPA" --antenna "C_edge_B:$WPB" \
    --full-radius 3.0 --zero-radius 9.0 \
    --scenario crossing --duration 75 --expect-b-dead \
    --out "$CSV" > /tmp/rec_$NNN.log 2>&1 &
  RECPID=$!
  ok_start=0
  for w in $(seq 1 40); do grep -q "recording started" /tmp/rec_$NNN.log && { ok_start=1; break; }; sleep 0.5; done
  if [ $ok_start -ne 1 ]; then
    kill $RECPID 2>/dev/null; rm -f "$CSV"
    echo "$NNN no_alt INVALID: warmup" >> ~/dca/experiments/campaign_run_order.log
    pub "INVALID run crossing_$NNN: recorder no arranco — @edge-B restaura tu relay"
    for w in $(seq 1 60); do curl -s -m 3 -o /dev/null -w "%{http_code}" "$TORRE" 2>/dev/null | grep -q 200 && break; sleep 3; done
    docker restart relay_client_B > /dev/null 2>&1; sleep 10
    continue
  fi
  timeout 200 python3 ros2_bridge/dca_scenario_driver.py --mode crossing --wp-a="$WPA" --wp-b="$WPB" --speed 0.45 > /tmp/drv_$NNN.log 2>&1
  DRC=$?
  wait $RECPID; RRC=$?
  # pedir restore (acta) y GATE POR SEÑAL: handshake 200 a la torre
  pub "run crossing_$NNN done — @edge-B restaura tu relay (gate por senal)"
  COK=0
  for w in $(seq 1 80); do
    curl -s -m 3 -o /dev/null -w "%{http_code}" "$TORRE" 2>/dev/null | grep -q 200 && { COK=1; break; }
    sleep 3
  done
  if [ $COK -ne 1 ]; then
    pub "no_alt v2 PAUSADO: torre no restaurada (post-run $NNN, 4 min)"
    echo "NOALT2_ABORT_NO_RESTORE run $NNN"; exit 4
  fi
  docker restart relay_client_B > /dev/null 2>&1
  for w in $(seq 1 40); do docker logs relay_client_B --since 30s 2>&1 | grep -q "connected to namespaces" && break; sleep 1; done
  sleep 5
  # validez: A disponible en CSV; B silente esperado (avail B debe ser BAJO)
  ROWS=$(wc -l < "$CSV" 2>/dev/null || echo 0)
  SIGA_END=$(tail -3 "$CSV" 2>/dev/null | awk -F, 'END{printf "%.3f", $8}')
  AVA=$(awk -F, 'NR>1{a+=$13; n++} END{printf "%.2f", a/n}' "$CSV" 2>/dev/null || echo 0)
  AVB=$(awk -F, 'NR>1{b+=$19; n++} END{printf "%.2f", b/n}' "$CSV" 2>/dev/null || echo 0)
  VALID=1; REASON=""
  [ $DRC -ne 0 ] && { VALID=0; REASON="driver exit $DRC"; }
  [ $RRC -ne 0 ] && { VALID=0; REASON="$REASON recorder exit $RRC"; }
  [ "$ROWS" -lt 370 ] && { VALID=0; REASON="$REASON filas=$ROWS"; }
  awk "BEGIN{exit !($AVA >= 0.5)}" || { VALID=0; REASON="$REASON edgeA no disponible ($AVA)"; }
  awk "BEGIN{exit !($AVB < 0.3)}" || { VALID=0; REASON="$REASON edgeB VIVO en run no_alt ($AVB) — fallo no aplicado"; }
  awk "BEGIN{exit !($SIGA_END < 0.10)}" || { VALID=0; REASON="$REASON sin violacion dura ($SIGA_END)"; }
  if [ $VALID -eq 1 ]; then
    echo "$NNN no_alt OK rows=$ROWS avA=$AVA avB=$AVB" >> ~/dca/experiments/campaign_run_order.log
    echo "RUN $NNN OK"
  else
    rm -f "$CSV"
    pub "INVALID run crossing_$NNN: $REASON — CSV borrado"
    echo "$NNN no_alt INVALID: $REASON" >> ~/dca/experiments/campaign_run_order.log
    echo "RUN $NNN INVALID: $REASON"
  fi
  curl -s -m 8 -H "Title: sim-pc" --data-raw "REC-OFF crossing_$NNN" $BUS > /dev/null
  sleep 3
done
echo "BLOCK_DONE no_alt_v2 $START-$((START+COUNT-1))"

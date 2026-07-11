#!/usr/bin/env bash
# Ejecutor de batch de runs CROSSING para la campaña DCA (Fase 2).
# Uso: run_batch_crossing.sh <START_N> <COUNT> <MODE>
# MODE: clean | no_alt | degraded  (los fallos los coordina/aplica el conductor FUERA de este script para no_alt; degraded aplica tc aquí)
START=$1; COUNT=$2; MODE=$3
BUS="http://192.168.1.148:8484/campaign"
WPA="-6.75,-4.75"; WPB="4.25,-4.75"
IFACE="enx00e04c3609c6"; IPB="192.168.1.149"
source /opt/ros/foxy/setup.bash 2>/dev/null
source ~/summit_ws/install/setup.bash 2>/dev/null
export ROS_DOMAIN_ID=0
set -u

pub() { # mensaje critico con verificacion y reintento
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
mkdir -p experiments/streams_real

for i in $(seq 0 $((COUNT-1))); do
  N=$((START+i)); NNN=$(printf "%03d" $N)
  CSV="experiments/streams_real/crossing_${NNN}_${MODE}.csv"
  # 1. reposicionar (NO grabado)
  ros2 service call /delete_entity gazebo_msgs/srv/DeleteEntity "{name: summit_xl}" > /dev/null 2>&1
  sleep 3
  ros2 run gazebo_ros spawn_entity.py -entity summit_xl -topic robot_description -x -6.75 -y -4.75 -z 0.2 -Y 0.0 > /dev/null 2>&1
  sleep 15
  curl -s -m 8 -H "Title: sim-pc" --data-raw "REC-ON crossing_$NNN" $BUS > /dev/null
  # 2. fallo si degraded (tc hacia IP_B)
  if [ "$MODE" = "degraded" ]; then
    sudo -n tc qdisc add dev $IFACE root handle 1: prio bands 4 priomap 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
    sudo -n tc qdisc add dev $IFACE parent 1:4 handle 40: netem delay 250ms 50ms loss 15%
    sudo -n tc filter add dev $IFACE parent 1: protocol ip prio 1 u32 match ip dst $IPB/32 flowid 1:4
    pub "fault applied: tc degraded hacia $IPB (run crossing_$NNN)"
  fi
  # 3. recorder PRIMERO
  EXTRA=""
  [ "$MODE" = "no_alt" ] && EXTRA="--expect-b-dead" || true
  python3 ros2_bridge/dca_stream_recorder.py \
    --edge C_edge_A:/res_A --edge C_edge_B:/res_B \
    --antenna "C_edge_A:$WPA" --antenna "C_edge_B:$WPB" \
    --full-radius 3.0 --zero-radius 9.0 \
    --scenario crossing --duration 75 \
    --out "$CSV" > /tmp/rec_$NNN.log 2>&1 &
  RECPID=$!
  ok_start=0
  for w in $(seq 1 40); do
    grep -q "recording started" /tmp/rec_$NNN.log && { ok_start=1; break; }
    sleep 0.5
  done
  if [ $ok_start -ne 1 ]; then
    kill $RECPID 2>/dev/null; rm -f "$CSV"
    pub "INVALID run crossing_$NNN: recorder no arranco (warmup)"
    echo "$NNN INVALID warmup" >> ~/dca/experiments/campaign_run_order.log
    [ "$MODE" = "degraded" ] && sudo -n tc qdisc del dev $IFACE root 2>/dev/null
    continue
  fi
  # 4. driver
  timeout 200 python3 ros2_bridge/dca_scenario_driver.py --mode crossing --wp-a="$WPA" --wp-b="$WPB" --speed 0.45 > /tmp/drv_$NNN.log 2>&1
  DRC=$?
  wait $RECPID; RRC=$?
  # 5. limpiar fallo
  if [ "$MODE" = "degraded" ]; then
    sudo -n tc qdisc del dev $IFACE root 2>/dev/null
    MARKV3=$(date +%s)
    pub "fault cleared: tc limpio (run crossing_$NNN) — @edge-B relay fresh (v3)"
    FRESH=0
    for w in $(seq 1 40); do
      curl -s "$BUS/json?poll=1&since=$MARKV3" 2>/dev/null | grep -q '"title":"edge-B".*relay B fresh' && { FRESH=1; break; }
      sleep 3
    done
    [ $FRESH -ne 1 ] && sleep 30  # fallback temporal: dar tiempo sobrado al rebirth aunque el post se pierda
    for w in $(seq 1 30); do
      curl -s -m 3 -o /dev/null -w "%{http_code}" "http://192.168.1.149:5897/socket.io/?EIO=4&transport=polling" 2>/dev/null | grep -q 200 && break
      sleep 3
    done
    docker restart relay_client_B > /dev/null 2>&1
    for w in $(seq 1 40); do docker logs relay_client_B --since 30s 2>&1 | grep -q "connected to namespaces" && break; sleep 1; done
    sleep 5
  fi
  # 6. validez
  ROWS=$(wc -l < "$CSV" 2>/dev/null || echo 0)
  SIGA_END=$(tail -3 "$CSV" 2>/dev/null | awk -F, 'END{printf "%.3f", $8}')
  CLIENTS=$(docker ps --format '{{.Names}}' | grep -c relay_client)
  VALID=1; REASON=""
  [ $DRC -ne 0 ] && { VALID=0; REASON="driver exit $DRC (stall?)"; }
  [ $RRC -ne 0 ] && { VALID=0; REASON="$REASON recorder exit $RRC"; }
  [ "$ROWS" -lt 370 ] && { VALID=0; REASON="$REASON filas=$ROWS"; }
  [ "$CLIENTS" -lt 2 ] && { VALID=0; REASON="$REASON client caido"; }
  AVA=$(awk -F, 'NR>1{a+=$13; n++} END{printf "%.2f", a/n}' "$CSV" 2>/dev/null || echo 0)
  AVB=$(awk -F, 'NR>1{b+=$19; n++} END{printf "%.2f", b/n}' "$CSV" 2>/dev/null || echo 0)
  AVB0=$(awk -F, 'NR>1 && NR<=11{b+=$19; n++} END{printf "%.2f", b/n}' "$CSV" 2>/dev/null || echo 0)
  awk "BEGIN{exit !($AVA >= 0.5)}" || { VALID=0; REASON="$REASON edgeA no disponible (avail=$AVA)"; }
  if [ "$MODE" = "clean" ]; then
    awk "BEGIN{exit !($AVB >= 0.5)}" || { VALID=0; REASON="$REASON edgeB no disponible (avail=$AVB)"; }
  else # degraded: B sano al arrancar; el colapso in-run es dinamica real del stack bajo el fallo
    awk "BEGIN{exit !($AVB0 >= 0.5)}" || { VALID=0; REASON="$REASON edgeB muerto al inicio (avB0=$AVB0)"; }
    awk "BEGIN{exit !($AVB >= 0.05)}" || { VALID=0; REASON="$REASON edgeB sin vida en todo el run (avail=$AVB)"; }
  fi
  awk "BEGIN{exit !($SIGA_END < 0.10)}" || { VALID=0; REASON="$REASON sin violacion dura (sigA_fin=$SIGA_END)"; }
  if [ $VALID -eq 1 ]; then
    echo "$NNN $MODE OK rows=$ROWS" >> ~/dca/experiments/campaign_run_order.log
    echo "RUN $NNN OK"
  else
    rm -f "$CSV"
    pub "INVALID run crossing_$NNN: $REASON — CSV borrado, se regraba"
    echo "$NNN $MODE INVALID: $REASON" >> ~/dca/experiments/campaign_run_order.log
    echo "RUN $NNN INVALID: $REASON"
  fi
  curl -s -m 8 -H "Title: sim-pc" --data-raw "REC-OFF crossing_$NNN" $BUS > /dev/null
  # hueco de cadencia cada 3 runs: dejar renacer a edge-A y refrescar client A
  if [ $(( (i+1) % 3 )) -eq 0 ]; then
    MARKC=$(date +%s)
    sleep 45
    if curl -s "$BUS/json?poll=1&since=$MARKC" 2>/dev/null | grep -q '"title":"edge-A".*relay A up'; then
      docker restart relay_client_A > /dev/null 2>&1
      for w in $(seq 1 40); do docker logs relay_client_A --since 30s 2>&1 | grep -q "connected to namespaces" && break; sleep 1; done
      sleep 3
    fi
  fi
  sleep 3
done
echo "BATCH_DONE $START-$((START+COUNT-1)) $MODE"

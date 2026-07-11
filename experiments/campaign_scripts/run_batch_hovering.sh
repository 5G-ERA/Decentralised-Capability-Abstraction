#!/usr/bin/env bash
# Ejecutor de batch de runs HOVERING para la campaña DCA (Fase 2).
# Uso: run_batch_hovering.sh <START_N> <COUNT> <MODE>   MODE: clean | jitter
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
  CSV="experiments/streams_real/hovering_${NNN}_${MODE}.csv"
  # HEAL SOLO CLIENT A: la cadencia autonoma de edge-A (8min, por el bug mp.Queue
  # que dca1 NO arregla) mata client A entre runs. Curarlo NO toca B/torre = sin livelock.
  if [ "$(docker ps -q -f name=relay_client_A | wc -l)" -eq 0 ] || docker logs relay_client_A --since 30s 2>&1 | grep -q "BadNamespaceError"; then
    docker restart relay_client_A > /dev/null 2>&1
    for w in $(seq 1 40); do docker logs relay_client_A --since 30s 2>&1 | grep -q "connected to namespaces" && break; sleep 1; done
    sleep 3
  fi
  # 1. respawn directo en el punto medio (regla validada: no encadenar sin reposicionar)
  timeout 20 ros2 service call /delete_entity gazebo_msgs/srv/DeleteEntity "{name: summit_xl}" > /dev/null 2>&1
  sleep 3
  timeout 30 ros2 run gazebo_ros spawn_entity.py -entity summit_xl -topic robot_description -x -1.25 -y -4.75 -z 0.2 -Y 0.0 > /dev/null 2>&1
  sleep 15
  curl -s -m 8 -H "Title: sim-pc" --data-raw "REC-ON hovering_$NNN" $BUS > /dev/null
  # 2. fallo si jitter
  if [ "$MODE" = "jitter" ]; then
    sudo -n tc qdisc add dev $IFACE root handle 1: prio bands 4 priomap 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
    sudo -n tc qdisc add dev $IFACE parent 1:4 handle 40: netem delay 120ms 80ms
    sudo -n tc filter add dev $IFACE parent 1: protocol ip prio 1 u32 match ip dst $IPB/32 flowid 1:4
    pub "fault applied: tc jitter hacia $IPB (run hovering_$NNN)"
  fi
  # 3. DRIVER primero (hovering); esperar 'hovering' en su log
  timeout 200 python3 ros2_bridge/dca_scenario_driver.py --mode hovering \
    --wp-a="$WPA" --wp-b="$WPB" --hover-amplitude 0.8 --hover-period 6.0 --duration 60 > /tmp/hdrv_$NNN.log 2>&1 &
  DRVPID=$!
  ok_hover=0
  for w in $(seq 1 60); do
    grep -q "hovering" /tmp/hdrv_$NNN.log && { ok_hover=1; break; }
    kill -0 $DRVPID 2>/dev/null || break
    sleep 0.5
  done
  if [ $ok_hover -ne 1 ]; then
    kill $DRVPID 2>/dev/null; wait $DRVPID 2>/dev/null
    pub "INVALID run hovering_$NNN: driver no llego a hovering"
    echo "h$NNN $MODE INVALID: no-hover" >> ~/dca/experiments/campaign_run_order.log
    [ "$MODE" = "jitter" ] && sudo -n tc qdisc del dev $IFACE root 2>/dev/null
    continue
  fi
  # 4. recorder 40s con hover window [10,20]
  python3 ros2_bridge/dca_stream_recorder.py \
    --edge C_edge_A:/res_A --edge C_edge_B:/res_B \
    --antenna "C_edge_A:$WPA" --antenna "C_edge_B:$WPB" \
    --full-radius 3.0 --zero-radius 9.0 \
    --scenario hovering --duration 40 --hover-window 10 20 \
    --out "$CSV" > /tmp/hrec_$NNN.log 2>&1
  RRC=$?
  wait $DRVPID; DRC=$?
  # 5. limpiar fallo
  if [ "$MODE" = "jitter" ]; then
    sudo -n tc qdisc del dev $IFACE root 2>/dev/null
    pub "fault cleared: tc limpio (run hovering_$NNN)"
    docker restart relay_client_B > /dev/null 2>&1
    for w in $(seq 1 40); do docker logs relay_client_B --since 30s 2>&1 | grep -q "connected to namespaces" && break; sleep 1; done
    sleep 5
  fi
  # 6. validez
  ROWS=$(wc -l < "$CSV" 2>/dev/null || echo 0)
  CLIENTS=$(docker ps --format '{{.Names}}' | grep -c relay_client)
  VALID=1; REASON=""
  [ $DRC -ne 0 ] && { VALID=0; REASON="driver exit $DRC"; }
  [ $RRC -ne 0 ] && { VALID=0; REASON="$REASON recorder exit $RRC"; }
  [ "$ROWS" -lt 195 ] && { VALID=0; REASON="$REASON filas=$ROWS"; }
  [ "$CLIENTS" -lt 2 ] && { VALID=0; REASON="$REASON client caido"; }
  AVA=$(awk -F, 'NR>1{a+=$13; n++} END{printf "%.2f", a/n}' "$CSV" 2>/dev/null || echo 0)
  AVB=$(awk -F, 'NR>1{b+=$19; n++} END{printf "%.2f", b/n}' "$CSV" 2>/dev/null || echo 0)
  AVB0=$(awk -F, 'NR>1 && NR<=11{b+=$19; n++} END{printf "%.2f", b/n}' "$CSV" 2>/dev/null || echo 0)
  awk "BEGIN{exit !($AVA >= 0.5)}" || { VALID=0; REASON="$REASON edgeA no disponible (avail=$AVA)"; }
  if [ "$MODE" = "clean" ]; then
    awk "BEGIN{exit !($AVB >= 0.5)}" || { VALID=0; REASON="$REASON edgeB no disponible (avail=$AVB)"; }
  else
    awk "BEGIN{exit !($AVB0 >= 0.5)}" || { VALID=0; REASON="$REASON edgeB muerto al inicio (avB0=$AVB0)"; }
    awk "BEGIN{exit !($AVB >= 0.05)}" || { VALID=0; REASON="$REASON edgeB sin vida en todo el run (avail=$AVB)"; }
  fi
  if [ $VALID -eq 1 ]; then
    echo "h$NNN $MODE OK rows=$ROWS" >> ~/dca/experiments/campaign_run_order.log
    echo "RUN h$NNN OK"
  else
    rm -f "$CSV"
    pub "INVALID run hovering_$NNN: $REASON — CSV borrado"
    echo "h$NNN $MODE INVALID: $REASON" >> ~/dca/experiments/campaign_run_order.log
    echo "RUN h$NNN INVALID: $REASON"
  fi
  curl -s -m 8 -H "Title: sim-pc" --data-raw "REC-OFF hovering_$NNN" $BUS > /dev/null
  sleep 3
done
echo "BATCH_DONE hovering $START-$((START+COUNT-1)) $MODE"

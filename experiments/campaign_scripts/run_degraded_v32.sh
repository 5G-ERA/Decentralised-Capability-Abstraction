#!/usr/bin/env bash
# Degraded v3.2 — orden race-free: client-stop PRIMERO, rebirth después, start al final.
# Bus a baja frecuencia (polls 15s); señal directa (handshake) como respaldo.
# Uso: run_degraded_v32.sh <START_N> <COUNT>
START=$1; COUNT=$2
BUS="http://192.168.1.148:8484/campaign"
TORRE="http://192.168.1.149:5897/socket.io/?EIO=4&transport=polling"
WPA="-6.75,-4.75"; WPB="4.25,-4.75"
IFACE="enx00e04c3609c6"; IPB="192.168.1.149"
source /opt/ros/foxy/setup.bash 2>/dev/null
source ~/summit_ws/install/setup.bash 2>/dev/null
export ROS_DOMAIN_ID=0
set -u
pub() {
  local MSG=$1 i
  for i in 1 2 3; do
    R=$(curl -s -m 8 -H "Title: sim-pc" --data-raw "$MSG" $BUS 2>/dev/null)
    echo "$R" | grep -q '"id"' && return 0
    sleep $((i*20))
  done
  echo "PUB_FAIL: $MSG" >> ~/dca/experiments/campaign_run_order.log
  return 1
}
cd ~/dca
FAILS=0

for i in $(seq 0 $((COUNT-1))); do
  N=$((START+i)); NNN=$(printf "%03d" $N)
  CSV="experiments/streams_real/crossing_${NNN}_degraded.csv"
  # hueco de cadencia A cada 3 runs
  if [ $(( i % 3 )) -eq 0 ] && [ $i -gt 0 ]; then
    MARKC=$(date +%s); sleep 50
    if curl -s "$BUS/json?poll=1&since=$MARKC" 2>/dev/null | grep -q '"title":"edge-A".*relay A up'; then
      docker restart relay_client_A > /dev/null 2>&1
      for w in $(seq 1 40); do docker logs relay_client_A --since 30s 2>&1 | grep -q "connected to namespaces" && break; sleep 1; done
    fi
  fi
  # GUARDIA DE VIDA pre-run: autocurar clients muertos por rebirths de cadencia
  for CL in relay_client_A relay_client_B; do
    if [ "$(docker ps -q -f name=$CL | wc -l)" -eq 0 ] || docker logs $CL --since 25s 2>&1 | grep -q "BadNamespaceError"; then
      docker restart $CL > /dev/null 2>&1
      for w in $(seq 1 40); do docker logs $CL --since 30s 2>&1 | grep -q "connected to namespaces" && break; sleep 1; done
      sleep 3
    fi
  done
  # respawn
  timeout 20 ros2 service call /delete_entity gazebo_msgs/srv/DeleteEntity "{name: summit_xl}" > /dev/null 2>&1
  sleep 3
  timeout 30 ros2 run gazebo_ros spawn_entity.py -entity summit_xl -topic robot_description -x -6.75 -y -4.75 -z 0.2 -Y 0.0 > /dev/null 2>&1
  sleep 15
  # SALUD DE B PRE-RUN: en degraded, B DEBE estar sano al inicio (el fallo lo aplica
  # el tc DESPUES). Si res_B no fluye, reiniciar client B y esperar (hasta 3 intentos).
  for attempt in 1 2 3; do
    BHZ=$(bash -c 'source /opt/ros/foxy/setup.bash 2>/dev/null; export ROS_DOMAIN_ID=0; timeout 8 python3 -c "
import rclpy,time
from rclpy.node import Node
from std_msgs.msg import String
rclpy.init(); n=Node(\"bh\"); c=[0]
n.create_subscription(String,\"/res_B\",lambda m:c.__setitem__(0,c[0]+1),50)
t=time.time()
while time.time()-t<6: rclpy.spin_once(n,timeout_sec=0.05)
print(int(c[0]/6))
"')
    [ "${BHZ:-0}" -ge 5 ] && break
    docker restart relay_client_B > /dev/null 2>&1
    for w in $(seq 1 40); do docker logs relay_client_B --since 30s 2>&1 | grep -q "connected to namespaces" && break; sleep 1; done
    sleep 5
  done
  curl -s -m 8 -H "Title: sim-pc" --data-raw "REC-ON crossing_$NNN (B pre-run ${BHZ:-0}Hz)" $BUS > /dev/null
  # tc degraded + run
  sudo -n tc qdisc add dev $IFACE root handle 1: prio bands 4 priomap 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
  sudo -n tc qdisc add dev $IFACE parent 1:4 handle 40: netem delay 250ms 50ms loss 15%
  sudo -n tc filter add dev $IFACE parent 1: protocol ip prio 1 u32 match ip dst $IPB/32 flowid 1:4
  python3 ros2_bridge/dca_stream_recorder.py \
    --edge C_edge_A:/res_A --edge C_edge_B:/res_B \
    --antenna "C_edge_A:$WPA" --antenna "C_edge_B:$WPB" \
    --full-radius 3.0 --zero-radius 9.0 \
    --scenario crossing --duration 75 \
    --out "$CSV" > /tmp/rec_$NNN.log 2>&1 &
  RECPID=$!
  ok_start=0
  for w in $(seq 1 40); do grep -q "recording started" /tmp/rec_$NNN.log && { ok_start=1; break; }; sleep 0.5; done
  if [ $ok_start -eq 1 ]; then
    timeout 200 python3 ros2_bridge/dca_scenario_driver.py --mode crossing --wp-a="$WPA" --wp-b="$WPB" --speed 0.45 > /tmp/drv_$NNN.log 2>&1
    DRC=$?
    wait $RECPID; RRC=$?
  else
    kill $RECPID 2>/dev/null; DRC=99; RRC=99
  fi
  sudo -n tc qdisc del dev $IFACE root 2>/dev/null
  # === v3.2: client-stop PRIMERO, rebirth después, start al final ===
  docker stop relay_client_B > /dev/null 2>&1
  pub "client B stopped (v3.2 run crossing_$NNN) — @edge-B renace"
  MARKF=$(date +%s); FRESH=0
  for w in $(seq 1 16); do
    curl -s "$BUS/json?poll=1&since=$MARKF" 2>/dev/null | grep -q '"title":"edge-B".*relay B fresh' && { FRESH=1; break; }
    sleep 15
  done
  [ $FRESH -ne 1 ] && sleep 30
  for w in $(seq 1 20); do
    curl -s -m 3 -o /dev/null -w "%{http_code}" "$TORRE" 2>/dev/null | grep -q 200 && break
    sleep 10
  done
  docker start relay_client_B > /dev/null 2>&1
  for w in $(seq 1 40); do docker logs relay_client_B --since 30s 2>&1 | grep -q "connected to namespaces" && break; sleep 1; done
  sleep 5
  # validez
  ROWS=$(wc -l < "$CSV" 2>/dev/null || echo 0)
  SIGA_END=$(tail -3 "$CSV" 2>/dev/null | awk -F, 'END{printf "%.3f", $8}')
  AVA=$(awk -F, 'NR>1{a+=$13; n++} END{printf "%.2f", a/n}' "$CSV" 2>/dev/null || echo 0)
  AVB=$(awk -F, 'NR>1{b+=$19; n++} END{printf "%.2f", b/n}' "$CSV" 2>/dev/null || echo 0)
  AVB0=$(awk -F, 'NR>1 && NR<=11{b+=$19; n++} END{printf "%.2f", b/n}' "$CSV" 2>/dev/null || echo 0)
  VALID=1; REASON=""
  [ $DRC -ne 0 ] && { VALID=0; REASON="driver exit $DRC"; }
  [ $RRC -ne 0 ] && { VALID=0; REASON="$REASON recorder exit $RRC"; }
  [ "$ROWS" -lt 370 ] && { VALID=0; REASON="$REASON filas=$ROWS"; }
  awk "BEGIN{exit !($AVA >= 0.5)}" || { VALID=0; REASON="$REASON A no sano ($AVA)"; }
  awk "BEGIN{exit !($AVB0 >= 0.5)}" || { VALID=0; REASON="$REASON B muerto al inicio ($AVB0)"; }
  awk "BEGIN{exit !($AVB >= 0.05)}" || { VALID=0; REASON="$REASON B sin vida ($AVB)"; }
  awk "BEGIN{exit !($SIGA_END < 0.10)}" || { VALID=0; REASON="$REASON sin violacion dura ($SIGA_END)"; }
  if [ $VALID -eq 1 ]; then
    echo "$NNN degraded OK rows=$ROWS avA=$AVA avB=$AVB" >> ~/dca/experiments/campaign_run_order.log
    echo "RUN $NNN OK"; FAILS=0
  else
    rm -f "$CSV"
    echo "$NNN degraded INVALID: $REASON" >> ~/dca/experiments/campaign_run_order.log
    echo "RUN $NNN INVALID: $REASON"
    FAILS=$((FAILS+1))
    if [ $FAILS -ge 2 ]; then
      pub "DEGRADED v3.2: 2 INVALID seguidos, pauso el bloque para diagnostico (dca2 activo, no es la carrera)"
      echo "V32_ABORT_FALLBACK"; exit 5
    fi
  fi
  curl -s -m 8 -H "Title: sim-pc" --data-raw "REC-OFF crossing_$NNN" $BUS > /dev/null
  sleep 3
done
echo "BLOCK_DONE degraded_v32 $START-$((START+COUNT-1))"

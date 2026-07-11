#!/usr/bin/env bash
# no_alt v3 — la torre PARA su relay entero durante cada run (B muerto = el punto).
# A es la referencia sana. Coordinacion por bus + gate de señal (res_B silente / handshake).
# Defensas endurecidas: heal recrea clients (sin --rm), verificacion de A sano.
# Uso: run_noalt_v3.sh <START_N> <COUNT>
START=$1; COUNT=$2
BUS="http://192.168.1.148:8484/campaign"
TORRE="http://192.168.1.149:5897/socket.io/?EIO=4&transport=polling"
WPA="-6.75,-4.75"; WPB="4.25,-4.75"
source /opt/ros/foxy/setup.bash 2>/dev/null
source ~/summit_ws/install/setup.bash 2>/dev/null
export ROS_DOMAIN_ID=0
set -u
pub() { for r in 1 2 3; do curl -s -m 8 -H "Title: sim-pc" --data-raw "$1" $BUS 2>/dev/null | grep -q '"id"' && return 0; sleep $((r*15)); done; echo "PUB_FAIL: $1" >> ~/dca/experiments/campaign_run_order.log; }
recreate_client() {
  docker rm -f $1 > /dev/null 2>&1
  docker run -d --net host --ipc host --name $1 -e ROS_DOMAIN_ID=0 \
    -e NETAPP_ADDRESS=http://$2:5897 -e USE_MIDDLEWARE=false -e USE_SIM_TIME=true \
    -e WAIT_UNTIL_AVAILABLE=true -e WAIT_UNTIL_AVAILABLE_TO=600 \
    -e TOPICS_TO_SERVER='[{"name":"/image_raw","type":"sensor_msgs/msg/Image","compression":"jpeg"}]' \
    -e TOPICS_FROM_SERVER="[{\"name\":\"$3\",\"type\":\"std_msgs/msg/String\"}]" \
    but5gera/ros2_relay_client:1.4.0 > /dev/null 2>&1
  for w in $(seq 1 40); do docker logs $1 --since 30s 2>&1 | grep -q "connected to namespaces" && break; sleep 1; done
  sleep 3
}
heal_A() {
  if [ "$(docker ps -q -f name=relay_client_A | wc -l)" -eq 0 ]; then recreate_client relay_client_A 192.168.1.148 /res_A
  elif docker logs relay_client_A --since 25s 2>&1 | grep -q "BadNamespaceError"; then
    docker restart relay_client_A > /dev/null 2>&1
    for w in $(seq 1 40); do docker logs relay_client_A --since 30s 2>&1 | grep -q "connected to namespaces" && break; sleep 1; done; sleep 3
  fi
}
res_hz() { bash -c "source /opt/ros/foxy/setup.bash 2>/dev/null; export ROS_DOMAIN_ID=0; timeout 8 python3 -c \"
import rclpy,time
from rclpy.node import Node
from std_msgs.msg import String
rclpy.init(); n=Node('h'); c=[0]
n.create_subscription(String,'$1',lambda m:c.__setitem__(0,c[0]+1),50)
t=time.time()
while time.time()-t<6: rclpy.spin_once(n,timeout_sec=0.05)
print(int(c[0]/6))\""; }
handshake_up() { curl -s -m 3 -o /dev/null -w "%{http_code}" "$TORRE" 2>/dev/null | grep -q 200; }
cd ~/dca

for i in $(seq 0 $((COUNT-1))); do
  N=$((START+i)); NNN=$(printf "%03d" $N)
  CSV="experiments/streams_real/crossing_${NNN}_no_alt.csv"
  # A sano (referencia)
  heal_A
  for a in 1 2 3; do AHZ=$(res_hz /res_A); [ "${AHZ:-0}" -ge 5 ] && break; docker restart relay_client_A > /dev/null 2>&1; for w in $(seq 1 40); do docker logs relay_client_A --since 30s 2>&1 | grep -q "connected to namespaces" && break; sleep 1; done; sleep 5; done
  # respawn
  timeout 20 ros2 service call /delete_entity gazebo_msgs/srv/DeleteEntity "{name: summit_xl}" > /dev/null 2>&1
  sleep 3
  timeout 30 ros2 run gazebo_ros spawn_entity.py -entity summit_xl -topic robot_description -x -6.75 -y -4.75 -z 0.2 -Y 0.0 > /dev/null 2>&1
  sleep 15
  # pedir a la torre que PARE su relay + gate de señal (res_B silente)
  pub "REC-ON crossing_$NNN no_alt (A=${AHZ:-?}) — @edge-B PARA tu relay entero para toda la run"
  BDEAD=0
  for w in $(seq 1 40); do
    BHZ=$(res_hz /res_B); [ "${BHZ:-1}" -eq 0 ] && { BDEAD=1; break; }
    handshake_up || { BDEAD=1; break; }
    sleep 3
  done
  if [ $BDEAD -ne 1 ]; then
    pub "INVALID no_alt crossing_$NNN: la torre no paro (B sigue vivo) — @edge-B restaura"; echo "$NNN no_alt INVALID: B no murio" >> ~/dca/experiments/campaign_run_order.log
    for w in $(seq 1 30); do handshake_up && break; sleep 3; done; continue
  fi
  sleep 3
  # recorder (--expect-b-dead) + driver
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
    kill $RECPID 2>/dev/null; rm -f "$CSV"; echo "$NNN no_alt INVALID: warmup" >> ~/dca/experiments/campaign_run_order.log
    pub "run crossing_$NNN done (warmup fail) — @edge-B restaura"; for w in $(seq 1 40); do handshake_up && break; sleep 3; done
    docker restart relay_client_B > /dev/null 2>&1; sleep 8; continue
  fi
  timeout 200 python3 ros2_bridge/dca_scenario_driver.py --mode crossing --wp-a="$WPA" --wp-b="$WPB" --speed 0.45 > /tmp/drv_$NNN.log 2>&1
  DRC=$?
  wait $RECPID; RRC=$?
  # pedir restore + gate
  pub "run crossing_$NNN done — @edge-B RESTAURA tu relay"
  COK=0; for w in $(seq 1 40); do handshake_up && { COK=1; break; }; sleep 5; done
  # reconectar client B tras el restore
  if [ "$(docker ps -q -f name=relay_client_B | wc -l)" -eq 0 ]; then recreate_client relay_client_B 192.168.1.149 /res_B
  else docker restart relay_client_B > /dev/null 2>&1; for w in $(seq 1 40); do docker logs relay_client_B --since 30s 2>&1 | grep -q "connected to namespaces" && break; sleep 1; done; sleep 5; fi
  # validez: A sano, B MUERTO (avail_B bajo = el punto de no_alt), violacion dura, filas
  ROWS=$(wc -l < "$CSV" 2>/dev/null || echo 0)
  SIGA_END=$(tail -3 "$CSV" 2>/dev/null | awk -F, 'END{printf "%.3f", $8}')
  AVA=$(awk -F, 'NR>1{a+=$13; n++} END{printf "%.2f", a/n}' "$CSV" 2>/dev/null || echo 0)
  AVB=$(awk -F, 'NR>1{b+=$19; n++} END{printf "%.2f", b/n}' "$CSV" 2>/dev/null || echo 0)
  VALID=1; REASON=""
  [ $DRC -ne 0 ] && { VALID=0; REASON="driver exit $DRC"; }
  [ $RRC -ne 0 ] && { VALID=0; REASON="$REASON recorder exit $RRC"; }
  [ "$ROWS" -lt 370 ] && { VALID=0; REASON="$REASON filas=$ROWS"; }
  awk "BEGIN{exit !($AVA >= 0.5)}" || { VALID=0; REASON="$REASON A no sano ($AVA)"; }
  awk "BEGIN{exit !($AVB < 0.15)}" || { VALID=0; REASON="$REASON B VIVO en no_alt ($AVB) — fallo no aplicado"; }
  awk "BEGIN{exit !($SIGA_END < 0.10)}" || { VALID=0; REASON="$REASON sin violacion dura ($SIGA_END)"; }
  if [ $VALID -eq 1 ]; then
    echo "$NNN no_alt OK rows=$ROWS avA=$AVA avB=$AVB" >> ~/dca/experiments/campaign_run_order.log
    echo "RUN $NNN OK (avA=$AVA avB=$AVB)"
  else
    rm -f "$CSV"; echo "$NNN no_alt INVALID: $REASON" >> ~/dca/experiments/campaign_run_order.log
    echo "RUN $NNN INVALID: $REASON"
  fi
  pub "REC-OFF crossing_$NNN"
  sleep 3
done
echo "BLOCK_DONE no_alt_v3 $START-$((START+COUNT-1))"

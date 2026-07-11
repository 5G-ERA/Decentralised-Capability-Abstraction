#!/usr/bin/env bash
# Degraded v4 — orden correcto: recorder PRIMERO (B sano al inicio), tc ~3s despues
# (B se degrada DURANTE el cruce), tc clear al final. Con dca2 el tc no crashea el
# emisor. Client B estable: heal SOLO si muere de verdad. Heal client A por cadencia.
# Uso: run_degraded_v4.sh <START_N> <COUNT>
START=$1; COUNT=$2
BUS="http://192.168.1.148:8484/campaign"
WPA="-6.75,-4.75"; WPB="4.25,-4.75"
IFACE="enx00e04c3609c6"; IPB="192.168.1.149"
source /opt/ros/foxy/setup.bash 2>/dev/null
source ~/summit_ws/install/setup.bash 2>/dev/null
export ROS_DOMAIN_ID=0
set -u
pub() { curl -s -m 8 -H "Title: sim-pc" --data-raw "$1" $BUS > /dev/null 2>&1; }

recreate_client() {  # $1=name $2=ip $3=res_topic  — docker run limpio (SIN --rm)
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
heal_client() {  # $1=name — recrea si falta, reinicia si BadNamespace
  local CL=$1
  if [ "$(docker ps -q -f name=$CL | wc -l)" -eq 0 ]; then
    [ "$CL" = "relay_client_A" ] && recreate_client relay_client_A 192.168.1.148 /res_A || recreate_client relay_client_B 192.168.1.149 /res_B
  elif docker logs $CL --since 25s 2>&1 | grep -q "BadNamespaceError"; then
    docker restart $CL > /dev/null 2>&1
    for w in $(seq 1 40); do docker logs $CL --since 30s 2>&1 | grep -q "connected to namespaces" && break; sleep 1; done
    sleep 3
  fi
}
res_hz() {  # $1 = /res_A|/res_B ; imprime Hz entero
  bash -c "source /opt/ros/foxy/setup.bash 2>/dev/null; export ROS_DOMAIN_ID=0; timeout 8 python3 -c \"
import rclpy,time
from rclpy.node import Node
from std_msgs.msg import String
rclpy.init(); n=Node('h'); c=[0]
n.create_subscription(String,'$1',lambda m:c.__setitem__(0,c[0]+1),50)
t=time.time()
while time.time()-t<6: rclpy.spin_once(n,timeout_sec=0.05)
print(int(c[0]/6))
\""
}
cd ~/dca

for i in $(seq 0 $((COUNT-1))); do
  N=$((START+i)); NNN=$(printf "%03d" $N)
  CSV="experiments/streams_real/crossing_${NNN}_degraded.csv"
  # salud de clients pre-run (A por cadencia, B por si acaso). B debe fluir sano.
  heal_client relay_client_A
  for attempt in 1 2 3; do
    BHZ=$(res_hz /res_B); AHZ=$(res_hz /res_A)
    [ "${BHZ:-0}" -ge 5 ] && [ "${AHZ:-0}" -ge 5 ] && break
    [ "${BHZ:-0}" -lt 5 ] && docker restart relay_client_B > /dev/null 2>&1
    [ "${AHZ:-0}" -lt 5 ] && docker restart relay_client_A > /dev/null 2>&1
    for w in $(seq 1 40); do docker logs relay_client_B --since 30s 2>&1 | grep -q "connected to namespaces" && break; sleep 1; done
    sleep 5
  done
  # respawn en WP_A
  timeout 20 ros2 service call /delete_entity gazebo_msgs/srv/DeleteEntity "{name: summit_xl}" > /dev/null 2>&1
  sleep 3
  timeout 30 ros2 run gazebo_ros spawn_entity.py -entity summit_xl -topic robot_description -x -6.75 -y -4.75 -z 0.2 -Y 0.0 > /dev/null 2>&1
  sleep 15
  pub "REC-ON crossing_$NNN degraded (A=${AHZ:-?} B=${BHZ:-?} pre-run sanos)"
  # RECORDER PRIMERO (B sano al inicio)
  python3 ros2_bridge/dca_stream_recorder.py \
    --edge C_edge_A:/res_A --edge C_edge_B:/res_B \
    --antenna "C_edge_A:$WPA" --antenna "C_edge_B:$WPB" \
    --full-radius 3.0 --zero-radius 9.0 \
    --scenario crossing --duration 75 \
    --out "$CSV" > /tmp/rec_$NNN.log 2>&1 &
  RECPID=$!
  ok_start=0
  for w in $(seq 1 40); do grep -q "recording started" /tmp/rec_$NNN.log && { ok_start=1; break; }; sleep 0.5; done
  if [ $ok_start -ne 1 ]; then
    kill $RECPID 2>/dev/null; rm -f "$CSV"
    echo "$NNN degraded INVALID: recorder no arranco" >> ~/dca/experiments/campaign_run_order.log
    echo "RUN $NNN INVALID: warmup"; continue
  fi
  sleep 4   # ~4s de B SANO grabado (ventana avB0 sana) ANTES de degradar
  # tc degradado (B se degrada durante el cruce)
  sudo -n tc qdisc add dev $IFACE root handle 1: prio bands 4 priomap 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
  sudo -n tc qdisc add dev $IFACE parent 1:4 handle 40: netem delay 250ms 50ms loss 15%
  sudo -n tc filter add dev $IFACE parent 1: protocol ip prio 1 u32 match ip dst $IPB/32 flowid 1:4
  # driver cruza
  timeout 200 python3 ros2_bridge/dca_scenario_driver.py --mode crossing --wp-a="$WPA" --wp-b="$WPB" --speed 0.45 > /tmp/drv_$NNN.log 2>&1
  DRC=$?
  wait $RECPID; RRC=$?
  sudo -n tc qdisc del dev $IFACE root 2>/dev/null
  # tras el tc, client B pudo perder sesion: heal para el siguiente run
  heal_client relay_client_B
  # validez: A sano toda la run; B SANO al inicio (avB0), degradado despues (avB < avB0)
  ROWS=$(wc -l < "$CSV" 2>/dev/null || echo 0)
  SIGA_END=$(tail -3 "$CSV" 2>/dev/null | awk -F, 'END{printf "%.3f", $8}')
  AVA=$(awk -F, 'NR>1{a+=$13; n++} END{printf "%.2f", a/n}' "$CSV" 2>/dev/null || echo 0)
  AVB0=$(awk -F, 'NR>1 && NR<=16{b+=$19; n++} END{printf "%.2f", b/n}' "$CSV" 2>/dev/null || echo 0)
  LATB=$(awk -F, 'NR>16{l+=$15; n++} END{printf "%.3f", (n?l/n:0)}' "$CSV" 2>/dev/null || echo 0)
  VALID=1; REASON=""
  [ $DRC -ne 0 ] && { VALID=0; REASON="driver exit $DRC"; }
  [ $RRC -ne 0 ] && { VALID=0; REASON="$REASON recorder exit $RRC"; }
  [ "$ROWS" -lt 370 ] && { VALID=0; REASON="$REASON filas=$ROWS"; }
  awk "BEGIN{exit !($AVA >= 0.5)}" || { VALID=0; REASON="$REASON A no sano ($AVA)"; }
  awk "BEGIN{exit !($AVB0 >= 0.5)}" || { VALID=0; REASON="$REASON B no sano al inicio ($AVB0)"; }
  awk "BEGIN{exit !($LATB > 0.1)}" || { VALID=0; REASON="$REASON B sin degradar (latB=$LATB, tc no surtio)"; }
  awk "BEGIN{exit !($SIGA_END < 0.10)}" || { VALID=0; REASON="$REASON sin violacion dura ($SIGA_END)"; }
  if [ $VALID -eq 1 ]; then
    echo "$NNN degraded OK rows=$ROWS avA=$AVA avB0=$AVB0 latB_post=$LATB" >> ~/dca/experiments/campaign_run_order.log
    echo "RUN $NNN OK (avB0=$AVB0 latB=$LATB)"
  else
    rm -f "$CSV"
    echo "$NNN degraded INVALID: $REASON" >> ~/dca/experiments/campaign_run_order.log
    echo "RUN $NNN INVALID: $REASON"
  fi
  pub "REC-OFF crossing_$NNN"
  sleep 3
done
echo "BLOCK_DONE degraded_v4 $START-$((START+COUNT-1))"

#!/bin/bash
# relaunch_detector.sh [cuda:0|cpu] — relanza SOLO el detector con otro device
# (para el fallback GPU->CPU sin tocar relay ni topicrelay).
set -euo pipefail
export MSYS_NO_PATHCONV=1   # Git Bash: no convertir /image_raw en ruta Windows
DEVICE="${1:?uso: relaunch_detector.sh cuda:0|cpu}"
GPU_FLAG=""
[ "$DEVICE" != "cpu" ] && GPU_FLAG="--gpus all"
docker rm -f edge_b_detector >/dev/null 2>&1 || true
docker run -d --name edge_b_detector --network edge_b --ipc host $GPU_FLAG \
  -e ROS_DOMAIN_ID=43 \
  -e INPUT_TOPIC=/image_raw -e OUTPUT_TOPIC=/res -e NETAPP_TORCH_DEVICE="$DEVICE" \
  but5gera/ros2_object_detection:0.2.0
sleep 20
docker logs edge_b_detector --tail 5

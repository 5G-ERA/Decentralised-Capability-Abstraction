#!/bin/bash
# Edge B stack bring-up — PC Windows 11 + RTX 5080 (edge B desde 2026-07-10).
# Ejecutado desde Git Bash en Windows contra Docker Desktop (backend WSL2).
#
# Ruta de red ADAPTADA (2026-07-10, Fable de la torre): en vez de --net host
# (exige el toggle de host networking de Docker Desktop y deja el multicast
# DDS en la L2 del host), usamos la variante Air-probada del doc base Sec. 3:
# -p 5897:5897 en el relay + red bridge propia `edge_b` para los 3
# contenedores (multicast DDS confinado al bridge = aislamiento más fuerte;
# el smoke DDS lo verifica igualmente). --ipc host se MANTIENE (orden del
# orquestador, condición del posible paso UDP-only->SHM con paridad).
#
# --ipc host en los 3: condición del orquestador (2026-07-10) para el paso a
# SHM con paridad entre edges. Inocuo mientras el relay siga con perfil
# UDP-only. NOTA: cuando edge-A publique la receta UDP-only->SHM por el bus,
# se añade aquí TAL CUAL (el nuevo edge B nace con SHM; orden del orquestador).
#
# DEVICE: cpu por DEFECTO — paridad metodológica con edge A (respaldado por el
# orquestador 2026-07-10: la RTX sería asimetría de plataforma en el paper).
# En un desktop x86 nativo ventilado el CPU sostiene ~10-15 Hz de sobra.
# Si Adrián decide valorar GPU (pre-freeze + re-baseline): DEVICE=cuda:0 bash
# bring_up.sh — y si torch (CUDA 12.3) no soporta Blackwell verás "no kernel
# image is available for execution on the device": vuelve a cpu con
# relaunch_detector.sh cpu.
set -euo pipefail
# Git Bash (MSYS) convierte args tipo /image_raw en C:/Program Files/Git/...
# — rompe INPUT_TOPIC/OUTPUT_TOPIC (detector Exited(1), visto 2026-07-10)
export MSYS_NO_PATHCONV=1

DEVICE="${DEVICE:-cpu}"
GPU_FLAG=""
[ "$DEVICE" != "cpu" ] && GPU_FLAG="--gpus all"

docker network inspect edge_b >/dev/null 2>&1 || docker network create edge_b

docker run -d --name edge_b_relay --network edge_b -p 5897:5897 --ipc host \
  -e ROS_DOMAIN_ID=43 -e NETAPP_PORT=5897 \
  -e TOPICS_FROM_CLIENT='[{"name":"/image_raw","type":"sensor_msgs/msg/Image","compression":"jpeg"}]' \
  -e TOPICS_TO_CLIENT='[{"name":"/res_B","type":"std_msgs/msg/String"}]' \
  but5gera/ros2_relay_server:1.4.0

# La imagen 0.2.0 exige INPUT_TOPIC/OUTPUT_TOPIC (sin ellos el contenedor
# sale al arrancar). NETAPP_TORCH_DEVICE controla GPU/CPU.
docker run -d --name edge_b_detector --network edge_b --ipc host $GPU_FLAG \
  -e ROS_DOMAIN_ID=43 \
  -e INPUT_TOPIC=/image_raw -e OUTPUT_TOPIC=/res -e NETAPP_TORCH_DEVICE="$DEVICE" \
  but5gera/ros2_object_detection:0.2.0

docker run -d --name edge_b_topicrelay --network edge_b --ipc host -e ROS_DOMAIN_ID=43 ros:humble bash -c \
  "apt-get update -qq && apt-get install -y -qq ros-humble-topic-tools && \
   source /opt/ros/humble/setup.bash && exec ros2 run topic_tools relay /res /res_B"

echo "Stack lanzado (DEVICE=$DEVICE). Verificar:"
echo "  docker ps                              # 3 contenedores Up (dale ~60s al detector)"
echo "  docker logs edge_b_detector --tail 5   # modelo cargado, sin errores CUDA"
echo "  (echo > /dev/tcp/localhost/5897)       # relay escuchando (Git Bash sin nc)"

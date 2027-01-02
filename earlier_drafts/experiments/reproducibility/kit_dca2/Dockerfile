FROM but5gera/ros2_relay_server:1.4.0-dca1
COPY patch_locked_set.py /tmp/
RUN python3 /tmp/patch_locked_set.py /usr/local/lib/python3.10/dist-packages/era_5g_interface/utils/locked_set.py && rm /tmp/patch_locked_set.py

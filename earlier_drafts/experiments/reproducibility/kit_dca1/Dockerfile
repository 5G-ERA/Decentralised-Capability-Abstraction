FROM but5gera/ros2_relay_server:1.4.0
COPY patch_result_subscribers.py /tmp/
RUN python3 /tmp/patch_result_subscribers.py /usr/local/lib/python3.10/dist-packages/era_5g_relay_network_application/server.py && rm /tmp/patch_result_subscribers.py

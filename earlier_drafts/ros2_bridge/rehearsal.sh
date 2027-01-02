#!/usr/bin/env bash
# NO-GAZEBO REHEARSAL — full dress rehearsal of the recording pipeline.
#
# Exercises, with a fake point-robot instead of Gazebo: the preflight, the
# scenario driver (goto/crossing/hovering), the stream recorder (incl. the
# no_alt warm-up path), and the offline benchmark ingesting the produced
# CSVs.  Run it on the sim PC BEFORE bringing up Gazebo/relays — if this
# passes, every campaign script is known-good on this machine.
#
#   source /opt/ros/foxy/setup.bash && bash ros2_bridge/rehearsal.sh
#
# Takes ~4 min.  Exits 0 with REHEARSAL PASSED, or non-zero at the failing
# stage.  Uses its own topics (/odom, /image_raw, /res_A, /res_B) — do NOT
# run while Gazebo or the relay clients are up.
set -u
cd "$(dirname "$0")/.."
WP_A="-6.0,0.0"; WP_B="6.5,0.0"
OUT=/tmp/dca_rehearsal
STREAMS=$OUT/streams
rm -rf "$OUT"; mkdir -p "$STREAMS"
ROBOT_PID=""

log()  { echo "[rehearsal] $*"; }
die()  { echo "[rehearsal] FAILED: $*" >&2; cleanup; exit 1; }
cleanup() { [ -n "$ROBOT_PID" ] && kill "$ROBOT_PID" 2>/dev/null; wait 2>/dev/null; true; }
trap cleanup EXIT

wait_for_log() {  # file pattern timeout_s
    local f=$1 pat=$2 t=${3:-30} i=0
    while ! grep -q "$pat" "$f" 2>/dev/null; do
        sleep 0.5; i=$((i+1))
        if [ "$i" -ge $((t*2)) ]; then return 1; fi
    done
    # explicit success: a while loop's exit status is that of the LAST body
    # command (the usually-false counter test), which would turn success
    # into failure without this return.
    return 0
}

start_robot() {   # extra args forwarded to fake_robot.py
    python3 ros2_bridge/fake_robot.py "$@" > "$OUT/robot.log" 2>&1 &
    ROBOT_PID=$!
    sleep 5
    kill -0 "$ROBOT_PID" 2>/dev/null || die "fake_robot did not start: $(tail -2 "$OUT/robot.log")"
}
stop_robot() { [ -n "$ROBOT_PID" ] && kill "$ROBOT_PID" 2>/dev/null; ROBOT_PID=""; sleep 2; }

# ---------- stage 1: healthy robot + preflight -----------------------------
log "stage 1/6: fake robot + preflight"
start_robot
python3 ros2_bridge/dca_preflight.py --seconds 6 > "$OUT/preflight1.log" 2>&1 \
    || die "preflight not green: $(grep FAIL "$OUT/preflight1.log")"

# ---------- stage 2: crossing clean ----------------------------------------
log "stage 2/6: crossing clean (goto -> recorder-first -> driver)"
timeout 60 python3 ros2_bridge/dca_scenario_driver.py --mode goto \
    --wp-a="$WP_A" --wp-b="$WP_B" > "$OUT/goto.log" 2>&1 || die "goto failed"
timeout 100 python3 ros2_bridge/dca_stream_recorder.py \
    --edge C_edge_A:/res_A --edge C_edge_B:/res_B \
    --antenna "C_edge_A:$WP_A" --antenna "C_edge_B:$WP_B" \
    --full-radius 3.0 --zero-radius 9.0 \
    --scenario crossing --duration 50 \
    --out "$STREAMS/crossing_000_clean.csv" > "$OUT/rec1.log" 2>&1 &
REC_PID=$!
wait_for_log "$OUT/rec1.log" "recording started" 60 || die "recorder never started (rec1)"
timeout 80 python3 ros2_bridge/dca_scenario_driver.py --mode crossing \
    --wp-a="$WP_A" --wp-b="$WP_B" --speed 0.45 > "$OUT/drv1.log" 2>&1 \
    || die "crossing driver failed"
# wait ONLY for the recorder — a bare `wait` would block forever on the
# backgrounded fake robot, which is a child of this same shell
wait "$REC_PID"
[ -s "$STREAMS/crossing_000_clean.csv" ] || die "no crossing CSV"

# ---------- stage 3: hovering ----------------------------------------------
log "stage 3/6: hovering (driver-first -> recorder on 'hovering')"
timeout 120 python3 ros2_bridge/dca_scenario_driver.py --mode hovering \
    --wp-a="$WP_A" --wp-b="$WP_B" --hover-amplitude 0.8 --hover-period 6.0 \
    --duration 55 > "$OUT/drv2.log" 2>&1 &
DRV_PID=$!
wait_for_log "$OUT/drv2.log" "hovering" 90 || die "driver never reached hovering"
timeout 80 python3 ros2_bridge/dca_stream_recorder.py \
    --edge C_edge_A:/res_A --edge C_edge_B:/res_B \
    --antenna "C_edge_A:$WP_A" --antenna "C_edge_B:$WP_B" \
    --full-radius 3.0 --zero-radius 9.0 \
    --scenario hovering --duration 40 --hover-window 10 20 \
    --out "$STREAMS/hovering_000_clean.csv" > "$OUT/rec2.log" 2>&1 \
    || die "hover recorder failed"
wait "$DRV_PID"
[ -s "$STREAMS/hovering_000_clean.csv" ] || die "no hovering CSV"

# ---------- stage 4: no_alt (edge B dead) -----------------------------------
log "stage 4/6: no_alt (edge B dead; warm-up path + --expect-b-dead)"
stop_robot
start_robot --kill-b
python3 ros2_bridge/dca_preflight.py --seconds 6 --expect-b-dead \
    > "$OUT/preflight2.log" 2>&1 || die "no_alt preflight: $(grep FAIL "$OUT/preflight2.log")"
timeout 60 python3 ros2_bridge/dca_scenario_driver.py --mode goto \
    --wp-a="$WP_A" --wp-b="$WP_B" > "$OUT/goto2.log" 2>&1 || die "goto2 failed"
timeout 100 python3 ros2_bridge/dca_stream_recorder.py \
    --edge C_edge_A:/res_A --edge C_edge_B:/res_B \
    --antenna "C_edge_A:$WP_A" --antenna "C_edge_B:$WP_B" \
    --full-radius 3.0 --zero-radius 9.0 \
    --scenario crossing --duration 50 \
    --out "$STREAMS/crossing_001_no_alt.csv" > "$OUT/rec3.log" 2>&1 &
REC_PID=$!
wait_for_log "$OUT/rec3.log" "recording started" 60 || die "recorder never started (no_alt warm-up)"
timeout 80 python3 ros2_bridge/dca_scenario_driver.py --mode crossing \
    --wp-a="$WP_A" --wp-b="$WP_B" --speed 0.45 > "$OUT/drv3.log" 2>&1 \
    || die "no_alt crossing driver failed"
wait "$REC_PID"
stop_robot

# ---------- stage 5: benchmark ingests the real CSVs ------------------------
log "stage 5/6: offline benchmark over the rehearsal streams"
python3 experiments/run_benchmark.py --streams "$STREAMS" \
    --out "$OUT/results" --tag rehearsal > "$OUT/bench.log" 2>&1 \
    || die "benchmark failed: $(tail -3 "$OUT/bench.log")"
grep -q "Table III" "$OUT/bench.log" || die "no table in benchmark output"

# ---------- stage 6: sanity on the numbers ----------------------------------
log "stage 6/6: sanity checks"
grep -A8 "Table III" "$OUT/bench.log"
python3 - "$OUT/results/rehearsal/results.csv" << 'EOF' || exit 1
import csv, sys
rows = {r["mechanism"]: r for r in csv.DictReader(open(sys.argv[1]))}
assert float(rows["Runtime assurance"]["PHR"]) == 0.0, "RTA must be reactive (PHR 0)"
assert rows["DCA-RR"]["FCR"] != "NA" and float(rows["DCA-RR"]["FCR"]) == 0.0, "DCA-RR FCR must be 0"
assert float(rows["DCA-NS"]["PHR"]) == 1.0, "DCA-NS should be proactive in the rehearsal"
print("sanity OK")
EOF
log "REHEARSAL PASSED — pipeline is known-good on this machine"

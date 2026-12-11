#!/bin/bash
# 测量一个进程的 RSS 基线、200 请求压测期间峰值、压测后回落。
# 用法: ./measure.sh <port> <pid> <label>
set -u
PORT=$1
PID=$2
LABEL=$3
OUT=$4

rss() { ps -o rss= -p "$PID" | tr -d ' '; }
vsz() { ps -o vsz= -p "$PID" | tr -d ' '; }

BASE_RSS=$(rss)
BASE_VSZ=$(vsz)

# 峰值采样：每 20ms 读一次 RSS，ab 结束后多采 1s
( PEAK=0; while kill -0 "$PID" 2>/dev/null; do
    R=$(ps -o rss= -p "$PID" | tr -d ' ')
    [ -n "$R" ] && [ "$R" -gt "$PEAK" ] && PEAK=$R
    echo "$PEAK" > "$OUT.peak.tmp"
    sleep 0.02
  done
  mv "$OUT.peak.tmp" "$OUT.peak"
) &
SAMPLER=$!

ab -q -n 200 -c 10 "http://127.0.0.1:$PORT/" > "$OUT.ab.html" 2>&1
ab -q -n 200 -c 10 "http://127.0.0.1:$PORT/api/labels" > "$OUT.ab.api" 2>&1 || true

sleep 2
kill "$SAMPLER" 2>/dev/null
wait "$SAMPLER" 2>/dev/null
PEAK_RSS=$(cat "$OUT.peak" 2>/dev/null || echo 0)
sleep 3
AFTER_RSS=$(rss)

printf '%-24s base_rss_kb=%s base_vsz_kb=%s peak_rss_kb=%s after_rss_kb=%s\n' \
  "$LABEL" "$BASE_RSS" "$BASE_VSZ" "$PEAK_RSS" "$AFTER_RSS" | tee -a "$OUT.summary"

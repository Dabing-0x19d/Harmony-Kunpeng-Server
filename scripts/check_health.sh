#!/usr/bin/env bash
# Health check for HarmonyOS 7 Padmony container (display, crashes, FDs/memory, input, network).
set -euo pipefail

CONTAINER="${1:-/opt/padmony/container}"
ROOT="$CONTAINER/root"
MSH_BIN="/opt/padmony/padmony-arm64/bin/msh"

echo "=== 1. Host Load & Memory ==="
uptime
free -h

echo ""
echo "=== 2. Display Composer (padmony-host.log) ==="
cat "$CONTAINER/run/padmony-host.log" 2>/dev/null || echo "(no padmony-host.log)"

echo ""
echo "=== 3. Core HarmonyOS Processes ==="
echo "Total msh guest processes: $(ps -eo args | grep -c 'msh +' || true)"
ps -eo pid,stat,%cpu,%mem,etime,args | grep -E 'padmony-host|render_service|foundation|multimodalinput|sceneboard|hwstartupguide' | grep -v grep || true

echo ""
echo "=== 4. render_service FD & Memory Health ==="
RS=$(ps -eo pid,args | awk '/\/system\/bin\/render_service/ && !/awk/ {print $1; exit}')
if [ -n "$RS" ]; then
  echo "render_service PID=$RS  open_fds=$(ls "/proc/$RS/fd" 2>/dev/null | wc -l)"
  grep -E 'VmRSS|RssAnon|RssShmem' "/proc/$RS/status" 2>/dev/null || true
else
  echo "[FAIL] render_service is NOT running!"
fi

echo ""
echo "=== 5. Crash Logs (faultlogger) ==="
ls -lt "$ROOT/data/log/faultlog/faultlogger/" 2>/dev/null | head -n 10 || echo "(empty)"

echo ""
echo "=== 6. multimodalinput Open /dev/input/event* Handles ==="
MMI=$(ps -eo pid,args | awk '/multimodalinput/ && !/awk/ {print $1; exit}')
if [ -n "$MMI" ]; then
  ls -la "/proc/$MMI/fd" 2>/dev/null | grep '/dev/input/event' || echo "[WARN] multimodalinput has NO /dev/input/event* open!"
else
  echo "[FAIL] multimodalinput is NOT running!"
fi

echo ""
echo "=== 7. Container Network Interfaces ==="
PAD_PID=$(ps -eo pid,args | awk '/bash \/opt\/padmony\/padmony-arm64\/tools\/padmony-run\.sh/ && !/awk/ {print $1; exit}')
if [ -n "$PAD_PID" ] && [ -x "$MSH_BIN" ]; then
  nsenter -t "$PAD_PID" -p -m "$MSH_BIN" "+$ROOT" /system/bin/ip /system/bin/ip -br addr 2>/dev/null || \
  nsenter -t "$PAD_PID" -p -m "$MSH_BIN" "+$ROOT" /system/bin/ip /system/bin/ip addr 2>/dev/null | grep -E '^[0-9]+:|inet ' || true
fi

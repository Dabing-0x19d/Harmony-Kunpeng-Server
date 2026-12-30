#!/usr/bin/env bash
# Start HarmonyOS 7 container cleanly in the background via setsid.
# Default resolution: 1920x1280 @ 192 DPI (MateBook Pro 3:2 aspect ratio).
set -euo pipefail

CONTAINER="${1:-/opt/padmony/container}"
RUN_SH="${PADMONY_RUN_SH:-/opt/padmony/padmony-arm64/tools/padmony-run.sh}"
BOOT_LOG="${PADMONY_BOOT_LOG:-/opt/padmony/boot.log}"

export PADMONY_W="${PADMONY_W:-1920}"
export PADMONY_H="${PADMONY_H:-1280}"
export PADMONY_HZ="${PADMONY_HZ:-30}"
export PADMONY_DPI="${PADMONY_DPI:-192}"
export PADMONY_PORT="${PADMONY_PORT:-6080}"

if [ ! -x "$RUN_SH" ]; then
  echo "[ERROR] padmony-run.sh not found at: $RUN_SH" >&2
  exit 1
fi

setsid env \
  PADMONY_W="$PADMONY_W" \
  PADMONY_H="$PADMONY_H" \
  PADMONY_HZ="$PADMONY_HZ" \
  PADMONY_DPI="$PADMONY_DPI" \
  PADMONY_PORT="$PADMONY_PORT" \
  "$RUN_SH" "$CONTAINER" >"$BOOT_LOG" 2>&1 </dev/null &

sleep 3
echo "[OK] HarmonyOS 7 starting in background (${PADMONY_W}x${PADMONY_H} @ ${PADMONY_HZ}Hz, ${PADMONY_DPI} DPI, port ${PADMONY_PORT})"
echo "[INFO] Boot log: $BOOT_LOG"
cat "$CONTAINER/run/padmony-host.log" 2>/dev/null || true

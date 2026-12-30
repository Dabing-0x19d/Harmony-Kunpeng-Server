#!/usr/bin/env bash
# Cleanly stop HarmonyOS 7 container processes without killing the calling shell.
set -euo pipefail

CONTAINER="${1:-/opt/padmony/container}"

stop_matching() {
  local sig="$1"
  for pid in $(ps -eo pid,comm,args | awk '/padmony-run|padmony-host|\/bin\/msh|msh \+|run\/kmsg/ && !/awk/ && !/bash -c/ && !/stop_harmonyos7/ {print $1}'); do
    if [ "$pid" != "$$" ]; then
      kill "-$sig" "$pid" 2>/dev/null || true
    fi
  done
}

stop_matching TERM
sleep 2
stop_matching KILL
sleep 1
rm -f "$CONTAINER/run/arena"

if ps -eo pid,args | grep -E 'padmony-run|padmony-host|/bin/msh|msh \+' | grep -v grep | grep -v stop_harmonyos7 >/dev/null 2>&1; then
  echo "[WARN] Some processes are still running:" >&2
  ps -eo pid,args | grep -E 'padmony-run|padmony-host|/bin/msh|msh \+' | grep -v grep | grep -v stop_harmonyos7
  exit 1
fi

echo "[OK] All HarmonyOS 7 / padmony processes stopped cleanly."

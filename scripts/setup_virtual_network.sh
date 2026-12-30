#!/usr/bin/env bash
# Configure virtual open Wi-Fi (/dev/msh/wifi) for HarmonyOS 7 container,
# and optionally bring up virtual wired Ethernet eth0 inside the running container.
set -euo pipefail

CONTAINER="/opt/padmony/container"
SSID="Padmony-WiFi"
ETH0_IP=""
MSH_BIN="/opt/padmony/padmony-arm64/bin/msh"

while [ $# -gt 0 ]; do
  case "$1" in
    --container) CONTAINER="$2"; shift 2 ;;
    --ssid)      SSID="$2"; shift 2 ;;
    --eth0)      ETH0_IP="$2"; shift 2 ;;
    --msh)       MSH_BIN="$2"; shift 2 ;;
    *)           CONTAINER="$1"; shift ;;
  esac
done

ROOT="$CONTAINER/root"
mkdir -p "$ROOT/dev/msh"

cat > "$ROOT/dev/msh/wifi" <<WIFI
ssid=${SSID}
bssid=02:6d:73:68:00:10
freq=5180
rssi=-40
speed=866
security=0
WIFI
chmod 0644 "$ROOT/dev/msh/wifi"
echo "[OK] Wrote virtual Wi-Fi config to $ROOT/dev/msh/wifi (SSID=${SSID}, open)"

if [ -n "$ETH0_IP" ]; then
  PAD_PID=$(ps -eo pid,args | awk '/bash \/opt\/padmony\/padmony-arm64\/tools\/padmony-run\.sh/ && !/awk/ {print $1; exit}')
  if [ -z "$PAD_PID" ]; then
    echo "[WARN] Container is not currently running; skipping live eth0 activation." >&2
    exit 0
  fi
  nsenter -t "$PAD_PID" -p -m "$MSH_BIN" "+$ROOT" \
    /system/bin/ifconfig /system/bin/ifconfig eth0 "$ETH0_IP" netmask 255.255.255.0 up
  echo "[OK] Brought up container eth0 with IP ${ETH0_IP}/24"
fi

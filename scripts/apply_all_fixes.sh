#!/usr/bin/env bash
# Apply all 5 verified HarmonyOS 7 cloud ARM64 fixes in sequence:
#   1. Virtual input sysfs (/sys/dev/char/13:64..67 & input0..3)
#   2. Mesa Lavapipe (vulkan.lvp.so) null-descriptor patch + native DDGR
#   3. Virtual Wi-Fi (/dev/msh/wifi -> Padmony-WiFi)
#   4. Display DPI profile (192 DPI for 1920x1280 3:2 MateBook Pro viewport)
#   5. Skip OOBE activation in settingsdata.db (if already initialized)
set -euo pipefail

CONTAINER="${1:-/opt/padmony/container}"
DPI="${2:-192}"
DIR="$(cd "$(dirname "$0")" && pwd)"

echo "============================================================"
echo "  Harmony-鲲鹏服务器 — Applying All Verified Fixes"
echo "  Container: $CONTAINER"
echo "============================================================"

"$DIR/fix_input_sysfs.sh" "$CONTAINER"
python3 "$DIR/patch_vulkan_lvp.py" --container "$CONTAINER"
"$DIR/setup_virtual_network.sh" --container "$CONTAINER"
"$DIR/set_display_profile.sh" "$CONTAINER" "$DPI"
python3 "$DIR/skip_oobe.py" --container "$CONTAINER" || true

echo ""
echo "[DONE] All fixes applied. Start HarmonyOS 7 with:"
echo "  $DIR/start_harmonyos7.sh $CONTAINER"

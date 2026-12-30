#!/usr/bin/env bash
# Adjust display_manager_config.xml DPI so MateBook Pro 3:2 resolutions
# (default 1920x1280 @ 192 DPI -> 1600x1067 vp) match the native 3120x2080 @ 304 DPI
# logical viewport and never clip bottom OOBE/dialog buttons.
set -euo pipefail

CONTAINER="${1:-/opt/padmony/container}"
DPI="${2:-192}"
DMC="$CONTAINER/root/sys_prod/etc/window/resources/display_manager_config.xml"

if [ ! -f "$DMC" ]; then
  echo "[ERROR] display_manager_config.xml not found at: $DMC" >&2
  exit 1
fi

if [ ! -f "${DMC}.orig" ]; then
  cp -a "$DMC" "${DMC}.orig"
  echo "[INFO] Backed up original to ${DMC}.orig"
fi

sed -i "s|<dpi>[0-9]*</dpi>|<dpi>${DPI}</dpi>|" "$DMC"
echo "[OK] Updated DPI in $DMC:"
grep '<dpi>' "$DMC"

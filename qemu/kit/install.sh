#!/bin/bash
# FX30 QEMU kit installer — run inside WSL as root.
# Copies the overlay files into the fx30-qemu clone and installs host helpers.
# Usage: bash install.sh [/root/fx30/fx30-qemu]
set -e

CLONE="${1:-/root/fx30/fx30-qemu}"
KIT="$(cd "$(dirname "$0")" && pwd)"
PILOT="$(cd "$KIT/../.." && pwd)/pilot/modules/qemu"

if [ ! -d "$CLONE/runtime/analysis" ]; then
  echo "ERROR: $CLONE does not look like the fx30-qemu clone (runtime/analysis missing)."
  echo "Clone https://github.com/chocotan/fx30-qemu first, then re-run."
  exit 1
fi

# 1. overlay: patched upstream tools + raw-menu patcher + speed-patched fx30_qemu.py
cp "$KIT/overlay/tools/stage-ui.py"           "$CLONE/tools/stage-ui.py"
cp "$KIT/overlay/tools/run-ui.py"             "$CLONE/tools/run-ui.py"
cp "$KIT/overlay/tools/patch-appfw-rawmenu.py" "$CLONE/tools/patch-appfw-rawmenu.py"
cp "$KIT/overlay/runtime/analysis/fx30_qemu.py" "$CLONE/runtime/analysis/fx30_qemu.py"
cp "$KIT/overlay/guest/ui/fx30-input.c"       "$CLONE/guest/ui/fx30-input.c"

# 2. interactive navigation + helpers into runtime/analysis
cp "$KIT/navdriver.py" "$CLONE/runtime/analysis/navdriver.py"
cp "$KIT/display_debug.py" "$CLONE/runtime/analysis/display_debug.py"
cp "$KIT/ppm2png.py"   "$CLONE/runtime/analysis/ppm2png.py"
cp "$KIT/slab-watch.py" "$CLONE/runtime/analysis/slab-watch.py"
cp "$KIT/slab-cache-trace.py" "$CLONE/runtime/analysis/slab-cache-trace.py"

# 3. host-side helpers
cp "$KIT/keypad.py"     /root/keypad.py
cp "$KIT/fx30-start.sh" /root/fx30-start.sh
cp "$KIT/fx30-start-rawtest.sh" /root/fx30-start-rawtest.sh
cp "$KIT/fx30-start-shoot.sh"   /root/fx30-start-shoot.sh
cp "$PILOT/fx30-start-pilot.sh" /root/fx30-start-pilot.sh
chmod +x /root/fx30-start.sh /root/fx30-start-rawtest.sh /root/fx30-start-shoot.sh /root/fx30-start-pilot.sh

# 4. upstream scripts often arrive with CRLF if the clone was checked out on Windows
find "$CLONE" -name '*.sh' -exec sed -i 's/\r$//' {} + 2>/dev/null || true
find "$CLONE" -name '*.py' -exec sed -i 's/\r$//' {} + 2>/dev/null || true

echo "KIT INSTALLED into $CLONE"
echo "next: rebuild guest UI binaries + restage, see docs/qemu.md"

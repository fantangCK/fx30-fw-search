#!/bin/bash
# Stage a separate patched appFw and the QEMU Pilot bootstrap (does not boot).
set -euo pipefail
if [ "$#" -ne 1 ]; then
  echo "Usage: $0 /absolute/path/to/patched-appFw.so" >&2
  exit 2
fi
case "$1" in
  /*) ;;
  *) echo "Use an absolute output path." >&2; exit 2 ;;
esac
PILOT_QEMU="$(cd "$(dirname "$0")/.." && pwd)"
cd /root/fx30/fx30-qemu/runtime/analysis || exit 1
A=menu-root/usr/lib/appFw.so
python3 "$PILOT_QEMU/patch-appfw-pilot.py" "$A" "$1"
# 2. install payload
cp /root/pilot_fx30.so menu-root/usr/lib/pilot_fx30.so
chmod 755 menu-root/usr/lib/pilot_fx30.so
ls -la menu-root/usr/lib/pilot_fx30.so

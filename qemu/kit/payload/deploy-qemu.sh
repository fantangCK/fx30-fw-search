#!/bin/bash
# Route A one-shot deploy: pilot patch + menu payload + rawmenu staging + boot
set -x
cd /root/fx30/fx30-qemu/runtime/analysis || exit 1
A=menu-root/usr/lib/appFw.so
# 1. chain pilot patch onto current (rawmenu-patched) appFw
python3 /root/fx30/fx30-qemu/kit-overlay-tools/patch-appfw-pilot.py "$A" 2>&1 | tail -2 \
 || python3 qemu-kit-tools/patch-appfw-pilot.py "$A" 2>&1 | tail -2
# 2. install payload
cp /root/pilot_fx30.so menu-root/usr/lib/pilot_fx30.so
chmod 755 menu-root/usr/lib/pilot_fx30.so
ls -la menu-root/usr/lib/pilot_fx30.so

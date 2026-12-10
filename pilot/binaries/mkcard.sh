#!/bin/bash
set -e
cd /root/fx30/fx30-qemu/runtime/analysis/menu-root/simulation
dd if=/dev/zero of=ui-card.fat bs=1M count=128 2>/dev/null
mkfs.vfat -F 32 ui-card.fat >/dev/null 2>&1
rm -rf /tmp/cmnew; mkdir -p /tmp/cmnew
mount -o loop ui-card.fat /tmp/cmnew
mkdir -p /tmp/cmnew/PILOT
# cluster-chain test: module FIRST = contiguous allocation
cp /root/pilot_menu_ui_patched.so /tmp/cmnew/PILOT/MENUUI.SO
printf "{\n  \"modules\": [\n    \"menuui.so\"\n  ]\n}\n" > /tmp/cmnew/PILOT/MODULES.JSN
sync
ls -la /tmp/cmnew/PILOT/
umount /tmp/cmnew
echo CARD-READY

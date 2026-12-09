#!/bin/bash
# FX30 QEMU launcher - pilot variant. Minimal bootseq: dismiss pixel-mapping
# dialog (ENTER), then MENU wedges into static photo mode via FX30_NATIVE_STILL.
# Sequence: rawtest 14 keys (still wedge + RAW quality picker) then
# LEFT,LEFT,UP,UP,RIGHT,DOWN,DOWN,DOWN,RIGHT,UP to the menu-injection target.
cd /root/fx30/fx30-qemu/runtime/analysis || exit 1
pkill -f 'navdriv[e]r' 2>/dev/null
pkill -f 'qemu-system-aarc[h]64' 2>/dev/null
sleep 1
rm -rf /tmp/navq /tmp/navcmd
echo 'ENTER,MENU,LEFT,DOWN,RIGHT,DOWN,ENTER,ENTER,UP,UP,ENTER,DOWN,DOWN,ENTER,LEFT,LEFT,UP,UP,RIGHT,DOWN,DOWN,DOWN,RIGHT,UP' > /root/bootseq.txt
NAME="${1:-pilot}$(date +%H%M%S)"
SETTLE="${2:-20}"
RUN="menu-runs/$NAME"
rm -rf "$RUN"
setsid nohup python3 navdriver.py "$RUN" --seconds "$SETTLE" > "/root/$NAME.log" 2>&1 < /dev/null &
sleep 2
if ps aux | grep qemu-system-aarc | grep -v grep > /dev/null; then
  echo "FX30 starting: run=$RUN settle=${SETTLE}s log=/root/$NAME.log"
else
  echo 'FAILED to start qemu; check' "/root/$NAME.log"
  tail -5 "/root/$NAME.log"
fi

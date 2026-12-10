#!/bin/bash
# FX30 QEMU launcher - pilot variant. ENTER accepts the initial setup page,
# DELETE skips the Creators' App wizard into the shooting screen, MENU opens the
# last menu page, and UP normalizes to the operation-customize page.
cd /root/fx30/fx30-qemu/runtime/analysis || exit 1
pkill -f 'navdriv[e]r' 2>/dev/null
pkill -f 'qemu-system-aarc[h]64' 2>/dev/null
sleep 1
rm -rf /tmp/navq /tmp/navcmd
echo 'ENTER,DELETE,MENU,UP' > /root/bootseq.txt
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

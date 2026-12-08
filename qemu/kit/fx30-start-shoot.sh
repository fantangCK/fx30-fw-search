#!/bin/bash
# FX30 QEMU launcher - shoot/burst variant. Replays the verified burst wedge sequence.
# Stops any running instance, boots fresh with GTK window on Windows desktop.
cd /root/fx30/fx30-qemu/runtime/analysis || exit 1
pkill -f 'navdriv[e]r' 2>/dev/null
pkill -f 'qemu-system-aarc[h]64' 2>/dev/null
sleep 1
rm -rf /tmp/navq /tmp/navcmd
echo 'ENTER,MENU,LEFT,DOWN,RIGHT,LEFT,DOWN,DOWN,DOWN,DOWN,RIGHT,ENTER,DOWN,RIGHT,RIGHT,ENTER,MENU,MENU,ENTER' > /root/bootseq.txt
NAME="${1:-nav}$(date +%H%M%S)"
SETTLE="${2:-10}"
RUN="menu-runs/$NAME"
rm -rf "$RUN"
setsid nohup python3 navdriver.py "$RUN" --seconds "$SETTLE" > "/root/$NAME.log" 2>&1 < /dev/null &
sleep 2
if ps aux | grep qemu-system-aarc | grep -v grep > /dev/null; then
  echo "FX30 starting: run=$RUN settle=${SETTLE}s log=/root/$NAME.log"
  echo 'window: Sony FX30 - experimental LCD on desktop'
  echo 'keypad: sudo python3 /root/keypad.py  (in another terminal)'
else
  echo 'FAILED to start qemu; check' "/root/$NAME.log"
  tail -5 "/root/$NAME.log"
fi

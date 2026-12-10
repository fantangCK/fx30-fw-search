#!/bin/bash
# menu-back-collect: wait for probe completion, then dump all evidence at once.
for i in $(seq 1 150); do
  grep -qE "PROBE_DONE|PROBE_ABORT" /tmp/menu-back-probe.log 2>/dev/null && break
  sleep 10
done
echo ===PROBE===
cat /tmp/menu-back-probe.log
RUN=$(ls -td /root/fx30/fx30-qemu/runtime/analysis/menu-runs/ramfx-native-* 2>/dev/null | head -1)
echo "===RUN $RUN"
echo ===IMLOG===
grep -a RAMFX /root/fx30/fx30-qemu/runtime/analysis/im.log 2>/dev/null | tail -40
echo ===FRAMES===
ls "$RUN"/frame-*.ppm 2>/dev/null | tail -8
for f in $(ls "$RUN"/frame-*.ppm 2>/dev/null | tail -8); do
  echo "$(md5sum "$f" | cut -c1-12) $f"
done
echo ===NAVTAIL===
tail -15 "$RUN/navdriver.log" 2>/dev/null
echo ===COLLECT_DONE===

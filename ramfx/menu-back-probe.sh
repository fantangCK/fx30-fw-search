#!/bin/bash
# menu-back-probe: after NAVLOOP_START, send ENTER / DUMP / MENU / DUMP
# so one instrumented run reveals how MENU is routed inside the RAMFX submenu.
for i in $(seq 1 60); do
  RUN=$(ls -td /root/fx30/fx30-qemu/runtime/analysis/menu-runs/ramfx-native-* 2>/dev/null | head -1)
  [ -n "$RUN" ] && break
  sleep 5
done
[ -n "$RUN" ] || { echo PROBE_ABORT_no_run_dir; exit 1; }
echo "probe watching $RUN"
for i in $(seq 1 360); do
  grep -q NAVLOOP_START "$RUN/navdriver.log" 2>/dev/null && break
  grep -q "Exception" "$RUN/console.log" 2>/dev/null && { echo PROBE_ABORT_exception; exit 1; }
  sleep 5
done
grep -q NAVLOOP_START "$RUN/navdriver.log" 2>/dev/null || { echo PROBE_ABORT_no_navloop; exit 1; }
echo PROBE_NAVLOOP_READY
sendkey() { printf "%s" "$1" > "/tmp/navq/$(printf "%020d" "$(date +%s%N)")"; }
sleep 5
sendkey ENTER; echo PROBE_SENT_enter; sleep 25
sendkey DUMP; echo PROBE_SENT_dump1; sleep 20
sendkey MENU; echo PROBE_SENT_menu; sleep 25
sendkey DUMP; echo PROBE_SENT_dump2; sleep 20
echo PROBE_DONE

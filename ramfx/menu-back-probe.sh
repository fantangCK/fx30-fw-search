#!/bin/bash
# Run only after visually confirming RAMFX is highlighted in this run.
set -euo pipefail
run=${1:?Usage: menu-back-probe.sh RUN_DIRECTORY}
run=${run%/}
name=${run##*/}
log=$run/navdriver.log
queue=/tmp/navq

abort() { echo "PROBE_ABORT $*" >&2; exit 1; }
healthy() {
  if grep -aqE 'Entering exception monitor\.|Exception>|kernel BUG at mm/slab.c:2984' "$run/console.log"; then
    abort exception
  fi
}
[[ $name == ramfx-native-* && -d $queue && -f $run/console.log ]] || abort invalid_run
grep -qx NAVLOOP_START "$log" || abort no_navloop
if grep -qE '^NAVLOOP_END|^GUEST_EXCEPTION' "$log"; then abort inactive_run; fi
echo "PROBE_RUN $run"

step() {
  local command=$1 success=$2 after reply i edge job
  healthy
  after=$(wc -l < "$log")
  job=$(date +%s%N)
  printf 'RAMFX:%s:%s' "$name" "$command" > "/tmp/.ramfx-probe-$job"
  mv "/tmp/.ramfx-probe-$job" "$queue/$job"
  for ((i=0; i<100; i++)); do
    healthy
    reply=$(tail -n "+$((after + 1))" "$log")
    if grep -qE '^PRESS_FAILED|^GUEST_EXCEPTION|^IMLOG_FAILED|^IMLOG rc [1-9]|^IMLOG rc 0 lines 0 ' <<< "$reply"; then
      abort "$command failed"
    fi
    if grep -qE "$success" <<< "$reply"; then
      if [[ $command != IMLOG ]]; then
        for edge in 1 0; do
          grep -qx "KEY $command $edge rc 0" <<< "$reply" || abort "$command missing edge $edge"
        done
      fi
      return
    fi
    sleep 1
  done
  abort "$command timed out"
}

for key in ENTER MENU LEFT; do
  step "$key" "^DUMPED .*-${key,,}\.ppm$"
  step IMLOG '^IMLOG rc 0 lines [1-9][0-9]* '
done
echo PROBE_DONE

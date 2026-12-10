#!/bin/bash
# Collect evidence from the same explicit run used by the probe.
set -euo pipefail
run=${1:?Usage: menu-back-collect.sh RUN_DIRECTORY}
[[ -f $run/navdriver.log ]] || { echo "Missing run log: $run" >&2; exit 1; }
shopt -s nullglob
echo "===RUN $run"
echo ===IMLOG===
for f in "$run"/imlog-*.txt; do
  case "$f" in *.raw.txt) continue ;; esac
  echo "--- $f"
  cat "$f"
done
echo ===FRAMES===
frames=("$run"/frame-*.ppm)
count=${#frames[@]}
for f in "${frames[@]:count > 8 ? count - 8 : 0}"; do
  sha256sum "$f"
done
echo ===NAVTAIL===
tail -30 "$run/navdriver.log"

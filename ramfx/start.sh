#!/usr/bin/env bash
# Prepare an independent RAMFX test initrd; never replace the baseline.
set -euo pipefail

usage() {
    echo "Usage: bash $0 [--prepare-only] [--stock-control|--layout-probe|--entry-preview|--native-menu] [--thread-probe] [--no-observe] [--no-bootseq] [--power-save-off] [--settle SECONDS]"
}

prepare_only=0
wildcard=1
thread_probe=0
observe=1
bootseq=1
power_save_off=0
prefix=ramfx
mode=runtime
build_args=()
settle=20
while (( $# )); do
    case "$1" in
        --help|-h) usage; exit 0 ;;
        --prepare-only) prepare_only=1; shift ;;
        --stock-control|--layout-probe|--entry-preview|--native-menu|--cp-probe)
            [[ "$mode" == runtime ]] || { usage >&2; exit 2; }
            mode="${1#--}"
            shift ;;
        --thread-probe) thread_probe=1; shift ;;
        --no-thread-probe) thread_probe=0; shift ;; # legacy spelling; probing is already off by default
        --no-observe) observe=0; shift ;;
        --no-bootseq) bootseq=0; shift ;;
        --power-save-off) power_save_off=1; shift ;;
        --settle) [[ $# -ge 2 && "$2" =~ ^([0-9]|[1-5][0-9]|60)$ ]] || { usage >&2; exit 2; }
                  settle="$2"; shift 2 ;;
        *) usage >&2; exit 2 ;;
    esac
done

die() { echo "[FAIL] $*" >&2; exit 1; }
case "$mode" in
    stock-control) wildcard=0; prefix=ramfx-stock ;;
    layout-probe) prefix=ramfx-layout; build_args=(--layout-probe) ;;
    entry-preview) prefix=ramfx-entry; build_args=(--entry-preview) ;;
    native-menu) prefix=ramfx-native; build_args=(--native-menu) ;;
    cp-probe) prefix=ramfx-cpprobe; build_args=(--cp-probe) ;;
esac
(( observe || ! wildcard )) || die "--no-observe is only supported with --stock-control."
(( ! power_save_off || (observe && bootseq) )) || die "--power-save-off requires the observer and bootseq."
here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
analysis=/root/fx30/fx30-qemu/runtime/analysis
source_root="$analysis/menu-root"
[[ $EUID == 0 ]] || die "Run as root inside WSL Ubuntu."
[[ "$(stat -f -c %T "$analysis")" == ext2/ext3 ]] || die "The QEMU workspace must be on WSL ext4."
[[ -f "$source_root/system/vmlinux.bin" && -f "$source_root/simulation/ui-card.fat" ]] ||
    die "The staged FX30 QEMU root or its test card is missing."

if (( ! prepare_only )); then
    exec 9>/tmp/fx30-ramfx.lock
    flock -n 9 || die "A RAMFX launcher is already active."
    if pgrep -x qemu-system-aar >/dev/null ||
       pgrep -f '(^|/)python3? ([^ ]*/)?navdriver[.]py ' >/dev/null; then
        die "QEMU or navdriver is still running. Restart WSL before a new experiment."
    fi
fi

sha_check() { printf '%s  %s\n' "$1" "$2" | sha256sum --check --status || die "SHA-256 mismatch: $2"; }
stock_ap=72d9136ff0ace1a10220f3da354fb61b1b8aa61236b62f5a42d5cbe4afb24883
stock_cp=2877ba56332e9157bfea7610b2ac8561e6edfbea9c26ff8bafa0531f8fe3a247
sha_check "$stock_ap" "$analysis/ui-originals/appFw.so"

cd -- "$analysis"
run="$(mktemp -d "$analysis/menu-runs/$prefix-$(date +%Y%m%d-%H%M%S)-XXXX")"
name="${run##*/}"
initrd="$analysis/$name.cpio"
scratch="$(mktemp -d "$analysis/.ramfx-stage-XXXX")"
cleanup() { rm -r -- "$scratch"; }
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "Preparing $run"
cp -a --reflink=auto -- "$source_root" "$scratch/root"
root="$scratch/root"
if [[ -n "${FX30_DEBUG_OBSERVER:-}" ]]; then
    (( observe )) || die "FX30_DEBUG_OBSERVER requires the observer."
    install -m 0555 -- "$FX30_DEBUG_OBSERVER" "$root/simulation/menu-observe.so"
fi
install -m 0555 "$analysis/ui-originals/appFw.so" "$root/usr/lib/appFw.so"
if ! printf '%s  %s\n' "$stock_cp" "$root/cp/cpapp-b.bin" | sha256sum --check --status; then
    ( cd -- "$scratch"; cpio -id --quiet './cp/cpapp-b.bin' 'cp/cpapp-b.bin' < "$analysis/menu-root.cpio" )
    sha_check "$stock_cp" "$scratch/cp/cpapp-b.bin"
    install -m 0444 "$scratch/cp/cpapp-b.bin" "$root/cp/cpapp-b.bin"
fi
if (( wildcard )); then
    bash "$here/build-ramfx.sh" "${build_args[@]}" "$source_root" "$run/build"
    install -m 0555 "$run/build/ramfx.so" "$root/simulation/ramfx.so"
fi
python3 -B - "$root" "$wildcard" "$thread_probe" "$observe" "$mode" <<'PY'
import sys
from pathlib import Path

root = Path(sys.argv[1])
session = root / "simulation/session.sh"
text = session.read_text()
baseline = 'export LD_PRELOAD="/simulation/menu-observe.so /simulation/file-media-config.so"'
if text.count(baseline) != 1:
    raise SystemExit("Expected one standard QEMU app preload line")
if sys.argv[5] in ("entry-preview", "native-menu", "cp-probe"):
    text = text.replace(baseline, baseline.replace('="/', '="/simulation/ramfx.so /', 1))
elif sys.argv[2] == "1":
    text = text.replace(baseline, baseline[:-1] + ' /simulation/ramfx.so"')
else:
    (root / "simulation/ramfx.so").unlink(missing_ok=True)
if sys.argv[4] == "0":
    text = text.replace(baseline, 'export LD_PRELOAD="/simulation/file-media-config.so"')
if sys.argv[3] == "0":
    probes = [line for line in text.splitlines(keepends=True) if "FX30_THREADS_BEGIN" in line]
    if len(probes) != 1 or "FX30_THREADS_END" not in probes[0] or "/task/" not in probes[0]:
        raise SystemExit("Expected one standard QEMU thread probe")
    text = text.replace(probes[0], "")
session.write_text(text)
for artifact in ("usr/lib/pilot_fx30.so", "simulation/pilotmod-preload.so"):
    (root / artifact).unlink(missing_ok=True)
PY

( cd -- "$root"; find . -path ./pilot -prune -o -print0 | cpio --null -o -H newc --quiet ) > "$scratch/ui.cpio"
[[ "$(head -c 6 "$scratch/ui.cpio")" == 070701 ]] || die "Expected plain newc initrd."
mv -n -- "$scratch/ui.cpio" "$initrd"
[[ ! -e "$scratch/ui.cpio" ]] || die "Initrd path already exists: $initrd"
if (( observe && bootseq )); then
    bootseq_keys='ENTER,DELETE,MENU,UP'
    if (( power_save_off )); then
        for ((i = 0; i < 21; i++)); do
            bootseq_keys+=',DOWN'
        done
        bootseq_keys+=',ENTER,UP,UP,ENTER,UP,ENTER'
    fi
    printf '%s\n' "$bootseq_keys" > "$run/bootseq.txt"
fi
echo "Initrd: $initrd"
echo "Run:    $run"
(( prepare_only )) && exit 0

nav_wildcard=0
[[ "$mode" != runtime ]] || nav_wildcard=1
FX30_NAV_INITRD="$initrd" FX30_NAV_BOOTSEQ="$run/bootseq.txt" FX30_NAV_WILDCARD="$nav_wildcard" \
    setsid nohup python3 -u "$here/../qemu/kit/navdriver.py" "$run" --seconds "$settle" \
    > "$run/navdriver.log" 2>&1 < /dev/null &
echo "Navigator: $run/navdriver.log"
echo "Console:   $run/console.log"
echo "GUEST_EXCEPTION in navdriver.log means boot failed; do not send keys."
if (( observe )); then
    echo "After NAVLOOP_START, use: python3 '$here/../qemu/kit/keypad.py'"
else
    echo "Boot diagnostics only: menu-observe (including simulated OSD) and automatic key replay disabled."
fi
if [[ "$mode" == entry-preview ]]; then
    echo "Entry-only preview: look for RAMFX in Operation Customize. Do not press ENTER on it."
elif [[ "$mode" == native-menu ]]; then
    echo "Native RAMFX: verify the entry is highlighted before pressing ENTER; selecting a setting calls the stock setter."
elif [[ "$mode" == layout-probe ]]; then
    echo "Read-only layout probe: look for FX30_RAMFX_LAYOUT in the guest app log."
elif (( wildcard )); then
    echo "Wildcard controls: python3 '$here/wildcard-menu.py' '$run'"
fi

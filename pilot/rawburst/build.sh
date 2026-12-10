#!/usr/bin/env bash
# Build pilot_rawburst.so for FX30. Mirrors the menu_ui toolchain settings.
# Requires: PILOT_A6700_SYSROOT pointing at the extracted FX30 firmware root
# (the variable name is upstream convention; the FX30 libs live there too).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
UPSTREAM="$ROOT/../upstream"
SYSROOT="${PILOT_A6700_SYSROOT:?set PILOT_A6700_SYSROOT to the extracted firmware root}"
CC="${AARCH64_CC:-aarch64-linux-gnu-gcc}"
MODEL_MACRO="${PILOT_MODEL_MACRO:-PILOT_MODEL_FX30}"
OUT="${1:-$ROOT/build/pilot_rawburst.so}"

TMP="$(mktemp -d /tmp/pilot-rawburst.XXXXXX)"
trap 'rm -rf "$TMP"' EXIT

mkdir -p "$(dirname "$OUT")"
"$CC" -std=c11 -O2 -march=armv8-a -mno-outline-atomics \
    -fno-stack-protector -fPIC -fvisibility=hidden -Wall -Wextra -Werror \
    -D"$MODEL_MACRO" \
    -I "$UPSTREAM/patch" -c "$ROOT/pilot_rawburst.c" \
    -o "$TMP/pilot_rawburst.o"

"$CC" -shared -nostdlib -Wl,-soname,pilot_rawburst.so \
    -Wl,--no-undefined -Wl,--no-as-needed -Wl,--build-id=none \
    -Wl,-z,max-page-size=0x1000 \
    -L"$SYSROOT/lib" -o "$OUT" "$TMP/pilot_rawburst.o" \
    -l:libpthread.so.0 -l:libdl.so.2 -l:libc.so.6 -lgcc

readelf -h "$OUT" | grep -q AArch64
readelf -sW "$OUT" | grep -q pilot_module_init
if readelf -d "$OUT" | grep -q '(TEXTREL)'; then
    echo "text relocation found" >&2
    exit 1
fi
sha256sum "$OUT"
stat -c '%n %s bytes' "$OUT"

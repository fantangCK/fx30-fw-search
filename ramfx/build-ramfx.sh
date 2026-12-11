#!/usr/bin/env bash
# Link against the guest's glibc and libpthread to avoid newer symbol versions.
set -euo pipefail
source=wildcard-fx30.c
defines=()
case "${1:-}" in
    --layout-probe) source=probe-menu.c; shift ;;
    --entry-preview) source=native-menu.c; shift ;;
    --native-menu) source=native-menu.c; defines=(-DRAMFX_SUBMENU); shift ;;
    --cp-probe) source=cp-probe.c; shift ;;
esac
if [ "$#" -ne 2 ]; then
    echo "usage: $0 [--layout-probe|--entry-preview|--native-menu] GUEST_ROOT NEW_OUTPUT_DIRECTORY" >&2
    exit 2
fi

HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
LIB="$(realpath "$1/lib")"
CC="${AARCH64_CC:-aarch64-linux-gnu-gcc}"
test -f "$LIB/libpthread.so.0"
test -f "$LIB/libc.so.6"
libs=(-l:libpthread.so.0 -l:libc.so.6)
if [[ "$source" == native-menu.c ]]; then
    libs=(-l:libdl.so.2 -l:libc.so.6)
fi
if [[ "$source" == cp-probe.c ]]; then
    libs=(-l:libpthread.so.0 -l:libdl.so.2 -l:libc.so.6)
fi

mkdir -- "$2"
out="$2/ramfx.so"
"$CC" -std=c11 -O2 -Wall -Wextra -Werror -fPIC -fvisibility=hidden "${defines[@]}" \
    -fno-stack-protector -mno-outline-atomics -shared -nostdlib -Wl,--no-undefined,-z,max-page-size=0x1000 \
    -Wl,-soname,ramfx.so -o "$out" "$HERE/$source" \
    -L "$LIB" "${libs[@]}"
sha256sum "$out"

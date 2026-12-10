#!/usr/bin/env bash
# Link against the guest's glibc and libpthread to avoid newer symbol versions.
set -euo pipefail
if [ "$#" -ne 2 ]; then
    echo "usage: $0 GUEST_ROOT NEW_OUTPUT_DIRECTORY" >&2
    exit 2
fi

HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
LIB="$(realpath "$1/lib")"
CC="${AARCH64_CC:-aarch64-linux-gnu-gcc}"
test -f "$LIB/libpthread.so.0"
test -f "$LIB/libc.so.6"

mkdir -- "$2"
out="$2/wildcard-fx30.so"
"$CC" -std=c11 -O2 -Wall -Wextra -Werror -fPIC -fvisibility=hidden \
    -fno-stack-protector -shared -nostdlib -Wl,--no-undefined \
    -Wl,-soname,wildcard-fx30.so -o "$out" "$HERE/wildcard-fx30.c" \
    -L "$LIB" -l:libpthread.so.0 -l:libc.so.6
sha256sum "$out"

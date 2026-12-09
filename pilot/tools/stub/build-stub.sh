#!/bin/bash
# Build minimal pilot_fx30.so stub. Must run in WSL (rule: never cross-compile
# camera binaries from MSYS2 -- .interp trap). Output is glibc-independent.
set -euo pipefail
cd "$(dirname "$0")"
aarch64-linux-gnu-gcc -O2 -fPIC -shared -nostdlib -ffreestanding \
    -fno-stack-protector -fno-unwind-tables -fno-asynchronous-unwind-tables \
    -Wl,-z,noexecstack -Wl,--build-id=none \
    pilot_fx30_stub.c -o pilot_fx30.so
echo "== file =="
file pilot_fx30.so 2>/dev/null || true
echo "== dynamic deps (must be empty) =="
aarch64-linux-gnu-readelf -d pilot_fx30.so | grep NEEDED || echo "no NEEDED entries - good"
echo "== exports =="
aarch64-linux-gnu-nm -D pilot_fx30.so | grep pilot_fx30 || true

#!/usr/bin/env python3
"""Reproduce the real-device FX30 Pilot binaries from the archived originals.

The QEMU binaries intentionally use 8.3-compatible modules.jsn/config.jsn
names.  Real exFAT SD cards and the upstream Pilot deploy tooling use the
official lowercase modules.json/config.json names instead, so the real-device
module is rebuilt from the original release binary and only the functional
menu fixes are copied over.

The AP writer is not built by this script because it requires an AArch64 cross
compiler; the exact command is documented in README.md.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

BASE = Path(__file__).resolve().parent
REAL = BASE / "real"

EXPECTED_FRAMEWORK = "bd796fb4ea859c88ae7c38a6b8c5f2e827d726bad122364d37539e70c23783b1"
EXPECTED_MENU = "94f8d41ebfd587156f14f4f08320cfaf19044ea4bad2cdfa9a58f8dd9cb42a08"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_framework() -> bytes:
    data = bytearray((BASE / "pilot_fx30.orig.so").read_bytes())
    if data[0x65C8:0x65CC].hex() != "802e00b4":
        raise RuntimeError("framework model-check pre-image mismatch at 0x65c8")
    data[0x65C8:0x65CC] = bytes.fromhex("1f2003d5")
    if data.find(b"modules.json") < 0 or data.find(b"modules.jsn") >= 0:
        raise RuntimeError("framework filename-string pre-image mismatch")
    return bytes(data)


def build_menu_module() -> bytes:
    original = (BASE / "pilot_menu_ui_fx30.orig.so").read_bytes()
    filename_patched = (BASE / "pilot_menu_ui_fx30.so").read_bytes()
    qemu_vistpl = (BASE / "pilot_menu_ui_fx30_slot100_vistpl.so").read_bytes()
    if not (len(original) == len(filename_patched) == len(qemu_vistpl)):
        raise RuntimeError("menu module input sizes differ")

    functional_positions = [
        index
        for index, (before, after) in enumerate(zip(filename_patched, qemu_vistpl))
        if before != after
    ]
    if len(functional_positions) != 21:
        raise RuntimeError(f"unexpected functional patch byte count: {len(functional_positions)}")

    output = bytearray(original)
    for index in functional_positions:
        output[index] = qemu_vistpl[index]

    result = bytes(output)
    if result.find(b"modules.json") < 0 or result.find(b"config.json") < 0:
        raise RuntimeError("real menu module lost official long filenames")
    if result.find(b"modules.jsn") >= 0 or result.find(b"config.jsn") >= 0:
        raise RuntimeError("real menu module accidentally contains QEMU short filenames")
    return result


def main() -> int:
    REAL.mkdir(exist_ok=True)
    outputs = {
        REAL / "pilot_fx30.so": (build_framework(), EXPECTED_FRAMEWORK),
        REAL / "pilot_menu_ui.so": (build_menu_module(), EXPECTED_MENU),
    }
    for path, (data, expected) in outputs.items():
        digest = sha256(data)
        if digest != expected:
            raise RuntimeError(f"{path.name}: sha256 mismatch: {digest}")
        path.write_bytes(data)
        print(f"{path}: {len(data)} bytes sha256={digest}")
    print("real-device framework/module artifacts reproduced")
    print("AP writer must be cross-built separately; see README.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

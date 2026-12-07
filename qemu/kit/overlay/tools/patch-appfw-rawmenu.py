#!/usr/bin/env python3
"""Offline FX30 RAW File Type menu exposure patch builder (equal-length).

Derived from the static evidence chain in docs/04/05 and the upstream
hidden-menu scan. The patch mirrors the product-8 row set of the original
menu (Uncompressed / Lossless Comp / Compressed): it flips the whole-parameter
support byte for param 0x387, the parent-record product column byte, and the
three leaf-record product column bytes. Everything else - original callbacks,
validity logic, runtime inhibition - stays untouched.

Iteration-1 scope decisions (documented in docs/08):
- only the 0x387 group; the 0x38d/0x393 slot groups keep original gating
- Lossless Comp L/M/S rows stay hidden (high-resolution-body rows)
- duplicate Compressed row 0x10 (product-6 row) must NOT be flipped, or the
  menu would show two Compressed entries

This tool only reads/writes local files. It never touches a camera.
"""

import argparse
from bisect import bisect_left
import hashlib
import json
import struct
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
for candidate in (REPO_ROOT / "qemu" / "workspace" / "fx30-qemu" / "tools",
                  REPO_ROOT / "reference" / "fx30-qemu" / "tools"):
    if (candidate / "fx30_elf.py").exists():
        sys.path.insert(0, str(candidate))
        break

from fx30_elf import Elf, RELA  # noqa: E402

APPFW_SHA256 = "72d9136ff0ace1a10220f3da354fb61b1b8aa61236b62f5a42d5cbe4afb24883"
APPFW_SIZE = 79_032_104
PROFILE = "appfw-native-rawmenu-v1"
FX30_PRODUCT_COLUMN = 7
MENU_FILE_DELTA = 0x10000

# param 0x387 group (main RAW File Type menu records)
PARENT = 0x4406848
ROWS = {
    "uncompressed": 0x43EB038,   # id 0xa, model value 0
    "lossless": 0x43EB0D0,       # id 0xb, model value 1
    "compressed": 0x43EB330,     # id 0xf, model value 5
}
ROW_IDS = {"uncompressed": 0xA, "lossless": 0xB, "compressed": 0xF}
ROW_VALUES = {"uncompressed": 0, "lossless": 1, "compressed": 5}
ROW_VALIDITY = {"uncompressed": 0x1E31268, "lossless": 0x1E31230, "compressed": 0x1E31150}
PARAM_SUPPORT = 0x37E0894  # (0x387, 0) entry value byte; VA == FILE in this LOAD

# reference-only rows that must stay hidden in this profile
NEGATIVE_ROWS = {
    "lossless_l": 0x43EB168,
    "lossless_m": 0x43EB200,
    "lossless_s": 0x43EB298,
    "compressed_dup": 0x43EB3C8,
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def patch_bytes(source, expected_sha256=APPFW_SHA256):
    source = bytes(source)
    if expected_sha256 is not None:
        require(hashlib.sha256(source).hexdigest() == expected_sha256,
                "appFw source identity mismatch")
    require(len(source) == APPFW_SIZE, "truncated or wrong-size appFw")
    elf = Elf(source)
    require(elf.e[2] == 183, "requires the original AArch64 appFw")

    def read(va, fmt):
        return struct.unpack_from(fmt, source, elf.file_offset(va, struct.calcsize(fmt)))

    def off(va):
        return elf.file_offset(va)

    # ---- structural identity checks -------------------------------------
    require(off(PARENT) == PARENT - MENU_FILE_DELTA, "parent FILE/VA mapping mismatch")
    require(read(PARENT + 0x34, "<I")[0] >= 3, "parent item count implausible")
    require(read(PARENT + 0x44, "<I") == (0x387,), "parent parameter mismatch")
    # parent callbacks: display/getter/setter/command are the audited originals
    require(read(PARENT + 0x50, "<Q") == (0x1DE42D0,), "parent display callback mismatch")
    require(read(PARENT + 0x58, "<Q") == (0x1E312A0,), "parent getter mismatch")
    require(read(PARENT + 0x60, "<Q") == (0x1E48E90,), "parent setter mismatch")

    for name, row in ROWS.items():
        require(read(row, "<I") == (ROW_IDS[name],), f"{name} row id mismatch")
        require(read(row + 0x40, "<III")[:2] == (ROW_VALUES[name], 0x387),
                f"{name} row value/parameter mismatch")
        require(read(row + 0x38, "<Q") == (0x1E34708,), f"{name} display callback not constant-true")
        require(read(row + 0x78, "<Q") == (ROW_VALIDITY[name],), f"{name} validity callback mismatch")
    for name, row in NEGATIVE_ROWS.items():
        require(read(row + 0x40, "<III")[:1][0] in (2, 3, 4, 5), f"{name} negative row drifted")

    require(read(PARAM_SUPPORT - 4, "<II") == (0x387, 0),
            "whole-parameter support entry mismatch")

    # ---- gate byte collection -------------------------------------------
    gates = []

    def gate(category, va, parameter, value=None):
        offset = off(va)
        require(source[offset] == 0, "product gate is not pristine: " + hex(va))
        gates.append({"category": category, "va": hex(va), "file_offset": hex(offset),
                      "parameter_id": hex(parameter), "model_value": value,
                      "before": "00", "after": "01"})

    gate("whole_parameter_support", PARAM_SUPPORT, 0x387)
    gate("parent_visibility", PARENT + 0x2B + FX30_PRODUCT_COLUMN, 0x387)
    for name, row in ROWS.items():
        gate("leaf_visibility_" + name, row + 0x1B + FX30_PRODUCT_COLUMN, 0x387, ROW_VALUES[name])

    gate_vas = sorted(int(entry["va"], 16) for entry in gates)
    require(len(gates) == len(set(gate_vas)) == 5, "unexpected product gate count")

    # no active R_AARCH64_RELATIVE relocation may overlap a patched byte
    for slot, kind, target in RELA.iter_unpack(elf.rela_bytes):
        index = bisect_left(gate_vas, slot)
        require(index == len(gate_vas) or gate_vas[index] >= slot + 8,
                "relocation overwrites a product gate")

    output = bytearray(source)
    for entry in gates:
        output[int(entry["file_offset"], 16)] = 1
    changed = [index for index, (before, after) in enumerate(zip(source, output)) if before != after]
    require(changed == sorted(int(entry["file_offset"], 16) for entry in gates),
            "patch escaped the approved bytes")
    # negative control: hidden rows untouched
    for row in NEGATIVE_ROWS.values():
        require(output[off(row + 0x1B + FX30_PRODUCT_COLUMN)] == 0,
                "negative-control row was modified")
    require(output[off(0x37E089C)] == 0 and output[off(0x37E08A4)] == 0,
            "slot support bytes must stay pristine in this profile")

    audit = {
        "profile": PROFILE,
        "source_sha256": hashlib.sha256(source).hexdigest(),
        "output_sha256": hashlib.sha256(output).hexdigest(),
        "changed_file_offsets": [hex(index) for index in changed],
        "gates": gates,
        "product_column": FX30_PRODUCT_COLUMN,
        "row_set": "product-8 mirror: uncompressed/lossless/compressed",
        "deferred": ["param 0x38d/0x393 slot groups", "lossless L/M/S rows",
                     "runtime per-value validity bytes (observed in VM, not patched)"],
        "runtime_exclusion_preserved": True,
        "resources_preserved": True,
        "original_callbacks_preserved": True,
        "selectable_verified": False,
        "capture_verified": False,
    }
    return bytes(output), audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--manifest", default=None)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    source = Path(args.input)
    out = Path(args.output)
    if out.exists() and not args.force:
        print("[FAIL] output exists; use --force", flush=True)
        return 1
    try:
        patched, audit = patch_bytes(source.read_bytes())
    except (ValueError, KeyError, struct.error) as exc:
        print(f"[FAIL] {exc}", flush=True)
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(patched)
    if out.read_bytes() != patched:
        print("[FAIL] derived appFw.so readback mismatch", flush=True)
        return 1
    if args.manifest:
        Path(args.manifest).write_text(json.dumps(audit, indent=2, ensure_ascii=False) + "\n",
                                       encoding="utf8")
    print(f"[OK] wrote {out}")
    print(f"[OK] output sha256={audit['output_sha256']}")
    print(f"[OK] changed bytes: {len(audit['changed_file_offsets'])}")
    for entry in audit["gates"]:
        print(f"  {entry['category']}: {entry['file_offset']} 00 -> 01")
    return 0


if __name__ == "__main__":
    sys.exit(main())

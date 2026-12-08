#!/usr/bin/env python3
"""Offline FX30 RAW File Type menu exposure patch builder v2 (equal-length).

v2 iteration: extends the v1 single-slot patch to all three RAW File Type
slot-parameter groups (0x387 / 0x38d / 0x393). Rationale: the FX30 consolidated
cinema menu does not document which slot the stills quality page binds; v1
patched only 0x387 and the entry did not appear (QEMU rawauto233032 evidence).
Each slot gets the same 5-byte treatment: whole-parameter support byte, parent
product-column byte, and three leaf product-column bytes (Uncompressed /
Lossless Comp / Compressed). Lossless Comp L/M/S rows and the duplicate
product-6 Compressed rows stay hidden in every slot.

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
                  REPO_ROOT / "reference" / "fx30-qemu" / "tools",
                  Path(__file__).resolve().parent):
    if (candidate / "fx30_elf.py").exists():
        sys.path.insert(0, str(candidate))
        break

from fx30_elf import Elf, RELA  # noqa: E402

APPFW_SHA256 = "72d9136ff0ace1a10220f3da354fb61b1b8aa61236b62f5a42d5cbe4afb24883"
APPFW_SIZE = 79_032_104
PROFILE = "appfw-native-rawmenu-v2"
FX30_PRODUCT_COLUMN = 7
MENU_FILE_DELTA = 0x10000

# slot parameter groups: parent VA, parent display callback, support byte VA,
# rows keyed by type -> (row VA, row id, model value, validity callback)
SLOTS = {
    0x387: {
        "parent": 0x4406848, "parent_display": 0x1DE42D0, "support": 0x37E0894,
        "rows": {
            "uncompressed": (0x43EB038, 0x0A, 0, 0x1E31268),
            "lossless":     (0x43EB0D0, 0x0B, 1, 0x1E31230),
            "compressed":   (0x43EB330, 0x0F, 5, 0x1E31150),
        },
    },
    0x38D: {
        "parent": 0x44072A0, "parent_display": 0x1E339CC, "support": 0x37E089C,
        "rows": {
            "uncompressed": (0x43F4408, 0x26, 0, 0x1E30CF0),
            "lossless":     (0x43F44A0, 0x27, 1, 0x1E30CB8),
            "compressed":   (0x43F4700, 0x2B, 5, 0x1E30BD8),
        },
    },
    0x393: {
        "parent": 0x4407340, "parent_display": 0x1DE4310, "support": 0x37E08A4,
        "rows": {
            "uncompressed": (0x43F4830, 0x42, 0, 0x1E304D8),
            "lossless":     (0x43F48C8, 0x43, 1, 0x1E304A0),
            "compressed":   (0x43F4B28, 0x47, 5, 0x1E303C0),
        },
    },
}

# reference-only rows that must stay hidden in this profile (all slots):
# lossless L/M/S resolution variants + duplicate product-6 compressed rows
NEGATIVE_ROWS = {
    "387_lossless_l": 0x43EB168, "387_lossless_m": 0x43EB200,
    "387_lossless_s": 0x43EB298, "387_compressed_dup": 0x43EB3C8,
    "38d_lossless_l": 0x43F4538, "38d_lossless_m": 0x43F45D0,
    "38d_lossless_s": 0x43F4668, "38d_compressed_dup": 0x43F4798,
    "393_lossless_l": 0x43F4960, "393_lossless_m": 0x43F49F8,
    "393_lossless_s": 0x43F4A90, "393_compressed_dup": 0x43F4BC0,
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
    for param, slot in SLOTS.items():
        parent = slot["parent"]
        require(off(parent) == parent - MENU_FILE_DELTA, hex(param) + " parent FILE/VA mapping mismatch")
        require(read(parent + 0x34, "<I")[0] >= 3, hex(param) + " parent item count implausible")
        require(read(parent + 0x44, "<I") == (param,), hex(param) + " parent parameter mismatch")
        require(read(parent + 0x50, "<Q") == (slot["parent_display"],),
                hex(param) + " parent display callback mismatch")
        for name, (row, row_id, value, validity) in slot["rows"].items():
            tag = hex(param) + " " + name
            require(read(row, "<I") == (row_id,), tag + " row id mismatch")
            require(read(row + 0x40, "<III")[:2] == (value, param), tag + " row value/parameter mismatch")
            require(read(row + 0x38, "<Q") == (0x1E34708,), tag + " display callback not constant-true")
            require(read(row + 0x78, "<Q") == (validity,), tag + " validity callback mismatch")
        require(read(slot["support"] - 4, "<II") == (param, 0),
                hex(param) + " whole-parameter support entry mismatch")
    for name, row in NEGATIVE_ROWS.items():
        require(read(row + 0x40, "<III")[:1][0] in (2, 3, 4, 5), name + " negative row drifted")

    # ---- gate byte collection -------------------------------------------
    gates = []

    def gate(category, va, parameter, value=None):
        offset = off(va)
        require(source[offset] == 0, "product gate is not pristine: " + hex(va))
        gates.append({"category": category, "va": hex(va), "file_offset": hex(offset),
                      "parameter_id": hex(parameter), "model_value": value,
                      "before": "00", "after": "01"})

    for param, slot in SLOTS.items():
        gate("whole_parameter_support_" + hex(param), slot["support"], param)
        gate("parent_visibility_" + hex(param), slot["parent"] + 0x2B + FX30_PRODUCT_COLUMN, param)
        for name, (row, row_id, value, validity) in slot["rows"].items():
            gate("leaf_visibility_" + hex(param) + "_" + name,
                 row + 0x1B + FX30_PRODUCT_COLUMN, param, value)

    gate_vas = sorted(int(entry["va"], 16) for entry in gates)
    require(len(gates) == len(set(gate_vas)) == 15, "unexpected product gate count")

    # no active R_AARCH64_RELATIVE relocation may overlap a patched byte
    for slot_va, kind, target in RELA.iter_unpack(elf.rela_bytes):
        index = bisect_left(gate_vas, slot_va)
        require(index == len(gate_vas) or gate_vas[index] >= slot_va + 8,
                "relocation overwrites a product gate")

    output = bytearray(source)
    for entry in gates:
        output[int(entry["file_offset"], 16)] = 1
    changed = [index for index, (before, after) in enumerate(zip(source, output)) if before != after]
    require(changed == sorted(int(entry["file_offset"], 16) for entry in gates),
            "patch escaped the approved bytes")
    # negative control: hidden rows untouched in every slot
    for row in NEGATIVE_ROWS.values():
        require(output[off(row + 0x1B + FX30_PRODUCT_COLUMN)] == 0,
                "negative-control row was modified")

    audit = {
        "profile": PROFILE,
        "source_sha256": hashlib.sha256(source).hexdigest(),
        "output_sha256": hashlib.sha256(output).hexdigest(),
        "changed_file_offsets": [hex(index) for index in changed],
        "gates": gates,
        "product_column": FX30_PRODUCT_COLUMN,
        "row_set": "product-8 mirror x3 slots: uncompressed/lossless/compressed",
        "deferred": ["lossless L/M/S rows",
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

#!/usr/bin/env python3
"""Inspect the FX30 CP Lmat registry without writing to the image or camera."""

import argparse
import hashlib
import json
import struct
from pathlib import Path

CP_BASE = 0x108000
CP_SIZE = 17_220_776
CP_SHA = {
    "2877ba56332e9157bfea7610b2ac8561e6edfbea9c26ff8bafa0531f8fe3a247": "stock",
    "fc4cda0ea998e3f8a11563198415e8a20884edebf12ad052b408be8d2ea48226": "pilot",
}
REGISTRY = 0xC73248
LMAT = (0x02A4000D, 0x013298C8, 0x7000)
CHROMA = (0x02A40001, 0x013273C8, 0x2000)
SLOT_BYTES = 48 * 6 * 2


def inspect_cp(image):
    sha = hashlib.sha256(image).hexdigest()
    if len(image) != CP_SIZE or sha not in CP_SHA:
        raise ValueError("unrecognized FX30 CP image size or SHA-256")
    tables = {}
    for name, va, record in (("lmat", REGISTRY, LMAT), ("chroma", REGISTRY - 0x90, CHROMA)):
        offset = va - CP_BASE
        if struct.unpack_from("<III", image, offset) != record:
            raise ValueError(f"{name} registry mismatch")
        param, data_va, length = record
        tables[name] = {
            "id": hex(param), "registry_va": hex(va), "registry_file_offset": hex(offset),
            "data_va": hex(data_va), "size": length,
        }
    return {"sha256": sha, "image": CP_SHA[sha], "tables": tables,
            "slot_mapping_verified": False, "filter_output_verified": False}


def render_profile(address, snapshot):
    _, start, length = LMAT
    if address % 2 or not start <= address <= start + length - SLOT_BYTES:
        raise ValueError("slot must be aligned and contained in the FX30 Lmat table")
    if len(snapshot) != SLOT_BYTES or not any(snapshot):
        raise ValueError("expected a nonzero 576-byte stock slot capture")
    coefficients = struct.unpack("<288h", snapshot)
    rows = ["    " + ", ".join(map(str, coefficients[i:i + 6])) + ","
            for i in range(0, len(coefficients), 6)]
    return "\n".join([
        "/* Operator-supplied CP slot mapping; not established by this tool. */",
        f"/* Stock slot SHA-256: {hashlib.sha256(snapshot).hexdigest()} */",
        f"#define LOOK_SLOT_VA {address:#010x}u",
        "static const int16_t look_stock[48 * 6] = {",
        *rows,
        "};",
        "",
    ])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, help="local FX30 cpapp-b.bin")
    parser.add_argument("--verified-slot-va", type=lambda x: int(x, 0),
                        help="independently verified CP virtual address of an active FX30 slot")
    parser.add_argument("--stock-slot", type=Path, help="local 576-byte stock CP RAM capture")
    parser.add_argument("--profile-out", type=Path, help="new header path for the experimental build")
    args = parser.parse_args()
    profile_args = (args.verified_slot_va, args.stock_slot, args.profile_out)
    if any(x is not None for x in profile_args) and not all(x is not None for x in profile_args):
        parser.error("--verified-slot-va, --stock-slot and --profile-out must be used together")
    try:
        with args.image.open("rb") as stream:
            result = inspect_cp(stream.read(CP_SIZE + 1))
        if args.profile_out is not None:
            with args.stock_slot.open("rb") as stream:
                header = render_profile(args.verified_slot_va, stream.read(SLOT_BYTES + 1))
            with args.profile_out.open("x", encoding="ascii") as stream:
                stream.write(header)
            result["experimental_profile"] = str(args.profile_out)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"[FAIL] {exc}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

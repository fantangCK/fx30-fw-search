#!/usr/bin/env python3
"""Validate the stock FX30 6.01 Custom Key route without loading a guest."""

import argparse
import hashlib
from pathlib import Path
import struct


STOCK_SHA = "72d9136ff0ace1a10220f3da354fb61b1b8aa61236b62f5a42d5cbe4afb24883"
RW_BIAS = 0x10000
PARENT = 0x3D340D0
CUSTOM_KEY = 0x43C1EF0
PAGE_277 = 0x3D45138
PAGE_STRIDE = 0x58


def expect(actual, expected, label):
    if actual != expected:
        raise SystemExit(f"{label}: expected {expected!r}, got {actual!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("appfw", type=Path, help="original FX30 6.01 appFw.so")
    image = parser.parse_args().appfw.read_bytes()
    expect(hashlib.sha256(image).hexdigest(), STOCK_SHA, "appFw SHA-256")

    def read(va, fields):
        return struct.unpack_from("<" + fields, image, va - RW_BIAS)

    group, _, count, _ = read(PARENT, "4I")
    expect((group, count), (0x2F, 12), "Operation Customize group and count")
    expect(read(PARENT + 0x10 + count * 24, "3Q"), (0, 0, 0), "next page row")
    gid, setting, nonsetting = read(PARENT + 0x10 + 24, "3Q")
    expect((gid, setting, nonsetting), (0x27A, 0, CUSTOM_KEY), "Custom Key row")
    expect(read(0x48137A0, "Q"), (CUSTOM_KEY,), "second stock reference")
    flat, = read(0x47543B0, "Q")
    expect(flat, 0x48123D0, "non-setting lookup array")
    expect(read(flat + gid * 8, "Q"), (CUSTOM_KEY,), "gid lookup of Custom Key")
    # Native lookup: load the GOT pointer, then index with signed gid * 8.
    expect(struct.unpack_from("<2I", image, 0x1DBCED4),
           (0xF941D800, 0xF861D800), "native lookup instructions")
    print(f"non-setting lookup={0x1DBCEC0:#x} got={0x47543B0:#x} "
          f"array={flat:#x} slot={flat + gid * 8:#x}")
    screen, = read(nonsetting + 0x0C, "I")
    expect(screen, 0x28C, "Custom Key screen")
    for sid, view, ctrl in ((0x277, 0x212F288, 0x20067E4),
                            (screen, 0x210A1F0, 0x2013108)):
        va = PAGE_277 + (sid - 0x277) * PAGE_STRIDE
        expect(read(va, "2Q"), (view, ctrl), f"screen {sid:#x} factories")
        expect(read(va + 0x20, "I"), (sid,), f"screen {sid:#x} ID")
        print(f"screen={sid:#x} entry={va:#x} view={view:#x} ctrl={ctrl:#x}")
    table, = read(0x4706F30, "Q")
    expect(table, 0x4646CB8, "0x277 controller vtable pointer")
    expect(read(table + 0x10, "Q"), (0x259B7EC,), "primary vtable slot 0")
    expect(read(table + 0x20, "Q"), (0x259B69C,), "primary vtable slot 2")
    print(f"Custom Key gid={gid:#x} desc={nonsetting:#x} opens screen={screen:#x}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Validate stock FX30 6.01 menu anchors without loading a guest."""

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
STATE_COUNT = 0x4B8
STATUS_GID = 0x1FC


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
    expect(read(flat + 0x4B7 * 8, "Q"), (0,), "candidate group descriptor slot")
    expect(read(0x4759AD0, "Q"), (0x3D27E88,), "menu table GOT")
    expect(read(0x46FA2E8, "Q"), (0x3D37850,), "page factory table GOT")
    expect(read(0x471BAE8, "Q"), (0x78A7EE0,), "companion state table GOT")
    # State initializer walks 0x25c0 bytes of pointer slots and advances the
    # companion table by 0x18 each iteration (ends immediately before 0x78af020).
    expect(struct.unpack_from("<I", image, 0x1DD1618),
           (0xD284B805,), "stock state initializer pointer span")
    expect(struct.unpack_from("<4I", image, 0x1DD167C),
           (0x91002042, 0x91006000, 0xEB05005F, 0x54FFFD61), "state initializer loop")
    expect(read(0x478C5C8, "Q"), (0x78A7EE0 + STATE_COUNT * 0x18,),
           "neighbor beyond state records")
    expect(read(0x4783120, "Q"), (flat - STATE_COUNT * 8,), "setting lookup array")
    expect(read(0x43A8180 + 0x44, "I"), (16,), "stock list row count")
    expect(read(0x43A8180 + 0x50, "I4xQ"), (STATUS_GID, 0x43A5F40),
           "stock 0x277 first row token and presentation template")
    expect(read(flat - STATE_COUNT * 8 + STATUS_GID * 8, "Q"),
           (0x43A5F40,), "status token stock setting slot (left untouched)")
    expect(read(flat + STATUS_GID * 8, "Q"), (0,), "status token nonsetting slot")
    expect(read(0x43A5F40 + 0x9C, "I"), (0x4BA,), "stock list context wildcard")
    expect(read(0x43A5F40, "I"), (0x021C62B0,), "stock renderer label RID")
    expect(read(0x43A5F40 + 0x38, "Q"), (0x43BC158,), "stock renderer value rows")
    for index, rids in enumerate(((0x0204E07C, 0x021C7C6C), (0x0204E6D8, 0x021C7C6D))):
        expect(read(0x43BC15C + index * 0x98, "I4xI"), rids, "stock renderer value RIDs")
    expect(struct.unpack_from("<4I", image, 0x1DD2824),
           (0xB9409C00, 0x7112E81F, 0x7A411004, 0x1A9F17E0), "list context filter")
    expect(read(0x4714E28, "Q"), (0x44D14A0,), "native list layout")
    # Native lookup: load the GOT pointer, then index with signed gid * 8.
    expect(struct.unpack_from("<2I", image, 0x1DBCED4),
           (0xF941D800, 0xF861D800), "native lookup instructions")
    print(f"non-setting lookup={0x1DBCEC0:#x} got={0x47543B0:#x} "
          f"array={flat:#x} slot={flat + gid * 8:#x}")
    screen, = read(nonsetting + 0x0C, "I")
    expect(screen, 0x28C, "Custom Key screen")
    for sid, view, ctrl in ((0x277, 0x212F288, 0x20067E4),
                            (0x1A8, 0x216C2BC, 0x1F85C88),
                            (screen, 0x210A1F0, 0x2013108)):
        va = PAGE_277 + (sid - 0x277) * PAGE_STRIDE
        expect(read(va, "2Q"), (view, ctrl), f"screen {sid:#x} factories")
        expect(read(va + 0x20, "I"), (sid,), f"screen {sid:#x} ID")
        print(f"screen={sid:#x} entry={va:#x} view={view:#x} ctrl={ctrl:#x}")
    table, = read(0x4706F30, "Q")
    expect(table, 0x4646CB8, "0x277 controller vtable pointer")
    expect(read(table + 0x10, "Q"), (0x259B7EC,), "primary vtable slot 0")
    expect(read(table + 0x20, "Q"), (0x259B69C,), "primary vtable slot 2")
    expect(read(table + 0x28, "Q"), (0x259B05C,), "primary vtable slot 3")
    expect(read(0x4799DC0, "Q"), (0x259B274,), "list confirm handler")
    expect(read(0x473E4A8, "Q"), (0x259B438,), "list alternate activation handler")
    print(f"state count={STATE_COUNT:#x} stride=0x18; native list token={STATUS_GID:#x}")
    print(f"Custom Key gid={gid:#x} desc={nonsetting:#x} opens screen={screen:#x}")


if __name__ == "__main__":
    main()

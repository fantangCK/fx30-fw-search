#!/usr/bin/env python3
"""Offline appFw.so burst-menu patch helper.

This tool only reads/writes local files. It does not deploy anything to the camera.
"""

import argparse
import hashlib
import sys
from pathlib import Path

PATCH_OFFSETS = [
    0x37A963C,
    0x37E0CD4,
    0x4315DB2,
    0x4373295,
    0x43732E5,
    0x4373335,
    0x4373385,
]
EXPECTED_SIZE = 79_032_104
ORIG_SHA256 = "72d9136ff0ace1a10220f3da354fb61b1b8aa61236b62f5a42d5cbe4afb24883"
PATCHED_SHA256 = "ab0333be5f3b467ea80ed0b6eb1aa635b7103a10f5c18710941e5a2ff8b79886"


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def load(path):
    data = Path(path).expanduser().read_bytes()
    print(f"file: {path}")
    print(f"size: {len(data)} sha256={sha256(data)}")
    return data


def print_status(data):
    print("burst-menu patch bytes:")
    for off in PATCH_OFFSETS:
        print(f"  0x{off:X}: {data[off]:02x}")
    if len(data) != EXPECTED_SIZE:
        print(f"[WARN] unexpected size; expected {EXPECTED_SIZE}")
    digest = sha256(data)
    if digest == ORIG_SHA256:
        print("[OK] matches known unpatched appFw.so")
    elif digest == PATCHED_SHA256:
        print("[OK] matches known patched appFw.so")
    else:
        print("[WARN] hash does not match the known FX30 appFw.so images")


def command_inspect(args):
    data = load(args.input)
    print_status(data)
    return 0


def command_write(args, target):
    data = bytearray(load(args.input))
    expected = 1 - target
    bad = [off for off in PATCH_OFFSETS if data[off] not in (0, 1)]
    if bad:
        raise RuntimeError("patch offsets contain non-boolean values: " + ", ".join(hex(x) for x in bad))
    already = all(data[off] == target for off in PATCH_OFFSETS)
    if already:
        print("[OK] input already has the requested patch state")
    for off in PATCH_OFFSETS:
        data[off] = target

    out = Path(args.output).expanduser()
    if out.exists() and not args.force:
        raise RuntimeError(f"output exists: {out}; use --force")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    digest = sha256(data)
    print(f"[OK] wrote: {out}")
    print(f"[OK] output sha256={digest}")
    if target == 1 and digest != PATCHED_SHA256:
        print("[WARN] output does not match the upstream validated patched hash")
    if target == 0 and digest != ORIG_SHA256:
        print("[WARN] output does not match the upstream original hash")
    return 0


def command_plan(_args):
    print("High-risk firmware menu-injection chain:")
    print("  1. build or verify patched appFw.so offline")
    print("  2. preserve original appFw.so and full recovery materials")
    print("  3. deploy through Jiritsu/libJit SET_FILE chain")
    print("  4. clear WBI before cold boot")
    print("  5. verify menu after battery-removal cold boot")
    print("")
    print("Current tool scope: offline inspect/patch only. Camera deployment is not exposed yet.")
    print("Validated upstream burst-menu offsets:")
    for off in PATCH_OFFSETS:
        print(f"  0x{off:X}: 00 -> 01")
    return 0


def command_raw_plan(_args):
    print("RAW settings menu visibility status:")
    print("  A QEMU-verified 15-byte v2 appFw patch exists (three slots: 0x387/0x38d/0x393).")
    print("  Use qemu/kit/overlay/tools/patch-appfw-rawmenu.py or tools/patch_appfw_rawmenu.py offline.")
    print("  QEMU verified menu visibility and lossless selection; capture remains unverified.")
    print("  PDT RAW type injection is a separate route and does not require this menu patch.")
    print("  No camera deployment is exposed for this feature; firmware deployment requires WBI cleanup.")
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description="Offline appFw burst-menu patch helper")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("plan", help="print the high-risk injection chain and current scope")
    p.set_defaults(func=command_plan)

    p = sub.add_parser("raw-plan", help="print RAW menu visibility research status")
    p.set_defaults(func=command_raw_plan)

    p = sub.add_parser("inspect", help="inspect a local appFw.so")
    p.add_argument("input")
    p.set_defaults(func=command_inspect)

    for name, target in [("patch", 1), ("revert", 0)]:
        p = sub.add_parser(name, help=f"write a local appFw copy with patch bytes set to {target}")
        p.add_argument("input")
        p.add_argument("output")
        p.add_argument("--force", action="store_true")
        p.set_defaults(func=lambda args, target=target: command_write(args, target))
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(f"[FAIL] {exc}", flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())

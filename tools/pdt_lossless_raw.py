#!/usr/bin/env python3
"""FX30 PDT lossless RAW experiment tool.

Writes the BK4/PDT settings container only. It does not modify firmware
partitions and does not use FORMAT or FIRMUP commands.
"""

import argparse
import os
import sys
from pathlib import Path

from pdt_common import (
    check_environment,
    fail,
    ok,
    open_checked_session,
    patch_offsets,
    print_cold_boot_steps,
    read_pdt,
    read_pdt_status,
    save_snapshot,
    step,
    validate_blob,
    warn,
    write_and_verify,
)

TARGET_ARRAY_OFFSETS = range(0x913A4, 0x913A8)
ACTIVE_TARGET_OFFSET = 0x913A4


def target_bytes(blob):
    return bytes(blob[o] for o in TARGET_ARRAY_OFFSETS)


def decode_raw_type(value):
    names = {
        0: "uncompressed",
        1: "lossless",
        2: "lossless L",
        3: "lossless M",
        4: "lossless S",
        5: "compressed",
    }
    return names.get(value, "unknown")


def print_target_state(blob, label):
    raw = target_bytes(blob)
    ok(f"{label}: index0={raw[0]:02x} ({decode_raw_type(raw[0])}) array={raw.hex()}")


def command_env(_args):
    return 0 if check_environment() else 1


def command_probe(_args):
    pmca, dev = open_checked_session(write_mode=False)
    read_pdt_status(pmca, dev)
    step("Reading live mem1 PDT.")
    blob = read_pdt(pmca, dev, from_memory=True)
    validate_blob(blob)
    save_snapshot(blob, "probe")
    print_target_state(blob, "current")
    return 0


def target_offsets(all_slots):
    return list(TARGET_ARRAY_OFFSETS) if all_slots else [ACTIVE_TARGET_OFFSET]


def command_write(args, value):
    if value == 0x01:
        warn("实机结论：RAW type 只改 PDT、不改菜单时无法实际使用。本操作只验证/保留参数。")
    pmca, dev = open_checked_session(write_mode=True)
    step("Reading live mem1 PDT before write.")
    before = read_pdt(pmca, dev, from_memory=True)
    validate_blob(before)
    save_snapshot(before, "before")
    print_target_state(before, "before")

    offsets = target_offsets(args.all_slots)
    patched, changes = patch_offsets(before, [(off, value) for off in offsets])
    if not changes:
        ok(f"Target already is {value:02x}. No write needed.")
        return 0

    step("Planned byte changes:")
    for off, old, new in changes:
        print(f"  0x{off:06X}: 0x{old:02X} -> 0x{new:02X}", flush=True)

    if args.dry_run:
        warn("Dry-run only. Nothing was written.")
        return 0

    if not args.yes:
        raise RuntimeError("写入需要显式添加 --yes。先使用 --dry-run 检查差异。")

    after, success = write_and_verify(pmca, dev, before, patched, changes, offsets)
    print_target_state(after, "after")
    if not success:
        return 2

    ok("Write sequence completed")
    print_cold_boot_steps("Take one single-frame RAW file and inspect ARW metadata with exiftool")
    return 0


def command_restore(args):
    path = Path(args.file).expanduser().resolve()
    if not path.is_file():
        raise RuntimeError(f"snapshot not found: {path}")
    blob = path.read_bytes()
    validate_blob(blob)

    pmca, dev = open_checked_session(write_mode=True)
    step(f"Restoring snapshot: {path}")
    print_target_state(blob, "snapshot")

    if args.dry_run:
        warn("Dry-run only. Nothing was written.")
        return 0
    if not args.yes:
        raise RuntimeError("恢复写入需要显式添加 --yes。")

    before = read_pdt(pmca, dev, from_memory=True)
    save_snapshot(before, "restore_before")
    changes = [(off, before[off], blob[off]) for off in range(len(blob)) if before[off] != blob[off]]
    if not changes:
        ok("Snapshot already matches live mem1 PDT. No write needed.")
        return 0

    after, success = write_and_verify(pmca, dev, before, blob, changes, range(len(blob)))
    print_target_state(after, "after")
    if not success:
        return 2
    print_cold_boot_steps("Confirm the camera boots normally")
    return 0


def build_parser():
    parser = argparse.ArgumentParser(
        description="FX30 PDT lossless RAW experiment. Firmware is not modified."
    )
    parser.add_argument("--pmca", help="path to Sony-PMCA-RE source tree")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("env", help="one-shot environment check")
    p.set_defaults(func=command_env)

    p = sub.add_parser("probe", help="read-only session check and mem1 PDT snapshot")
    p.set_defaults(func=command_probe)

    for name, value, help_text in [
        ("write-lossless", 0x01, "write generic lossless RAW type"),
        ("write-compressed", 0x05, "restore compressed RAW type"),
    ]:
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--dry-run", action="store_true", help="show changes without writing")
        p.add_argument("--yes", action="store_true", help="confirm PDT write")
        p.add_argument(
            "--all-slots",
            action="store_true",
            help="write all four setting-array slots instead of index0 only",
        )
        p.set_defaults(func=lambda args, value=value: command_write(args, value))

    p = sub.add_parser("restore", help="restore a full PDT snapshot")
    p.add_argument("file", help="snapshot .bin file")
    p.add_argument("--dry-run", action="store_true", help="validate without writing")
    p.add_argument("--yes", action="store_true", help="confirm restore write")
    p.set_defaults(func=command_restore)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.pmca:
        os.environ["PMCA_SRC"] = args.pmca
    try:
        return args.func(args)
    except KeyboardInterrupt:
        fail("Interrupted")
        return 130
    except Exception as exc:
        fail(str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())

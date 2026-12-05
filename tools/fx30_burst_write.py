#!/usr/bin/env python3
"""FX30 6.00 hidden burst-mode PDT experiment tool.

This is a cleaned rewrite of the fx30-senser-map drive-mode writer. It keeps
its key rule: 0x8EF80 and 0x91690 are paired enum indexes and must be written
together. It uses the shared low-level PMCA session layer in pdt_common.py.
"""

import argparse
import os
import sys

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

EXT_OFFSET = 0x8EF80
INT_OFFSET = 0x91690

EXT = [
    "SINGLE",
    "BURST",
    "BRACKET",
    "REMOTE",
    "SPEED_PRIOR_BURST",
    "RAW_BURST",
    "SINGLE_BRACKET",
    "SINGLE_SELF_10S",
    "SINGLE_SELF_2S",
    "BURST_SELF_10S",
    "INVALID",
    "SINGLE_SELF_3S",
    "SINGLE_SELF_5S",
    "BURST_SELF_2S",
    "BURST_SELF_5S",
    "BOL_BURST",
    "SPOT_BURST",
]

INT = [
    "1_IMAGE_SHOOTING",
    "CONT_SHOOTING",
    "CONT_SHOOTING_LIMITED",
    "SPD_PRIORITY_CONT",
    "SINGLE_BURST_SHOOTING",
    "SELF_TIMER",
    "SELF_PORTRAIT",
    "CONT_SELF_TIMER",
    "CONT_BRACKET",
    "BRACKET_SINGLE",
    "FOCUS_BRACKET",
    "WHITE_BALANCE_BRACKET",
    "DRO_ADV_BRACKET",
    "LOW_PASS_FILTER_BRACKET",
    "REMOTE_CDR",
    "BURST_SHOOTING",
    "MOTION_SHOT",
]

PRESETS = {
    "single": (0x00, 0x00, "single / rollback; validated by the source project"),
    "burst": (0x01, 0x01, "hidden burst; validated by the source project"),
    "bracket": (0x02, 0x09, "bracket; observed pairing, write not validated"),
    "timer2": (0x08, 0x05, "2s self timer; observed pairing"),
    "timer5": (0x0C, 0x05, "5s self timer; inferred"),
    "timer10": (0x07, 0x05, "10s self timer; inferred"),
    "speed-priority": (0x04, 0x03, "EXPERIMENTAL speed-priority burst; inferred pairing"),
    "raw-burst": (0x05, 0x15, "EXPERIMENTAL RAW burst; inferred pairing"),
    "burst-self10": (0x09, 0x07, "EXPERIMENTAL 10s continuous self timer; inferred pairing"),
    "burst-self2": (0x0D, 0x07, "EXPERIMENTAL 2s continuous self timer; inferred pairing"),
    "burst-self5": (0x0E, 0x07, "EXPERIMENTAL 5s continuous self timer; inferred pairing"),
}

EXPERIMENTAL_PRESETS = {
    "speed-priority",
    "raw-burst",
    "burst-self10",
    "burst-self2",
    "burst-self5",
}


def decode(table, value):
    return table[value] if value < len(table) else "?"


def print_state(blob, label):
    ext = blob[EXT_OFFSET]
    internal = blob[INT_OFFSET]
    ok(
        f"{label}: 0x8EF80={ext:02x} ({decode(EXT, ext)}) "
        f"0x91690={internal:02x} ({decode(INT, internal)})"
    )


def parse_edit(text):
    if "=" not in text:
        raise RuntimeError(f"参数格式应为 偏移=值，得到 {text!r}")
    off_s, value_s = text.split("=", 1)
    return int(off_s, 0), int(value_s, 0) & 0xFF


def validate_pair(edits):
    offsets = {off for off, _value in edits}
    pair_count = len({EXT_OFFSET, INT_OFFSET} & offsets)
    if pair_count == 1:
        raise RuntimeError(
            "0x8EF80 和 0x91690 必须成对写入。只写一个会被固件归一化。"
        )


def command_env(_args):
    return 0 if check_environment() else 1


def command_probe(_args):
    pmca, dev = open_checked_session(write_mode=False)
    read_pdt_status(pmca, dev)
    step("Reading live mem1 PDT.")
    blob = read_pdt(pmca, dev, from_memory=True)
    validate_blob(blob)
    save_snapshot(blob, "burst_probe")
    print_state(blob, "current")
    return 0


def run_write(args, edits, label):
    validate_pair(edits)
    pmca, dev = open_checked_session(write_mode=True)
    step(f"Preparing drive-mode write: {label}")
    for off, value in edits:
        print(f"  0x{off:06X} <- 0x{value:02X}", flush=True)

    before = read_pdt(pmca, dev, from_memory=True)
    validate_blob(before)
    save_snapshot(before, "burst_before")
    print_state(before, "before")

    patched, changes = patch_offsets(before, edits)
    if not changes:
        ok("Target bytes already have the requested values. No write needed.")
        return 0

    step("Planned byte changes:")
    for off, old, new in changes:
        print(f"  0x{off:06X}: 0x{old:02X} -> 0x{new:02X}", flush=True)

    if args.dry_run:
        warn("Dry-run only. Nothing was written.")
        return 0
    if not args.yes:
        raise RuntimeError("写入需要显式添加 --yes。先使用 --dry-run 检查差异。")

    verify_offsets = [off for off, _value in edits]
    after, success = write_and_verify(pmca, dev, before, patched, changes, verify_offsets)
    print_state(after, "after")
    if not success:
        return 2

    ok("Write sequence completed")
    warn("隐藏连拍不完整接入菜单。进入驱动模式菜单改选项后，状态可能回落。")
    print_cold_boot_steps("Check the drive mode and hold the shutter to verify burst shooting")
    return 0


def command_preset(args):
    if args.command in EXPERIMENTAL_PRESETS and not args.experimental:
        raise RuntimeError(
            f"{args.command} 是未验证推测配对。确认风险后显式添加 --experimental。"
        )
    ext, internal, description = PRESETS[args.command]
    step(f"Preset {args.command}: {description}")
    edits = [(EXT_OFFSET, ext), (INT_OFFSET, internal)]
    return run_write(args, edits, args.command)


def command_custom(args):
    edits = [parse_edit(item) for item in args.edits]
    if not edits:
        raise RuntimeError("custom 需要至少一个 偏移=值 参数。")
    return run_write(args, edits, "custom")


def build_parser():
    parser = argparse.ArgumentParser(
        description="FX30 6.00 hidden burst-mode PDT writer. Firmware is not modified."
    )
    parser.add_argument("--pmca", help="path to Sony-PMCA-RE source tree")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("env", help="one-shot environment check")
    p.set_defaults(func=command_env)

    p = sub.add_parser("probe", help="read-only drive-mode state check")
    p.set_defaults(func=command_probe)

    for name in PRESETS:
        p = sub.add_parser(name, help=f"write preset: {name}")
        p.add_argument("--dry-run", action="store_true", help="show changes without writing")
        p.add_argument("--yes", action="store_true", help="confirm PDT write")
        p.add_argument("--experimental", action="store_true", help="allow inferred unverified pairings")
        p.set_defaults(func=command_preset)

    p = sub.add_parser("custom", help="write explicit byte edits")
    p.add_argument("edits", nargs="+", help="example: 0x8EF80=0x01 0x91690=0x01")
    p.add_argument("--dry-run", action="store_true", help="show changes without writing")
    p.add_argument("--yes", action="store_true", help="confirm PDT write")
    p.set_defaults(func=command_custom)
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

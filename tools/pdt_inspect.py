#!/usr/bin/env python3
"""Read-only BK4/PDT inspection and snapshot diff tool."""

import argparse
import bisect
import hashlib
import os
import sys
from pathlib import Path

from pdt_common import (
    bank_report,
    checksum_offsets,
    ok,
    open_checked_session,
    parse_banks,
    parse_props,
    read_pdt,
    save_snapshot,
    validate_blob,
    warn,
)

RAW_TYPE = 0x02CF01D4
DRIVE_EXT = 0x02CF013B
DRIVE_INT = 0x02CF02AE
PX_MODE = 0x02CF02CA
PX_INTERVAL_4 = 0x02CF04D7
PX_INTERVAL_16 = 0x02CF04D9
MOVIE_FORMAT = 0x02CF01F7
MOVIE_FORMAT_CURRENT = 0x02CF14A5
FR_8K = 0x02CF01F9

NAMES = {
    RAW_TYPE: "setting_raw_file_type",
    DRIVE_EXT: "extern drive-mode enum index",
    DRIVE_INT: "internal drive-mode enum index",
    PX_MODE: "pixel-shift multi shoot",
    PX_INTERVAL_4: "pixel-shift 4-image interval",
    PX_INTERVAL_16: "pixel-shift 16-image interval",
    MOVIE_FORMAT: "movie file format",
    MOVIE_FORMAT_CURRENT: "movie file format current",
    FR_8K: "XAVC HS 8K frame rate",
}

RAW_LABELS = {0: "uncompressed", 1: "lossless", 2: "lossless L", 3: "lossless M", 4: "lossless S", 5: "compressed"}
PX_LABELS = {0: "off", 1: "4 images", 2: "16 images"}
INTERVAL_LABELS = {
    0: "shortest", 1: "1s", 2: "2s", 3: "3s", 4: "4s",
    5: "5s", 6: "10s", 7: "15s", 8: "30s",
}
MOVIE_FORMAT_LABELS = {
    0: "XAVC S 4K (NG)", 1: "XAVC S HD (NG)", 2: "XAVC S", 3: "AVCHD",
    4: "MP4", 5: "XAVC HS 8K", 6: "XAVC HS 4K", 7: "XAVC S 4K",
    8: "XAVC S HD", 9: "XAVC SI 4K", 10: "XAVC SI HD", 11: "XAVC SI DCI 4K",
}


def load_file(path):
    blob = Path(path).expanduser().read_bytes()
    print(f"file: {path}")
    print(f"size: {len(blob)} sha256={hashlib.sha256(blob).hexdigest()[:16]}")
    return blob


def print_banks(blob):
    print("\nBK4 banks:")
    for line in bank_report(blob):
        print("  " + line)


def prop_info(props, blob, pid):
    info = props.get(pid)
    if info is None:
        return None
    attr, cap, off = info
    raw = bytes(blob[off:off + cap])
    return attr, cap, off, raw


def print_features(blob):
    props = parse_props(blob)
    print("\nKnown feature properties:")
    for pid in sorted(NAMES):
        info = prop_info(props, blob, pid)
        if info is None:
            print(f"  0x{pid:08X} {NAMES[pid]}: <missing>")
            continue
        attr, cap, off, raw = info
        if pid == RAW_TYPE:
            meaning = RAW_LABELS.get(raw[0], "?") if raw else "?"
            value = f"index0={raw[0]:02x} ({meaning}) array={raw.hex()}"
        elif pid in (PX_MODE, PX_INTERVAL_4, PX_INTERVAL_16):
            labels = PX_LABELS if pid == PX_MODE else INTERVAL_LABELS
            meaning = labels.get(raw[0], "?") if cap == 1 and raw else ""
            value = raw.hex() + (f" ({meaning})" if meaning else "")
        elif pid in (MOVIE_FORMAT, MOVIE_FORMAT_CURRENT):
            meaning = MOVIE_FORMAT_LABELS.get(raw[0], "?") if cap == 1 and raw else ""
            value = raw.hex() + (f" ({meaning})" if meaning else "")
        else:
            value = raw.hex()
        print(f"  0x{pid:08X} {NAMES[pid]}: attr=0x{attr:x} cap={cap} off=0x{off:X} value={value}")
    print("\nNotes:")
    print("  pixel-shift write caused a boot loop in the upstream experiment; inspect only.")
    print("  XAVC HS 8K is shared-code evidence, not a viable FX30 feature.")


def cmd_check(args):
    blob = load_file(args.file)
    print_banks(blob)
    try:
        validate_blob(blob)
    except Exception as exc:
        warn(str(exc))
        return 1
    ok("BK4 length and checksums are consistent")
    if args.features:
        print_features(blob)
    return 0


def cmd_probe(_args):
    pmca, dev = open_checked_session(write_mode=False)
    blob = read_pdt(pmca, dev, from_memory=True)
    save_snapshot(blob, "inspect")
    print_banks(blob)
    validate_blob(blob)
    print_features(blob)
    return 0


def property_owners(props):
    ranges = sorted((off, off + cap, pid) for pid, (_attr, cap, off) in props.items())
    starts = [row[0] for row in ranges]

    def owner_at(pos):
        index = bisect.bisect_right(starts, pos) - 1
        if index < 0:
            return None
        start, end, pid = ranges[index]
        return pid if start <= pos < end else None

    return owner_at


def grouped_diffs(before, after, gap):
    count = min(len(before), len(after))
    diffs = [i for i in range(count) if before[i] != after[i]]
    if len(before) != len(after):
        diffs.extend(range(count, max(len(before), len(after))))
    if not diffs:
        return []
    groups = []
    start = prev = diffs[0]
    for off in diffs[1:]:
        if off - prev <= gap + 1:
            prev = off
            continue
        groups.append((start, prev))
        start = prev = off
    groups.append((start, prev))
    return groups


def cmd_compare(args):
    before = load_file(args.before)
    after = load_file(args.after)
    ignored = set() if args.include_checksum else checksum_offsets(before)
    props = parse_props(before)
    owners = property_owners(props)
    groups = grouped_diffs(before, after, args.gap)

    print(f"\nDiff groups: {len(groups)} (gap={args.gap}, checksum bytes {'included' if args.include_checksum else 'hidden'})")
    shown = 0
    for start, end in groups:
        offsets = [x for x in range(start, end + 1) if x not in ignored and x < len(before) and x < len(after) and before[x] != after[x]]
        if not offsets:
            continue
        shown += 1
        if shown > args.max:
            print(f"  ... truncated after {args.max} groups")
            break
        pid = owners(offsets[0])
        owner = f" prop=0x{pid:08X}" if pid is not None else ""
        print(f"  0x{offsets[0]:X}..0x{offsets[-1]:X} bytes={len(offsets)}{owner}")
        for off in offsets[:12]:
            pid = owners(off)
            name = f" {NAMES.get(pid, 'prop')} 0x{pid:08X}" if pid is not None else ""
            print(f"    0x{off:X}: {before[off]:02x} -> {after[off]:02x}{name}")
        if len(offsets) > 12:
            print(f"    ... {len(offsets) - 12} more")
    return 0


def cmd_props(args):
    blob = load_file(args.file)
    validate_blob(blob)
    lo = int(args.lo, 0)
    hi = int(args.hi, 0)
    props = parse_props(blob)
    rows = [(pid, *props[pid]) for pid in sorted(props) if lo <= pid <= hi]
    print(f"\nProperties 0x{lo:X}..0x{hi:X}: {len(rows)}")
    for pid, attr, cap, off in rows:
        raw = bytes(blob[off:off + cap])
        shown = raw.hex() if len(raw) <= 16 else raw[:16].hex() + "..."
        print(f"  0x{pid:08X} attr=0x{attr:04x} cap={cap:<3} off=0x{off:X} data={shown}")
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description="Read-only BK4/PDT inspection tool")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("probe", help="read live mem1 PDT and print known features")
    p.set_defaults(func=cmd_probe)

    p = sub.add_parser("check", help="validate a snapshot")
    p.add_argument("file")
    p.add_argument("--features", action="store_true", help="print known feature properties")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("compare", help="compare two snapshots")
    p.add_argument("before")
    p.add_argument("after")
    p.add_argument("--gap", type=int, default=0, help="merge diff groups across small gaps")
    p.add_argument("--max", type=int, default=80, help="maximum groups to print")
    p.add_argument("--include-checksum", action="store_true")
    p.set_defaults(func=cmd_compare)

    p = sub.add_parser("props", help="list parsed BK4 properties in an id range")
    p.add_argument("file")
    p.add_argument("--lo", default="0x02cf0000")
    p.add_argument("--hi", default="0x02cfffff")
    p.set_defaults(func=cmd_props)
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

#!/usr/bin/env python3
"""Manage Pilot SD modules and check a local FX30 firmware dump."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

PILOT_DIR = Path(__file__).resolve().parent
ROOT = PILOT_DIR.parent
sys.path.insert(0, str(ROOT / "tools"))

from fx30_burst_write import EXT, EXT_OFFSET, INT, INT_OFFSET, PRESETS, decode  # noqa: E402
from pdt_common import EXPECTED_PDT_LEN, validate_blob  # noqa: E402
from pdt_lossless_raw import SINGLETON_TARGET_OFFSET, decode_raw_type  # noqa: E402

UPSTREAM = PILOT_DIR / "upstream"
PILOT = UPSTREAM / "tools" / "pilot.py"
TARGET = UPSTREAM / "targets" / "fx30" / "patch.json"
STATE = PILOT_DIR / "local"
INIT = "git submodule update --init --recursive pilot/upstream"


def host_path(value):
    return Path(value).expanduser().absolute()


def card_path(value, writing=False):
    card = Path(value).expanduser()
    if not card.is_absolute() or not card.is_dir() or ".." in card.parts:
        raise ValueError("--card must be an existing absolute directory without '..'")
    resolved = card.resolve()
    system_drive = os.environ.get("SystemDrive", "C:")
    if writing and (
        resolved == ROOT or ROOT in resolved.parents or resolved in ROOT.parents
        or (os.name == "nt" and resolved.drive.casefold() == system_drive.casefold())
    ):
        raise ValueError("refusing to deploy to the repository or system drive")
    if writing and os.name != "nt" and resolved == Path(resolved.anchor):
        raise ValueError("refusing to deploy to the system root")
    if writing and ((card / "pilot" / "modules.jsn").exists() or
                    (card / "PILOT" / "MODULES.JSN").exists()):
        raise ValueError("QEMU .jsn manifest detected; select a real Pilot SD card")
    return card


def run_pilot(*args):
    if not PILOT.is_file():
        raise FileNotFoundError(f"Pilot reference is missing. Run: {INIT}")
    return subprocess.run([sys.executable, str(PILOT), *map(str, args)]).returncode


def check_dump(image):
    if not TARGET.is_file():
        raise FileNotFoundError(f"FX30 reference map is missing. Run: {INIT}")
    target = json.loads(TARGET.read_text(encoding="utf-8-sig"))["target"]
    with image.open("rb") as stream:
        digest = hashlib.sha256()
        size = 0
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
            size += len(chunk)
    actual = digest.hexdigest()
    state = "unknown"
    if size == target["binary_size"]:
        if actual == target["binary_sha256"]:
            state = "reference-baseline"
        elif actual == target["patched_binary_sha256"]:
            state = "reference-patched"
    print(json.dumps({"sha256": actual, "size_bytes": size, "match": state,
                      "reference_firmware": target["firmware"]}, indent=2))
    return 1 if state == "unknown" else 0


def read_still_settings(snapshot):
    with snapshot.open("rb") as stream:
        blob = stream.read(EXPECTED_PDT_LEN + 1)
    validate_blob(blob)
    ext, internal = blob[EXT_OFFSET], blob[INT_OFFSET]
    raw = blob[SINGLETON_TARGET_OFFSET]
    preset = next(((name, evidence) for name, (a, b, evidence) in PRESETS.items()
                   if (ext, internal) == (a, b)), (None, None))
    return {
        "snapshot": str(snapshot),
        "layout": "FX30 BK4/PDT (caller-selected, firmware not autodetected)",
        "drive": {
            "external": {"value": ext, "label": decode(EXT, ext)},
            "internal": {"value": internal, "label": decode(INT, internal)},
            "preset": preset[0],
            "evidence": preset[1],
        },
        "raw_compression": {"value": raw, "label": decode_raw_type(raw)},
        "capture_verified": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("plan", help="show the SD and offline firmware workflow")
    commands.add_parser("doctor", help="check local reference files (no USB)")
    for name in ("sd-list", "sd-deploy", "sd-logs"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--card", required=True, help="absolute SD card root")
        if name == "sd-deploy":
            cmd.add_argument("module", type=host_path, help="compatible Pilot .so")
            cmd.add_argument("--sha256", required=True, help="trusted module SHA-256")
            mode = cmd.add_mutually_exclusive_group(required=True)
            mode.add_argument("--dry-run", action="store_true")
            mode.add_argument("--yes", action="store_true", help="write to the selected SD card")
            cmd.add_argument("--backup-dir", type=host_path, default=STATE / "sd-backups")
        elif name == "sd-logs":
            cmd.add_argument("--out", type=host_path, help="new local output directory")
    cmd = commands.add_parser("fw-check", help="compare a local appFw.so against the reference")
    cmd.add_argument("image", type=host_path)
    cmd = commands.add_parser("still-read", help="read RAW compression and drive mode from an FX30 PDT snapshot")
    cmd.add_argument("snapshot", type=host_path, help="local FX30 BK4/PDT snapshot")
    args = parser.parse_args()

    try:
        if args.command == "plan":
            print("Use an exFAT SD card with a compatible Pilot framework already installed.")
            print("Run doctor, then sd-list (existing manifests), sd-deploy --dry-run,")
            print("sd-deploy --yes, and sd-logs after testing. See pilot/sd.md.")
            print("fw-check and still-read read local dumps only. No USB or firmware write support.")
            return 0
        if args.command == "doctor":
            for path in (PILOT, UPSTREAM / "tools" / "pilot_tool" / "deploy.py", TARGET):
                if not path.is_file():
                    raise FileNotFoundError(f"Missing {path}. Run: {INIT}")
            print(f"Pilot SD tools and offline reference available: {UPSTREAM}")
            print(f"Host backups and logs: {STATE}")
            return 0
        if args.command == "fw-check":
            return check_dump(args.image)
        if args.command == "still-read":
            print(json.dumps(read_still_settings(args.snapshot), indent=2))
            return 0
        card = card_path(args.card, writing=args.command == "sd-deploy")
        if args.command == "sd-list":
            return run_pilot("modules", "list", "--card", card)
        if args.command == "sd-logs":
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            out = args.out or STATE / "sd-logs" / stamp
            if out.exists() or out.is_symlink():
                raise ValueError(f"choose a new log output directory: {out}")
            return run_pilot("logs", "--card", card, "--out", out)

        if args.dry_run:
            if not re.fullmatch(r"[0-9a-fA-F]{64}", args.sha256):
                raise ValueError("expected a 64-digit SHA-256")
            if (not args.module.is_file() or args.module.suffix != ".so"
                    or not 64 <= args.module.stat().st_size <= 2 * 1024 * 1024):
                raise ValueError("expected a .so module of 64 bytes to 2 MiB")
            data = args.module.read_bytes()
            if hashlib.sha256(data).hexdigest() != args.sha256.lower():
                raise ValueError("module SHA-256 mismatch")
            if data[:6] != b"\x7fELF\x02\x01" or int.from_bytes(data[18:20], "little") != 183:
                raise ValueError("expected a little-endian AArch64 ELF64 module")
            print(f"Would write {card / 'pilot' / args.module.name} and update /pilot/modules.json")
            print(f"Backup base: {args.backup_dir}. No files changed.")
            return 0
        return run_pilot("modules", "deploy", args.module, "--card", card,
                         "--sha256", args.sha256, "--backup-dir", args.backup_dir)
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())

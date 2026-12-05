#!/usr/bin/env python3
"""FX30 6.00 PDT lossless RAW experiment tool.

This tool writes the BK4/PDT settings container only. It does not modify firmware
partitions and does not use FORMAT or FIRMUP commands.
"""

import argparse
import hashlib
import importlib
import os
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DUMP_DIR = REPO_ROOT / "dumps"
TARGET_ARRAY_OFFSETS = range(0x913A4, 0x913A8)
ACTIVE_TARGET_OFFSET = 0x913A4
EXPECTED_PDT_LEN = 2_253_564
SONY_ID_VENDOR = 0x054C
SONY_ID_SENSER = 0x0336


def log(level, message):
    print(f"[{level}] {message}", flush=True)


def ok(message):
    log("OK", message)


def warn(message):
    log("WARN", message)


def fail(message):
    log("FAIL", message)


def step(message):
    log("STEP", message)


def pmca_candidates():
    values = []
    env = os.environ.get("PMCA_SRC")
    if env:
        values.append(Path(env))
    values.extend([
        REPO_ROOT / "reference" / "Sony-PMCA-RE",
        REPO_ROOT / "pmca-src",
        REPO_ROOT.parent / "pmca-src",
    ])
    seen = set()
    out = []
    for item in values:
        item = item.expanduser().resolve()
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def find_pmca_root():
    for root in pmca_candidates():
        if (root / "pmca" / "usb" / "sony.py").is_file():
            return root
    return None


def load_pmca():
    root = find_pmca_root()
    if root is None:
        raise RuntimeError(
            "找不到 PMCA 源码。先执行: git submodule update --init --recursive"
        )
    root_s = str(root)
    if root_s not in sys.path:
        sys.path.insert(0, root_s)

    from pmca.usb.driver.generic.libusb import MscContext, VendorSpecificContext
    from pmca.usb.sony import (
        SonyMscExtCmdDevice,
        SonySenserAuthDevice,
        SonySenserCamera,
        SonySenserDevice,
    )

    return {
        "root": root,
        "MscContext": MscContext,
        "VendorSpecificContext": VendorSpecificContext,
        "SonyMscExtCmdDevice": SonyMscExtCmdDevice,
        "SonySenserAuthDevice": SonySenserAuthDevice,
        "SonySenserCamera": SonySenserCamera,
        "SonySenserDevice": SonySenserDevice,
    }


def sha256(data):
    return hashlib.sha256(data).hexdigest()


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


def check_environment(verbose=True):
    """Check local dependencies without opening the camera."""
    results = []

    def add(passed, name, detail):
        results.append((passed, name, detail))
        if verbose:
            log("OK" if passed else "FAIL", f"{name}: {detail}")

    add(sys.version_info >= (3, 9), "Python", sys.version.split()[0])

    root = find_pmca_root()
    add(root is not None, "PMCA", str(root) if root else "missing")

    try:
        import usb.core  # noqa: F401
        add(True, "pyusb", "import ok")
    except Exception as exc:
        add(False, "pyusb", repr(exc))

    crypto_ok = False
    crypto_detail = "missing"
    for module_name in ("Cryptodome.Hash.SHA256", "Crypto.Hash.SHA256"):
        try:
            importlib.import_module(module_name)
            crypto_ok = True
            crypto_detail = module_name
            break
        except Exception:
            pass
    add(crypto_ok, "pycryptodome/pycryptodomex", crypto_detail)

    if root is not None:
        try:
            load_pmca()
            add(True, "PMCA import", "pmca.usb.sony import ok")
        except Exception as exc:
            add(False, "PMCA import", repr(exc))

    try:
        import usb.core
        usb.core.find()
        add(True, "libusb backend", "available")
    except Exception as exc:
        add(False, "libusb backend", repr(exc))

    try:
        import usb.core
        devices = list(usb.core.find(find_all=True, idVendor=SONY_ID_VENDOR))
        if devices:
            ids = ", ".join(f"{d.idVendor:04x}:{d.idProduct:04x}" for d in devices)
            add(True, "Sony USB scan", ids)
        else:
            add(True, "Sony USB scan", "no Sony device detected")
    except Exception as exc:
        add(False, "Sony USB scan", repr(exc))

    if verbose and results:
        passed = sum(1 for item in results if item[0])
        print(f"[SUMMARY] {passed}/{len(results)} checks passed", flush=True)
    return all(item[0] for item in results)


def find_service_device(pmca):
    ctx = pmca["VendorSpecificContext"]()
    for handle in ctx.listDevices(SONY_ID_VENDOR):
        if handle.idProduct == SONY_ID_SENSER:
            driver = ctx.openDevice(handle)
            return pmca["SonySenserDevice"](driver)
    return None


def find_msc_device(pmca):
    ctx = pmca["MscContext"]()
    devices = list(ctx.listDevices(SONY_ID_VENDOR))
    if not devices:
        return None
    driver = ctx.openDevice(devices[0])
    return pmca["SonyMscExtCmdDevice"](driver)


def authenticate(driver, pmca, label):
    auth = pmca["SonySenserAuthDevice"](driver)
    auth.start()
    auth.authenticate()
    ok(f"{label} authentication passed")


def connect_camera():
    pmca = load_pmca()

    svc = find_service_device(pmca)
    if svc is not None:
        step("Camera already exposes 054c:0336. Reusing service identity.")
        authenticate(svc.driver, pmca, "service")
        return pmca, svc

    step("Looking for MSC device 054c:0e0e.")
    msc = find_msc_device(pmca)
    if msc is None:
        raise RuntimeError("未找到 MSC 设备。确认 USB 模式为海量存储器，并检查 libusbK 驱动。")

    step("Starting first-stage Senser authentication.")
    authenticate(msc.driver, pmca, "MSC")

    step("Waiting for service identity 054c:0336.")
    svc = None
    for _ in range(40):
        time.sleep(0.5)
        try:
            svc = find_service_device(pmca)
        except Exception:
            svc = None
        if svc is not None:
            break
    if svc is None:
        raise RuntimeError("服务身份 054c:0336 未出现。")

    step("Starting second-stage Senser authentication.")
    authenticate(svc.driver, pmca, "service")
    return pmca, svc


def senser_camera(pmca, dev):
    return pmca["SonySenserCamera"](dev)


def command_header(pmca, category, command):
    return pmca["SonySenserCamera"].CommandHeader.pack(category=category, command=command)


def read_hasp(pmca, dev):
    hasp = senser_camera(pmca, dev).readHasp()
    size = len(hasp) if hasp else 0
    if size == 88:
        ok("HASP length is 88 bytes")
        return True
    fail(f"HASP length is {size}, expected 88")
    return False


def read_fw_version(pmca, dev):
    header = command_header(pmca, 0x400D, 0)
    res, data = dev.sendSenserPacket(pmca["SonySenserCamera"].SONY_PFUNC_AdjustControl, header)
    if res != 0 or not data:
        warn(f"GET_VERSION failed: res={res} data={data!r}")
        return None
    ok(f"GET_VERSION res={res} len={len(data)} data={data.hex(' ')}")
    return data


def require_fx30_600(version):
    if version is None or len(version) < 2 or not (version[0] == 0x06 and version[1] == 0x00):
        raise RuntimeError("固件版本不是 6.00。写入已中止。")
    ok("Firmware gate passed: Ver.6.00")


def read_pdt(pmca, dev):
    header = command_header(pmca, 0x603, 5)
    res, data = dev.sendSenserPacket(
        pmca["SonySenserCamera"].SONY_PFUNC_AdjustControl,
        header + b"\x01",
    )
    if res != 0 or not data:
        raise RuntimeError(f"PDT read failed: res={res} len={len(data) if data else 0}")
    ok(f"PDT read ok: {len(data)} bytes sha256={sha256(data)[:16]}")
    return data


def validate_blob(blob):
    if len(blob) != EXPECTED_PDT_LEN:
        raise RuntimeError(
            f"PDT length is {len(blob)}, expected {EXPECTED_PDT_LEN}. Offset assumptions are unsafe."
        )


def write_pdt(pmca, dev, blob):
    header = command_header(pmca, 0x603, 4)
    payload = (0).to_bytes(4, "little") + blob
    started = time.time()
    res, data = dev.sendSenserPacket(
        pmca["SonySenserCamera"].SONY_PFUNC_AdjustControl,
        header + payload,
    )
    elapsed = time.time() - started
    if res != 0:
        raise RuntimeError(f"PDT write failed: res={res} after {elapsed:.1f}s")
    ok(f"PDT write accepted: res={res} elapsed={elapsed:.1f}s")


def save_pdt(pmca, dev):
    header = command_header(pmca, 0x603, 3)
    res, data = dev.sendSenserPacket(
        pmca["SonySenserCamera"].SONY_PFUNC_AdjustControl,
        header + (0).to_bytes(2, "little"),
    )
    if res != 0:
        raise RuntimeError(f"PDT save failed: res={res}")
    ok(f"PDT save accepted: res={res}")


def snapshot_path(label):
    DUMP_DIR.mkdir(exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    return DUMP_DIR / f"pdt_{label}_{stamp}.bin"


def save_snapshot(blob, label):
    path = snapshot_path(label)
    path.write_bytes(blob)
    ok(f"Snapshot saved: {path}")
    return path


def open_checked_session(write_mode=False):
    pmca, dev = connect_camera()
    if not read_hasp(pmca, dev):
        raise RuntimeError("HASP check failed. Session state is not trusted.")
    version = read_fw_version(pmca, dev)
    if write_mode:
        require_fx30_600(version)
    elif version is not None:
        if len(version) >= 2 and version[0] == 0x06 and version[1] == 0x00:
            ok("Firmware: Ver.6.00")
        else:
            warn("Firmware is not identified as Ver.6.00. Probe remains read-only.")
    return pmca, dev


def command_env(_args):
    return 0 if check_environment() else 1


def command_probe(_args):
    pmca, dev = open_checked_session(write_mode=False)
    step("Reading live PDT.")
    blob = read_pdt(pmca, dev)
    validate_blob(blob)
    save_snapshot(blob, "probe")
    print_target_state(blob, "current")
    return 0


def patch_value(blob, value, all_slots=False):
    validate_blob(blob)
    patched = bytearray(blob)
    changes = []
    offsets = list(TARGET_ARRAY_OFFSETS) if all_slots else [ACTIVE_TARGET_OFFSET]
    for off in offsets:
        old = patched[off]
        if old != value:
            changes.append((off, old, value))
            patched[off] = value
    return bytes(patched), changes, offsets


def command_write(args, value):
    pmca, dev = open_checked_session(write_mode=True)
    step("Reading live PDT before write.")
    before = read_pdt(pmca, dev)
    validate_blob(before)
    save_snapshot(before, "before")
    print_target_state(before, "before")

    patched, changes, offsets = patch_value(before, value, all_slots=args.all_slots)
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

    step("Writing patched PDT.")
    write_pdt(pmca, dev, patched)
    save_pdt(pmca, dev)
    time.sleep(1.0)

    step("Reading back PDT.")
    after = read_pdt(pmca, dev)
    validate_blob(after)
    save_snapshot(after, "after")
    print_target_state(after, "after")

    mismatches = [off for off in offsets if after[off] != value]
    if mismatches:
        fail("Read-back mismatch at " + ", ".join(f"0x{x:X}" for x in mismatches))
        return 2

    common = min(len(before), len(after))
    diffs = [i for i in range(common) if before[i] != after[i]]
    ok(f"Read-back matched target value. Total byte differences: {len(diffs)}")
    if diffs:
        preview = ", ".join(f"0x{i:X}" for i in diffs[:24])
        ok(f"Diff offsets preview: {preview}")
    if len(diffs) > len(changes):
        warn("存在目标字段之外的差异。先保留快照和日志，再判断是否继续。")

    ok("Write sequence completed")
    print_next_steps()
    return 0


def print_next_steps():
    print("", flush=True)
    step("Manual cold boot is required:")
    print("  1. Disconnect USB", flush=True)
    print("  2. Remove battery for at least 30 seconds", flush=True)
    print("  3. Boot camera", flush=True)
    print("  4. Take one single-frame RAW file", flush=True)
    print("  5. Inspect ARW metadata with exiftool", flush=True)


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

    write_pdt(pmca, dev, blob)
    save_pdt(pmca, dev)
    time.sleep(1.0)
    after = read_pdt(pmca, dev)
    save_snapshot(after, "restore_after")
    print_target_state(after, "after")
    print_next_steps()
    return 0


def build_parser():
    parser = argparse.ArgumentParser(
        description="FX30 6.00 PDT lossless RAW experiment. Firmware is not modified."
    )
    parser.add_argument("--pmca", help="path to Sony-PMCA-RE source tree")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("env", help="one-shot environment check")
    p.set_defaults(func=command_env)

    p = sub.add_parser("probe", help="read-only session check and PDT snapshot")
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

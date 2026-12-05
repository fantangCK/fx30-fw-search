#!/usr/bin/env python3
"""Shared FX30 PDT helpers.

The command layer follows the validated fx30-senser-map workflow:
service authentication, HASP check, mem1 PDT read, full PDT write, save,
read-back verification. It intentionally uses low-level PMCA modules instead of
pmca.commands.usb, because that module pulls unrelated app-store dependencies.
"""

import atexit
import hashlib
import importlib
import os
import struct
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DUMP_DIR = REPO_ROOT / "dumps"
EXPECTED_PDT_LEN = 2_253_564
SONY_ID_VENDOR = 0x054C
SONY_ID_PRODUCT_SENSER = (0x02A9, 0x0336)
CATEGORY_JIRITSU = 0x1001
COMMAND_GET_VERSION = 0x400D
BK4_MAGIC = b"BK4\0"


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

    from pmca.usb import MscDevice
    from pmca.usb.driver.generic.libusb import MscContext, VendorSpecificContext
    from pmca.usb.sony import (
        SonyMscExtCmdDevice,
        SonySenserAuthDevice,
        SonySenserCamera,
        SonySenserDevice,
        isSonyMscCamera,
    )

    return {
        "root": root,
        "MscContext": MscContext,
        "VendorSpecificContext": VendorSpecificContext,
        "MscDevice": MscDevice,
        "SonyMscExtCmdDevice": SonyMscExtCmdDevice,
        "SonySenserAuthDevice": SonySenserAuthDevice,
        "SonySenserCamera": SonySenserCamera,
        "SonySenserDevice": SonySenserDevice,
        "isSonyMscCamera": isSonyMscCamera,
    }


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def bank_checksum(bank):
    return (sum(bank[:0x20]) + sum(bank[0x24:])) & 0xFFFFFFFF


def parse_banks(data):
    banks = []
    pos = 0
    while True:
        magic_at = data.find(BK4_MAGIC, pos)
        if magic_at < 0:
            break
        off = magic_at - 0x0C
        if off < 0:
            break
        ns, prop_count, start, size = struct.unpack_from("<4I", data, off + 0x10)
        end = off + start + size
        if end > len(data):
            break
        stored = struct.unpack_from("<I", data, off + 0x20)[0]
        calc = bank_checksum(data[off:end])
        banks.append({
            "off": off,
            "end": end,
            "ns": ns,
            "prop_count": prop_count,
            "stored_checksum": stored,
            "calculated_checksum": calc,
        })
        pos = end
    if not banks:
        raise RuntimeError("输入不是可识别的 BK4 容器。")
    return banks


def checksum_offsets(data):
    offsets = set()
    for bank in parse_banks(data):
        offsets.update(range(bank["off"] + 0x20, bank["off"] + 0x24))
    return offsets


def bank_report(data):
    parts = []
    for index, bank in enumerate(parse_banks(data)):
        state = "OK" if bank["stored_checksum"] == bank["calculated_checksum"] else "MISMATCH"
        parts.append(
            f"bank{index} off=0x{bank['off']:X} end=0x{bank['end']:X} "
            f"ck=0x{bank['stored_checksum']:08X} calc=0x{bank['calculated_checksum']:08X} {state}"
        )
    return parts


def parse_props(blob):
    """Parse BK4 property tables as property-id -> (attr, capacity, absolute offset)."""
    data = bytes(blob)
    props = {}
    for bank in parse_banks(data):
        base = bank["off"]
        bank_data = data[base:bank["end"]]
        ns = bank["ns"]
        table = 0x100 + ns * 6
        for subsystem in range(ns):
            count, first = struct.unpack_from("<HI", bank_data, 0x100 + subsystem * 6)
            for item in range(count):
                pos = table + (first + item) * 6
                if pos + 6 > len(bank_data):
                    continue
                attr, packed = struct.unpack_from("<HI", bank_data, pos)
                if packed == 0xFFFFFFFF:
                    continue
                size, off = packed >> 24, packed & 0xFFFFFF
                cap = size
                if size == 0xFF:
                    size = cap = struct.unpack_from("<H", bank_data, off)[0]
                    off += 2
                elif size == 0:
                    size, cap = struct.unpack_from("<HH", bank_data, off)
                    off += 4
                if off + cap > len(bank_data):
                    continue
                props[(subsystem << 16) | item] = (attr, cap, base + off)
    return props


def check_environment(verbose=True):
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
            add(True, "PMCA import", "low-level pmca.usb import ok")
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
        if handle.idProduct in SONY_ID_PRODUCT_SENSER:
            driver = ctx.openDevice(handle)
            return pmca["SonySenserDevice"](driver)
    return None


def find_msc_device(pmca):
    ctx = pmca["MscContext"]()
    for handle in ctx.listDevices(SONY_ID_VENDOR):
        try:
            driver = ctx.openDevice(handle)
            device = pmca["SonyMscExtCmdDevice"](driver)
            info = pmca["MscDevice"](driver).getDeviceInfo()
        except Exception:
            continue
        if pmca["isSonyMscCamera"](info):
            ok(f"MSC camera detected: {info.manufacturer} {info.model}")
            return device
    return None


def authenticate(driver, pmca, label):
    auth = pmca["SonySenserAuthDevice"](driver)
    auth.start()
    auth.authenticate()
    ok(f"{label} authentication passed")


def connect_camera():
    pmca = load_pmca()

    svc = find_service_device(pmca)
    if svc is not None:
        step("Camera already exposes a Senser service identity. Reusing it.")
        authenticate(svc.driver, pmca, "service")
        return pmca, svc

    step("Looking for a Sony camera in MSC mode.")
    msc = find_msc_device(pmca)
    if msc is None:
        raise RuntimeError("未找到 MSC 相机。确认 USB 模式为海量存储器，并检查 libusbK 驱动。")

    step("Starting first-stage Senser authentication.")
    authenticate(msc.driver, pmca, "MSC")

    step("Waiting for Senser service identity.")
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
        raise RuntimeError("服务身份未出现。")

    step("Starting second-stage Senser authentication.")
    authenticate(svc.driver, pmca, "service")
    return pmca, svc


def stop_service(pmca, dev):
    try:
        pmca["SonySenserAuthDevice"](dev.driver).stop()
        ok("StopSenser sent. Service mode closed.")
    except Exception as exc:
        warn(f"StopSenser failed: {exc}")


def register_service_stop(pmca, dev):
    atexit.register(stop_service, pmca, dev)


def senser_camera(pmca, dev):
    return pmca["SonySenserCamera"](dev)


def command_header(pmca, category, command):
    return pmca["SonySenserCamera"].CommandHeader.pack(category=category, command=command)


def send_adjust(pmca, dev, category, command, payload=b""):
    header = command_header(pmca, category, command)
    return dev.sendSenserPacket(
        pmca["SonySenserCamera"].SONY_PFUNC_AdjustControl,
        header + payload,
    )


def read_hasp(pmca, dev):
    hasp = senser_camera(pmca, dev).readHasp()
    size = len(hasp) if hasp else 0
    if size == 88:
        ok("HASP length is 88 bytes")
        return True
    fail(f"HASP length is {size}, expected 88")
    return False


def read_fw_version(pmca, dev):
    res, data = send_adjust(pmca, dev, CATEGORY_JIRITSU, COMMAND_GET_VERSION)
    if res != 0 or not data:
        warn(f"GET_VERSION failed: res={res} data={data!r}")
        return None
    ok(f"GET_VERSION res={res} len={len(data)} data={data.hex(' ')}")
    return data


def log_firmware_gate(version, write_mode=False):
    if version is not None and len(version) >= 2:
        major, minor = version[0], version[1]
        if major == 0x06 and minor == 0x00:
            ok("Firmware: Ver.6.00")
            return
        if major == 0x06 and minor == 0x01:
            if write_mode:
                warn("检测到 Ver.6.01。PDT 注入允许继续；如果写入后无效果，属于正常现象。")
            else:
                ok("Firmware: Ver.6.01")
            return
        warn(f"Firmware version is not 6.00/6.01: {major}.{minor:02d}")
        return
    warn("Firmware version could not be identified. PDT injection is allowed to continue.")


def read_pdt(pmca, dev, from_memory=True):
    payload = b"\x01" if from_memory else b""
    source = "mem1" if from_memory else "mem0"
    res, data = send_adjust(pmca, dev, 0x603, 5, payload)
    if res != 0 or not data:
        raise RuntimeError(f"PDT read failed: res={res} len={len(data) if data else 0}")
    ok(f"PDT read ok ({source}): {len(data)} bytes sha256={sha256(data)[:16]}")
    return data


def read_pdt_status(pmca, dev):
    res, data = send_adjust(pmca, dev, 0x603, 6)
    if res != 0 or not data:
        warn(f"PDT status failed: res={res} len={len(data) if data else 0}")
        return None
    ok(f"PDT status len={len(data)} head={data[:32].hex()}")
    return data


def validate_blob(blob):
    if len(blob) != EXPECTED_PDT_LEN:
        raise RuntimeError(
            f"PDT length is {len(blob)}, expected {EXPECTED_PDT_LEN}. Offset assumptions are unsafe."
        )
    bad = []
    for index, bank in enumerate(parse_banks(blob)):
        if bank["stored_checksum"] != bank["calculated_checksum"]:
            bad.append(index)
    if bad:
        raise RuntimeError(
            "BK4 checksum mismatch in bank(s) "
            + ", ".join(str(x) for x in bad)
            + "。先停止写入，保留快照检查。"
        )


def write_pdt(pmca, dev, blob):
    payload = (0).to_bytes(4, "little") + blob
    started = time.time()
    res, _data = send_adjust(pmca, dev, 0x603, 4, payload)
    elapsed = time.time() - started
    if res != 0:
        raise RuntimeError(f"PDT write failed: res={res} after {elapsed:.1f}s")
    ok(f"PDT write accepted: res={res} elapsed={elapsed:.1f}s")


def save_pdt(pmca, dev):
    res, _data = send_adjust(pmca, dev, 0x603, 3, (0).to_bytes(2, "little"))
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
    register_service_stop(pmca, dev)
    if not read_hasp(pmca, dev):
        raise RuntimeError("HASP check failed. Session state is not trusted.")
    version = read_fw_version(pmca, dev)
    log_firmware_gate(version, write_mode=write_mode)
    return pmca, dev


def patch_offsets(blob, edits):
    validate_blob(blob)
    patched = bytearray(blob)
    changes = []
    touched_banks = set()
    banks = parse_banks(blob)
    for off, value in edits:
        if not 0 <= off < len(patched):
            raise RuntimeError(f"offset out of range: 0x{off:X}")
        value &= 0xFF
        old = patched[off]
        if old != value:
            changes.append((off, old, value))
            patched[off] = value
            for index, bank in enumerate(banks):
                if bank["off"] <= off < bank["end"]:
                    touched_banks.add(index)
                    break

    for index in sorted(touched_banks):
        bank = parse_banks(bytes(patched))[index]
        checksum = bank_checksum(bytes(patched[bank["off"]:bank["end"]]))
        struct.pack_into("<I", patched, bank["off"] + 0x20, checksum)
        ok(f"bank{index} checksum updated: 0x{checksum:08X}")

    validate_blob(bytes(patched))
    return bytes(patched), changes


def write_and_verify(pmca, dev, before, patched, changed, verify_offsets):
    step("Writing patched PDT.")
    write_pdt(pmca, dev, patched)
    save_pdt(pmca, dev)
    time.sleep(1.0)

    step("Reading back mem1 PDT.")
    after = read_pdt(pmca, dev, from_memory=True)
    save_snapshot(after, "after")
    validate_blob(after)

    mismatches = [off for off, _old, value in changed if after[off] != value]
    if mismatches:
        fail("Read-back mismatch at " + ", ".join(f"0x{x:X}" for x in mismatches))
        return after, False

    expected = set(verify_offsets) | checksum_offsets(before)
    unexpected = []
    common = min(len(before), len(after))
    diffs = [i for i in range(common) if before[i] != after[i]]
    for off in diffs:
        if off not in expected:
            unexpected.append(off)

    ok(f"Read-back matched target values. Total byte differences: {len(diffs)}")
    if diffs:
        preview = ", ".join(f"0x{i:X}" for i in diffs[:24])
        ok(f"Diff offsets preview: {preview}")
    if unexpected:
        warn("存在目标字段之外的差异。多数是运行时计数器；先保留快照和日志。")
    return after, True


def print_cold_boot_steps(final_check):
    print("", flush=True)
    step("Manual cold boot is required:")
    print("  1. Disconnect USB", flush=True)
    print("  2. Remove battery for at least 30 seconds", flush=True)
    print("  3. Boot camera", flush=True)
    print(f"  4. {final_check}", flush=True)

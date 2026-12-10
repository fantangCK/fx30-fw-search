#!/usr/bin/env python3
"""Offline FX30 Pilot DT_INIT hook patch builder (official Pilot-fx30 port).

Applies the four patches from the official giggity-flip/Pilot-fx30 port
(targets/fx30/patch.json, commit 495970b, data copied verbatim into
pilot-fx30-patch.json next to this file):

  1. post_fsys_mount_branch  appFw+0x1591ccc: ldp epilogue -> b 0x3d13930
  2. post_fsys_mount_dlopen_island  896 bytes code+strings at 0x3d13930
     (PT_LOAD[0] tail slack: 1035 available, 899 used - no overlap)
  3. pt_load0_p_filesz  0x3d1392d -> 0x3d13cb0
  4. pt_load0_p_memsz   likewise

The island dlopens /usr/lib/pilot_fx30.so (RTLD_NOW|RTLD_GLOBAL) at the end
of appFw DT_INIT and writes PBT1 boot-trace records to
/tmp_wbshd/pilot-fx30-boot.bin.

Chain-safety: all four patch windows are disjoint from every menu/burst
patch region in this repository, so this patch composes with
patch-appfw-rawmenu.py in either order. Preimage validation is always
enforced; the official output SHA-256 is only checked when the input is
the pristine 6.01 binary.

This tool only reads/writes local files. It never touches a camera.
"""

import argparse
import hashlib
import json
from pathlib import Path

APPFW_SHA256 = "72d9136ff0ace1a10220f3da354fb61b1b8aa61236b62f5a42d5cbe4afb24883"
PATCHED_SHA256 = "7bc8582f98c06554c2e8a84e59a60c61f4bd6501b03c099bc4355d34b02f6ce5"
APPFW_SIZE = 79_032_104
PROFILE = "pilot-fx30-official-495970b"

PATCH_MAP = Path(__file__).resolve().with_name("pilot-fx30-patch.json")


def load_patches():
    m = json.loads(PATCH_MAP.read_text(encoding="utf-8"))
    if m.get("schema") != "pilot.patch-map.v1":
        raise ValueError("pilot-fx30-patch.json is not a pilot.patch-map.v1 document")
    if m["target"].get("binary_sha256") != APPFW_SHA256:
        raise ValueError("patch-map target sha256 differs from pristine 6.01 appFw.so")
    if m["target"].get("patched_binary_sha256") != PATCHED_SHA256:
        raise ValueError("patch-map patched sha256 differs from recorded constant")
    sites = []
    for p in m["patches"]:
        before = bytes.fromhex(p["original_bytes"])
        after = bytes.fromhex(p["target_bytes"])
        if len(before) != len(after):
            raise ValueError("site %s: unequal before/after lengths" % p["id"])
        sites.append({
            "id": p["id"],
            "offset": int(p["file_offset"], 16) if isinstance(p["file_offset"], str) else int(p["file_offset"]),
            "before": before,
            "after": after,
        })
    return sites


def patch_bytes(source: bytes, expected_sha256: str = APPFW_SHA256):
    if len(source) != APPFW_SIZE:
        raise ValueError("appFw.so size mismatch: %d" % len(source))
    input_sha = hashlib.sha256(source).hexdigest()
    pristine = input_sha == APPFW_SHA256
    if expected_sha256 is not None and input_sha != expected_sha256:
        raise ValueError("appFw.so input sha256 mismatch: %s" % input_sha)
    sites = load_patches()
    output = bytearray(source)
    applied = []
    for site in sites:
        off = site["offset"]
        window = bytes(output[off:off + len(site["before"])])
        if window != site["before"]:
            raise ValueError("site %s: preimage mismatch at 0x%x" % (site["id"], off))
        output[off:off + len(site["after"])] = site["after"]
        applied.append({"id": site["id"], "offset": "0x%x" % off, "length": len(site["after"])})
    result = bytes(output)
    output_sha = hashlib.sha256(result).hexdigest()
    if pristine and output_sha != PATCHED_SHA256:
        raise ValueError("patched output sha256 mismatch: %s" % output_sha)
    audit = {
        "profile": PROFILE,
        "input_sha256": input_sha,
        "output_sha256": output_sha,
        "official_output_verified": pristine,
        "sites": applied,
    }
    return result, audit


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--audit", type=Path)
    a = ap.parse_args()
    patched, audit = patch_bytes(a.input.read_bytes())
    if a.output.resolve() == a.input.resolve():
        raise ValueError("refusing to overwrite the input image")
    a.output.write_bytes(patched)
    if a.audit:
        a.audit.write_text(json.dumps(audit, indent=2, sort_keys=True) + "\n")
    print("PILOT_PATCH_OK", audit["output_sha256"])


if __name__ == "__main__":
    main()

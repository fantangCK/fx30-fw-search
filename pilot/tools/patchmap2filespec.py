#!/usr/bin/env python3
"""Convert pilot.patch-map.v1 (targets/<model>/patch.json) AP section into
pilot.patch.v1 kind=file spec consumable by `pilot.py image`.

Usage: patchmap2filespec.py <patch-map.json> <out-file-spec.json>
"""
import json
import sys


def hx(value):
    """Normalize int/hex-str to hex string without 0x."""
    if isinstance(value, str):
        return int(value, 16)
    return int(value)


def main():
    m = json.load(open(sys.argv[1], encoding="utf-8-sig"))
    if m.get("schema") != "pilot.patch-map.v1":
        raise SystemExit("not a pilot.patch-map.v1 document")
    target = m["target"]
    patches = []
    for p in m["patches"]:
        off = hx(p.get("file_offset", p.get("va", 0)))
        before = p.get("original_bytes")
        after = p.get("target_bytes")
        if not before or not after or before.startswith("TODO"):
            raise SystemExit(f"patch {p.get('id')}: missing bytes")
        patches.append({
            "id": p["id"].replace("_", "-"),
            "offset": off,
            "before": before,
            "after": after,
        })
    spec = {
        "schema": "pilot.patch.v1",
        "id": "fx30-ap-dtinit-hook",
        "kind": "file",
        "target": {
            "model": target["model"],
            "firmware": target.get("firmware", "unknown"),
            "component": "appFw.so",
            "sha256": target["binary_sha256"],
            "patched_sha256": target["patched_binary_sha256"],
            "size_bytes": target["binary_size"],
        },
        "patches": patches,
    }
    json.dump(spec, open(sys.argv[2], "w", encoding="utf-8", newline="\n"), indent=2)
    print(f"wrote {sys.argv[2]}: {len(patches)} patch sites")


if __name__ == "__main__":
    main()

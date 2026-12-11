"""Check an offline FX30 6.01 av-cam.bin or generate a separate test image."""

import argparse
import hashlib
import json
from pathlib import Path


DESIGN = (
    Path(__file__).resolve().parents[3]
    / "reference/fx30-open-gate-test/windows/tools/modding/designs/avdec8k_fx30_v1.json"
)


def classify(image, design):
    sites = design["code_sites"] + design["data_sites"]
    stock_image = bytearray(image)
    states = set()
    for site in sites:
        offset = int(site["file_off"], 16)
        old, new = bytes.fromhex(site["old"]), bytes.fromhex(site["new"])
        observed = image[offset:offset + len(old)]
        if observed not in (old, new):
            return "unknown"
        states.add("stock" if observed == old else "patched")
        stock_image[offset:offset + len(old)] = old
    if hashlib.sha256(stock_image).hexdigest() != design["artifact_sha256"]:
        return "unknown"
    return states.pop() if len(states) == 1 else "mixed"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path, help="create a new patched image for offline testing")
    args = parser.parse_args()
    design = json.loads(DESIGN.read_text(encoding="utf-8"))
    image = args.image.read_bytes()
    state = classify(image, design)
    if args.output is not None:
        if state != "stock":
            parser.error(f"expected a verified stock image, got {state}")
        patched = bytearray(image)
        for site in design["code_sites"] + design["data_sites"]:
            offset = int(site["file_off"], 16)
            replacement = bytes.fromhex(site["new"])
            patched[offset:offset + len(replacement)] = replacement
        if classify(patched, design) != "patched":
            parser.error("generated image failed verification")
        with args.output.open("xb") as output:
            output.write(patched)
        return 0
    print(state)
    return 0 if state in ("stock", "patched") else 1


if __name__ == "__main__":
    raise SystemExit(main())

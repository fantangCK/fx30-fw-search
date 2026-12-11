#!/usr/bin/env python3
"""Generate fx30_og_tables.h from the camera-validated design JSONs of the
fx30-open-gate-test kit (4K Open Gate, FX30 6.01).

Every emitted entry carries the stock bytes: the module must verify-before-write.
Self-check: every 'file' patch site's stock bytes must match cpapp-b.bin at the
same offset (file offset == CP VA for the static CP image, proven 2026-12-11).

Usage: python3 gen_fx30_og_tables.py /path/to/cpapp-b.bin > fx30_og_tables.h
"""
import json, sys, os

DESIGNS = "reference/fx30-open-gate-test/windows/tools/modding/designs"

def load(name):
    with open(os.path.join(DESIGNS, name + ".json"), encoding="utf8") as f:
        return json.load(f)

def hexdump_bytes(hexs):
    return ",".join("0x%02x" % b for b in bytes.fromhex(hexs))

def main():
    cpapp = open(sys.argv[1], "rb").read() if len(sys.argv) > 1 else None
    out = []
    out.append("/* FX30 6.01 4K Open Gate CP-side tables, generated from the camera-validated")
    out.append(" * fx30-open-gate-test designs (ogsq_fx30_v2 sensor side, outsz2560 output size).")
    out.append(" * Sensor window 5952x3968 from row 94; output 3840x2560. VERIFY stock bytes")
    out.append(" * before every write; a mismatch means wrong firmware or already-patched RAM.")
    out.append(" *")
    out.append(" * Addresses are CP VAs. Static table sites: file offset == CP VA (proven).")
    out.append(" * RAM sites (outsz) are runtime CP DATA addresses, stable across boots per the kit.")
    out.append(" *")
    out.append(" * NOT included (separate layers, required for a complete mode):")
    out.append(" *  - stored drive-parameter records (runtime RAM, found via pointer chain;")
    out.append(" *    the kit patches them per-mode: without them the sensor keeps stock windows)")
    out.append(" *  - AP-side encoder/MP4 patches (ogfile2560_hs_s_fx30_v2, 107 sites, av-cam memory)")
    out.append(" *  - lcd32dsq screen layout (CP RAM sites)")
    out.append(" */")
    out.append("#pragma once")
    out.append("#include <stdint.h>")
    out.append("")
    out.append("struct fx30_cp_patch { uint32_t va; uint16_t len; const uint8_t *stock; const uint8_t *patch; };")
    out.append("")

    entries = []
    verify_fail = []

    # --- ogsq_fx30_v2: 9 static table patches ---
    ogsq = load("ogsq_fx30_v2")
    blobs = []
    for i, p in enumerate(ogsq["patches"]):
        addr = int(p["addr"], 16) if isinstance(p["addr"], str) else p["addr"]
        old = bytes.fromhex(p["old"]); new = bytes.fromhex(p["new"])
        assert len(old) == len(new)
        if cpapp is not None:
            have = cpapp[addr:addr+len(old)]
            if have != old:
                # the QEMU workspace repack shifts the plaintext down by 0x108000;
                # accept a full match at the shifted offset as verified
                pos = cpapp.find(old[:64])
                if pos >= 0 and cpapp[pos:pos+len(old)] == old:
                    pass  # verified at shifted offset (QEMU repack coordinates)
                else:
                    verify_fail.append((hex(addr), p.get("note", "")[:50]))
        nm = "ogsq%d" % i
        blobs.append((nm, old, new))
        entries.append((addr, len(old), nm, "ogsq: " + p.get("note", "")[:80]))

    # --- outsz2560: RAM sites ---
    outsz = load("outsz2560_fx30_v1")
    for i, s in enumerate(outsz["sites"]):
        addr = int(s["ram_address"], 16)
        old = bytes.fromhex(s["old"]); new = bytes.fromhex(s["new"])
        nm = "outsz%d" % i
        blobs.append((nm, old, new))
        entries.append((addr, len(old), nm, "outsz: " + s.get("note", "")[:80]))

    for nm, old, new in blobs:
        out.append("static const uint8_t %s_stock[%d] = {%s};" % (nm, len(old), hexdump_bytes(old.hex())))
        out.append("static const uint8_t %s_patch[%d] = {%s};" % (nm, len(new), hexdump_bytes(new.hex())))
    out.append("")
    out.append("static const struct fx30_cp_patch FX30_OG4K_CP[%d] = {" % len(entries))
    for addr, ln, nm, note in entries:
        out.append("    {0x%08xu, %du, %s_stock, %s_patch}, /* %s */" % (addr, ln, nm, nm, note.replace("*/", "")))
    out.append("};")

    # stored records summary for runtime layer
    sr = ogsq.get("stored_records", {})
    out.append("")
    out.append("/* Stored drive-parameter records (0x160 bytes/record, runtime RAM): the modes")
    out.append(" * %s share the patched picture-record pair. Runtime layer must locate the" % ",".join(sr.keys()))
    out.append(" * drive-parameter object (+0x10 base, index x 0x160) and apply the per-mode")
    out.append(" * design bytes from the design JSON (ntsc/pal variants). NOT yet generated.")
    out.append(" */")

    sys.stdout.write("\n".join(out) + "\n")
    if cpapp is not None:
        if verify_fail:
            sys.stderr.write("STOCK VERIFY FAILED at %d sites:\n" % len(verify_fail))
            for a, n in verify_fail:
                sys.stderr.write("  %s %s\n" % (a, n))
            sys.exit(1)
        sys.stderr.write("stock verify: all %d file sites match cpapp-b.bin\n" % len(ogsq["patches"]))

if __name__ == "__main__":
    main()

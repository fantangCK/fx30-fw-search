#!/usr/bin/env python3
"""FX30 appFw.so Pilot hook point analyzer.

Extracts everything needed to fill targets/fx30/patch.json from the FX30 6.01
appFw.so binary: DT_INIT location + epilogue hook candidates, PT_LOAD[0]
geometry and slack, dlopen/dlsym PLT/GOT, and end-of-segment island space.

Usage (WSL):  python3 analyze-fx30.py /root/fx30/fx30-qemu/runtime/analysis/ui-originals/appFw.so
Output: JSON to stdout + human readable summary to stderr.
"""
import json
import struct
import sys


def u16(d, o): return struct.unpack_from('<H', d, o)[0]
def u32(d, o): return struct.unpack_from('<I', d, o)[0]
def u64(d, o): return struct.unpack_from('<Q', d, o)[0]


def parse_elf(data):
    assert data[:4] == b'\x7fELF', 'not ELF'
    assert data[4] == 2, 'not 64-bit'
    e_phoff = u64(data, 0x20)
    e_shoff = u64(data, 0x28)
    e_phentsize = u16(data, 0x36)
    e_phnum = u16(data, 0x38)
    ph = []
    for i in range(e_phnum):
        base = e_phoff + i * e_phentsize
        ph.append({
            'index': i,
            'type': u32(data, base),
            'offset': u64(data, base + 8),
            'vaddr': u64(data, base + 16),
            'filesz': u64(data, base + 32),
            'memsz': u64(data, base + 40),
            'phoff': base,
        })
    # dynamic section: find DT_INIT/DT_INIT_ARRAY/DT_PLTGOT
    dt = {}
    dyn = None
    for p in ph:
        if p['type'] == 2:  # PT_DYNAMIC
            dyn = p
            break
    if dyn:
        pos = dyn['offset']
        end = pos + dyn['filesz']
        while pos < end:
            tag = struct.unpack_from('<q', data, pos)[0]
            val = u64(data, pos + 8)
            if tag == 0:
                break
            dt[tag] = val
            pos += 16
    return ph, dt


def main(path):
    data = open(path, 'rb').read()
    ph, dt = parse_elf(data)
    out = {'binary_size': len(data), 'binary_sha256': None}
    import hashlib
    out['binary_sha256'] = hashlib.sha256(data).hexdigest()

    pt0 = next(p for p in ph if p['type'] == 1)
    out['pt_load0'] = {k: hex(pt0[k]) if isinstance(pt0[k], int) else pt0[k]
                       for k in ('offset', 'vaddr', 'filesz', 'memsz')}
    out['pt_load0_va_equals_offset'] = pt0['offset'] == pt0['vaddr']
    # slack before next load segment
    loads = sorted((p for p in ph if p['type'] == 1), key=lambda p: p['offset'])
    nxt = None
    for i, p in enumerate(loads):
        if p is pt0 or (p['offset'] == pt0['offset'] and p['vaddr'] == pt0['vaddr']):
            if i + 1 < len(loads):
                nxt = loads[i + 1]
            break
    end0 = pt0['offset'] + pt0['filesz']
    out['pt_load0_end'] = hex(end0)
    if nxt:
        out['next_load_offset'] = hex(nxt['offset'])
        out['slack_bytes'] = nxt['offset'] - end0
    else:
        out['slack_bytes'] = len(data) - end0
    # DT_INIT (12) / DT_INIT_ARRAY (25)
    out['dt_init_va'] = hex(dt.get(12, 0)) or None
    out['dt_init_array_va'] = hex(dt.get(25, 0)) or None
    out['dt_pltgot_va'] = hex(dt.get(3, 0)) or None

    # scan the init function tail for epilogue pattern: ldp x29,x30,[sp],#0x10 ; ret
    # encoding ldp x29,x30,[sp],#0x10 = fd 7b c1 a8 ; ret = c0 03 5f d6
    hook = None
    init_va = dt.get(12, 0)
    if init_va and pt0['offset'] == pt0['vaddr']:
        off = init_va  # va==offset per coordinate rule
        window = data[off:off + 0x400]
        pat = bytes.fromhex('fd7bc1a8c0035fd6')
        idx = window.find(pat)
        if idx >= 0:
            hook = off + idx
    out['hook_site_va'] = hex(hook) if hook else None

    # dlopen/dlsym in PLT: scan .plt relocations is complex; cheap heuristic:
    # find string references is overkill — report whether dynsym has them via strings table scan
    out['notes'] = 'dlopen/dlsym PLT extraction requires reloc analysis; check with objdump -R'
    print(json.dumps(out, indent=2))
    return out


if __name__ == '__main__':
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    main(sys.argv[1])

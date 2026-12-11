#!/usr/bin/env python3
# gamma-bridge2.py -- fast version: one numpy pass for the reference probe's
# first u64, verify 64B at candidates, then targeted-verify sibling probes at
# expected offsets relative to each confirmed hit.
import os, sys
import numpy as np

CHUNK = 32 * 1024 * 1024
OVERLAP = 4096
CPAPP = '/root/fx30/fx30-qemu/runtime/analysis/menu-root/cp/cpapp-b.bin'

data = open(CPAPP, 'rb').read()
probe_offsets = [0x0, 0x100000, 0x500000, 0xb1b400, 0xce2800, 0xce6400, 0xcea000, 0xd00000]
probes = {off: data[off:off+64] for off in probe_offsets}
REF = 0xce6400  # long monotone curve -- extremely distinctive
ref_blob = probes[REF]
ref_sig = np.frombuffer(ref_blob[:8], dtype='<u8')[0]
print('ref sig %#x' % ref_sig, flush=True)

def find_qemu_pid():
    for pid in os.listdir('/proc'):
        if not pid.isdigit():
            continue
        try:
            with open('/proc/%s/cmdline' % pid, 'rb') as f:
                cl = f.read()
            if b'qemu-system' in cl and b'-m' in cl:
                return int(pid)
        except Exception:
            pass
    return None

pid = find_qemu_pid()
if not pid:
    sys.exit('no qemu process')
print('qemu pid', pid, flush=True)

regs = []
with open('/proc/%d/maps' % pid) as f:
    for line in f:
        parts = line.split()
        if len(parts) < 2 or 'r' not in parts[1]:
            continue
        start, end = (int(x, 16) for x in parts[0].split('-'))
        size = end - start
        name = parts[-1] if len(parts) >= 6 else ''
        if size < 0x100000:
            continue
        if name.startswith('/') and ('.so' in name or '/usr' in name or '/lib' in name):
            continue
        regs.append((start, size, name))
print('scanning %d regions, %d MB total' % (len(regs), sum(s for _, s, _ in regs) >> 20), flush=True)

mem = os.open('/proc/%d/mem' % pid, os.O_RDONLY)
candidates = []
scanned = 0
for base, size, name in regs:
    pos = 0
    tail = b''
    while pos < size:
        want = min(CHUNK, size - pos)
        try:
            os.lseek(mem, base + pos, os.SEEK_SET)
            buf = os.read(mem, want)
        except OSError:
            break
        if not buf:
            break
        hay = tail + buf
        hay_off = base + pos - len(tail)
        arr = np.frombuffer(hay, dtype='<u8')
        idx = np.nonzero(arr == ref_sig)[0]
        for i in idx:
            boff = i * 8
            if hay[boff:boff+64] == ref_blob:
                candidates.append(hay_off + boff)
        scanned += len(buf)
        tail = hay[-OVERLAP:]
        pos += len(buf)
print('scanned %d MB, %d candidates' % (scanned >> 20, len(candidates)), flush=True)
print('candidates:', ['%#x' % c for c in candidates[:10]], flush=True)

# targeted verification: read 64 bytes at ram offset directly
def read_at(addr, n):
    try:
        os.lseek(mem, addr, os.SEEK_SET)
        return os.read(mem, n)
    except OSError:
        return b''

print('--- image consistency check ---', flush=True)
for c in candidates[:6]:
    ok = []
    for off in probe_offsets:
        expect = c + (off - REF)
        got = read_at(expect, 64)
        ok.append((off, got == probes[off]))
    n_ok = sum(1 for _, v in ok if v)
    print('hit @ %#x: %d/%d probes match' % (c, n_ok, len(probe_offsets)), flush=True)
    for off, v in ok:
        print('   file %#010x -> ram %#x  %s' % (off, c + (off - REF), 'MATCH' if v else 'DIFF'), flush=True)
os.close(mem)

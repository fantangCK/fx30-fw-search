#!/usr/bin/env python3
# scan-cp-matrices.py -- scan QEMU guest RAM for Sony U0D-style white-preserving
# 3x3 Q10 matrix grids (Creative Look / Lmat tables). WSL host side, root.
# Streams /proc/<qemu>/mem, numpy-vectorized, no full-RAM buffering.
import os, sys, struct, hashlib
import numpy as np

CHUNK = 32 * 1024 * 1024
OVERLAP = 4096
OUTDIR = '/root/cp-scan'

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

def scan_regions(pid):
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
            if name.startswith('/') and '.so' in name:
                continue
            if name.startswith('/usr') or name.startswith('/lib'):
                continue
            regs.append((start, size, name))
    return regs

def hit_positions(arr):
    a = arr.astype(np.int32)
    r0 = a[:-8] + a[1:-7] + a[2:-6]
    r1 = a[3:-5] + a[4:-4] + a[5:-3]
    r2 = a[6:-2] + a[7:-1] + a[8:]
    ok = (abs(r0 - 1024) < 124) & (abs(r1 - 1024) < 124) & (abs(r2 - 1024) < 124)
    d0 = a[:-8]; d1 = a[4:-4]; d2 = a[8:]
    ok &= (d0 > 500) & (d0 < 1700) & (d1 > 500) & (d1 < 1700) & (d2 > 500) & (d2 < 1700)
    return np.nonzero(ok)[0]

def chain_len(mask_set, pos):
    n = 0
    while pos + n * 9 in mask_set:
        n += 1
    return n

def main():
    pid = find_qemu_pid()
    if not pid:
        print('NO_QEMU'); return 1
    os.makedirs(OUTDIR, exist_ok=True)
    regs = scan_regions(pid)
    total = sum(r[1] for r in regs)
    print('pid', pid, 'regions', len(regs), 'scannable', hex(total))
    mem = os.open('/proc/%d/mem' % pid, os.O_RDONLY)
    all_hits = []  # (region_base, region_off, chain)
    scanned = 0
    for base, size, name in regs:
        pos = 0
        while pos < size:
            n = min(CHUNK, size - pos)
            try:
                buf = os.pread(mem, n, base + pos)
            except OSError:
                pos += n; continue
            if len(buf) < 0x1000:
                pos += n; continue
            arr = np.frombuffer(buf, dtype='<i2')
            hpos = hit_positions(arr)
            if len(hpos):
                mset = set(int(x) for x in hpos)
                best = {}
                for p in hpos:
                    p = int(p)
                    if (p - 9) in mset:
                        continue
                    c = chain_len(mset, p)
                    if c >= 8:
                        best[p] = c
                for p, c in best.items():
                    all_hits.append((base, pos + p * 2, c, len(hpos)))
            pos += n - OVERLAP if n == CHUNK else n
            scanned += n
    os.close(mem)
    print('scanned', hex(scanned), 'chain-hits', len(all_hits))
    with open(os.path.join(OUTDIR, 'hits.txt'), 'w') as f:
        for base, off, c, nh in all_hits:
            f.write('%x %x chain=%d rawhits=%d\n' % (base, off, c, nh))
    for base, off, c, nh in sorted(all_hits, key=lambda x: -x[2])[:24]:
        print('region %x i16off %x chain %d (raw %d)' % (base, off, c, nh))
    return 0

if __name__ == '__main__':
    sys.exit(main() or 0)

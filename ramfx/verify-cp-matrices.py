#!/usr/bin/env python3
# verify-cp-matrices.py -- analyze scan hits: extract matrix grids, test stride-768
# slot layout, SHA-256 compare against wildcard a6700 stock 5-slot reference.
import os, sys, struct, hashlib
import numpy as np

OUTDIR = '/root/cp-scan'
A6700_STOCK_SHA256 = bytes.fromhex(
    'e210080cc0a73beeb888f1913a738386669c211cc6d6a8a942d174fe33fad76c')

def find_qemu_pid():
    for pid in os.listdir('/proc'):
        if not pid.isdigit():
            continue
        try:
            with open('/proc/%s/cmdline' % pid, 'rb') as f:
                if b'qemu-system' in cl_bytes(f):
                    return int(pid)
        except Exception:
            pass
    return None

def cl_bytes(f):
    return f.read()

def main():
    pid = None
    for p in os.listdir('/proc'):
        if not p.isdigit():
            continue
        try:
            with open('/proc/%s/cmdline' % p, 'rb') as f:
                if b'qemu-system' in f.read():
                    pid = int(p); break
        except Exception:
            pass
    if not pid:
        print('NO_QEMU'); return 1
    mem = os.open('/proc/%d/mem' % pid, os.O_RDONLY)
    hits = []
    with open(os.path.join(OUTDIR, 'hits.txt')) as f:
        for line in f:
            parts = line.split()
            if len(parts) >= 2:
                hits.append((int(parts[0], 16), int(parts[1], 16),
                             int(parts[2].split('=')[1]) if len(parts) > 2 else 0))
    print('hits', len(hits))
    report = []
    seen_regions = set()
    for base, off, chain in hits:
        addr = base + off
        if addr in seen_regions:
            continue
        # grab 64KB window around hit
        start = addr - 4096
        try:
            buf = os.pread(mem, 72 * 1024, start)
        except OSError:
            continue
        arr = np.frombuffer(buf, dtype='<i2').astype(np.int32)
        center = 2048  # i16 index of hit within arr
        # count white-preserving cells across whole window, find dense span
        n = len(arr) - 9
        r0 = arr[:n] + arr[1:n+1] + arr[2:n+2]
        r1 = arr[3:n+3] + arr[4:n+4] + arr[5:n+5]
        r2 = arr[6:n+6] + arr[7:n+7] + arr[8:n+8]
        ok = (abs(r0-1024) < 124) & (abs(r1-1024) < 124) & (abs(r2-1024) < 124)
        idx = np.nonzero(ok)[0]
        # stride-9 consecutive run detection around center
        cells = []
        for i in idx:
            if abs(int(i) - center) < 3000:
                cells.append(int(i))
        # estimate grid extent: longest stride-9 run in window
        mset = set(int(i) for i in idx)
        best_run = 0; best_start = 0
        for i in idx:
            i = int(i)
            if (i - 9) in mset:
                continue
            c = 0
            while i + c * 9 in mset:
                c += 1
            if c > best_run:
                best_run = c; best_start = i
        if best_run < 16:
            continue
        seen_regions.add(addr)
        abs_start = start + best_start * 2
        report.append(dict(abs_addr=abs_start, run=best_run, base=base, off=off))
        # dump 4 slot-candidates (768B stride x 12 slots) for hashing trials
        raw = bytes(buf[best_start*2: best_start*2 + 768*12])
        fn = os.path.join(OUTDIR, 'grid-%x.bin' % abs_start)
        with open(fn, 'wb') as f:
            f.write(raw)
        # hash trials: alignments of 5 slots x 576B at stride 768 within window
        found = ''
        for back in range(0, 768*10, 2):
            s = best_start*2 - back
            if s < 0 or s + 768*9 + 576 > len(buf):
                continue
            cat = b''.join(bytes(buf[s + k*768: s + k*768 + 576]) for k in (0, 2, 4, 6, 8))
            if hashlib.sha256(cat).digest() == A6700_STOCK_SHA256:
                found = 'A6700_STOCK_MATCH at -%d' % back
                break
        print('grid@%x run=%d cells %s' % (abs_start, best_run, found))
    os.close(mem)
    with open(os.path.join(OUTDIR, 'grids.txt'), 'w') as f:
        for r in report:
            f.write('%x run=%d\n' % (r['abs_addr'], r['run']))
    print('grids written', len(report))
    return 0

if __name__ == '__main__':
    sys.exit(main() or 0)

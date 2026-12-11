#!/usr/bin/env python3
# gamma-probe.py -- structural recon of cpapp-b.bin gamma region (0xa90000-0xec0000)
# Goal: extract exact byte signatures of gamma curves for the RAM bridge scan.
import sys
import numpy as np

data = open('/root/fx30/fx30-qemu/runtime/analysis/menu-root/cp/cpapp-b.bin', 'rb').read()
print('file size %#x' % len(data))

# scan the low-entropy table zone for monotone-increasing u16 runs (gamma curve shape)
zone_start, zone_end = 0xa90000, 0xec0000
u16 = np.frombuffer(data[zone_start:zone_end], dtype='<u2')

# a gamma curve: long monotone non-decreasing run of u16, values 0..~1023 or 0..4095
# find runs of length >= 64 where diff >= 0 mostly
best = []
i = 0
arr = u16.astype(np.int32)
step = 1
# block scan: for each 1024-byte (512 u16) aligned block, measure monotonicity
for blk in range(0, len(u16) - 512, 512):
    w = arr[blk:blk+512]
    d = np.diff(w)
    mono = np.mean(d >= 0)
    if mono > 0.9 and w[-1] - w[0] > 100 and w[-1] < 70000:
        best.append((zone_start + blk*2, mono, int(w[0]), int(w[-1]), int(np.max(w))))

print('monotone 1KB blocks: %d' % len(best))
for off, mono, v0, v1, vmax in best[:24]:
    print('  %#08x mono=%.2f first=%d last=%d max=%d' % (off, mono, v0, v1, vmax))

# cluster the hits: group consecutive blocks
if best:
    clusters = []
    cur = [best[0][0]]
    for b in best[1:]:
        if b[0] - cur[-1] <= 0x400:
            cur.append(b[0])
        else:
            clusters.append((cur[0], cur[-1]))
            cur = [b[0]]
    clusters.append((cur[0], cur[-1]))
    print('clusters: %d' % len(clusters))
    for c0, c1 in clusters[:20]:
        print('  %#08x .. %#08x  span %#x' % (c0, c1, c1 - c0 + 0x400))

#!/usr/bin/env python3
"""Convert all *.ppm in a directory to *.png (pure python, no PIL)."""
import sys
import zlib
import struct
from pathlib import Path


def ppm_to_png(src, dst):
    data = Path(src).read_bytes()
    # P6 header: magic whitespace w whitespace h whitespace maxval single-whitespace raw
    idx = 0
    fields = []
    while len(fields) < 4:
        # skip whitespace/comments
        while idx < len(data) and data[idx:idx+1].isspace():
            idx += 1
        if data[idx:idx+1] == b'#':
            while idx < len(data) and data[idx:idx+1] != b'\n':
                idx += 1
            continue
        start = idx
        while idx < len(data) and not data[idx:idx+1].isspace():
            idx += 1
        fields.append(data[start:idx])
    assert fields[0] == b'P6', fields
    w, h, maxv = int(fields[1]), int(fields[2]), int(fields[3])
    idx += 1  # single whitespace after maxval
    raw = data[idx:idx + w * h * 3]
    assert len(raw) == w * h * 3, (len(raw), w * h * 3)
    stride = w * 3
    rows = b''.join(b'\x00' + raw[y * stride:(y + 1) * stride] for y in range(h))

    def chunk(t, d):
        c = struct.pack('>I', len(d)) + t + d
        return c + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)

    png = b'\x89PNG\r\n\x1a\n'
    png += chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
    png += chunk(b'IDAT', zlib.compress(rows, 6))
    png += chunk(b'IEND', b'')
    Path(dst).write_bytes(png)
    return w, h


def main():
    d = Path(sys.argv[1])
    for ppm in sorted(d.glob('*.ppm')):
        png = ppm.with_suffix('.png')
        w, h = ppm_to_png(ppm, png)
        print(png.name, w, h)


if __name__ == '__main__':
    main()

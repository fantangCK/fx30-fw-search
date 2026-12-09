#!/usr/bin/env python3
"""extract-mmca.py — 从 console.log 提取 gzip 传输的 SD 卡镜像并解析 FAT32
用法: python3 extract-mmca.py <console.log> <out.bin>
原理: SHX 通道 cat 二进制经 tty ONLCR 腐蚀 (\n -> \r\n), 此脚本逆向修复。
变换是可逆的: 原 \n -> 线 \r\n; 原 \r 不变。逆转规则: \r 后紧跟 \n 则删 \r。
"""
import sys, zlib, struct

def extract(console_path, out_path):
    data = open(console_path, "rb").read()
    b = data.rfind(b"==BB")
    e = data.rfind(b"==EE")
    if b < 0 or e < b:
        print("markers not found"); return None
    payload = data[b+4:e]
    gzstart = payload.find(b"\x1f\x8b")
    raw = payload[gzstart:]
    out = bytearray()
    i = 0
    while i < len(raw):
        if raw[i] == 0x0d and i+1 < len(raw) and raw[i+1] == 0x0a:
            out.append(0x0a); i += 2
        else:
            out.append(raw[i]); i += 1
    d = zlib.decompressobj(16+zlib.MAX_WBITS)
    img = d.decompress(bytes(out))
    if not d.eof:
        print("WARNING: gzip stream incomplete/corrupt"); return None
    open(out_path, "wb").write(img)
    print(f"extracted {len(img)} bytes -> {out_path}")
    return img

def parse_fat32(img):
    bps = struct.unpack("<H", img[11:13])[0]
    spc, rsvd, nfats = img[13], struct.unpack("<H", img[14:16])[0], img[16]
    fatsz = struct.unpack("<I", img[36:40])[0]
    rootclus = struct.unpack("<I", img[44:48])[0]
    def clus_off(c): return (rsvd + nfats*fatsz)*bps + (c-2)*spc*bps
    def fat_entry(c):
        off = rsvd*bps + c*4
        return struct.unpack("<I", img[off:off+4])[0] & 0x0FFFFFFF if off+4 <= len(img) else None
    def read_chain(start, maxn=500):
        out, c, n = b"", start, 0
        while 2 <= c < 0x0FFFFFF8 and n < maxn:
            off = clus_off(c)
            if off + spc*bps > len(img): break
            out += img[off:off+spc*bps]
            c = fat_entry(c) or 0x0FFFFFFF
            n += 1
        return out
    def parse_dir(data):
        entries = []
        for i in range(0, len(data)-32, 32):
            e = data[i:i+32]
            if e[0] == 0: break
            if e[0] == 0xE5 or e[11] == 0x0F: continue
            entries.append((e[0:8].decode("ascii","replace").strip(),
                            e[8:11].decode("ascii","replace").strip(),
                            (struct.unpack("<H", e[20:22])[0]<<16) | struct.unpack("<H", e[26:28])[0],
                            struct.unpack("<I", e[28:32])[0], e[11]))
        return entries
    return read_chain, parse_dir, rootclus

if __name__ == "__main__":
    img = extract(sys.argv[1], sys.argv[2])
    if img:
        read_chain, parse_dir, rootclus = parse_fat32(img)
        print("ROOT:", parse_dir(read_chain(rootclus)))

#!/usr/bin/env python3
"""seed-extract.py — 从 console.log 的 gzip 传输窗口重建播种卡镜像
流程: 拼接多个 dd 窗口 -> 重组稀疏镜像 -> 提取 PRIVATE/PILOT 文件清单
用法: python3 seed-extract.py <console.log> <outdir>
"""
import sys, zlib, struct, os

def extract_windows(console_path):
    """提取所有 ==BB..==EE 窗口, 返回 [(payload_bytes)]"""
    data = open(console_path, "rb").read()
    windows = []
    pos = 0
    while True:
        b = data.find(b"==BB", pos)
        if b < 0: break
        e = data.find(b"==EE", b)
        if e < 0: break
        payload = data[b+4:e]
        gzstart = payload.find(b"\x1f\x8b")
        if gzstart < 0: break
        raw = payload[gzstart:]
        out = bytearray(); i = 0
        while i < len(raw):
            if raw[i] == 0x0d and i+1 < len(raw) and raw[i+1] == 0x0a:
                out.append(0x0a); i += 2
            else:
                out.append(raw[i]); i += 1
        try:
            d = zlib.decompressobj(16+zlib.MAX_WBITS)
            img = d.decompress(bytes(out))
            if d.eof:
                windows.append(img)
        except Exception:
            pass
        pos = e + 4
    return windows

def parse_fat32(img):
    bps = struct.unpack("<H", img[11:13])[0]
    spc, rsvd, nfats = img[13], struct.unpack("<H", img[14:16])[0], img[16]
    fatsz = struct.unpack("<I", img[36:40])[0]
    rootclus = struct.unpack("<I", img[44:48])[0]
    CSZ = spc*bps
    def clus_off(c): return (rsvd + nfats*fatsz)*bps + (c-2)*CSZ
    def fat_entry(c):
        off = rsvd*bps + c*4
        return struct.unpack("<I", img[off:off+4])[0] & 0x0FFFFFFF if off+4 <= len(img) else None
    def read_chain(start, maxn=500):
        out, c, n = b"", start, 0
        while 2 <= c < 0x0FFFFFF8 and n < maxn:
            off = clus_off(c)
            if off + CSZ > len(img): break
            out += img[off:off+CSZ]
            c = fat_entry(c) or 0x0FFFFFFF
            n += 1
        return out
    def parse_dir(dta):
        entries = []
        for j in range(0, len(dta)-32, 32):
            en = dta[j:j+32]
            if en[0] == 0: break
            if en[0] == 0xE5 or en[11] == 0x0F: continue
            entries.append((en[0:8].decode("ascii","replace").strip(),
                            en[8:11].decode("ascii","replace").strip(),
                            (struct.unpack("<H", en[20:22])[0]<<16) | struct.unpack("<H", en[26:28])[0],
                            struct.unpack("<I", en[28:32])[0], en[11]))
        return entries
    return read_chain, parse_dir, rootclus

if __name__ == "__main__":
    ws = extract_windows(sys.argv[1])
    print(f"extracted {len(ws)} windows:", [len(w) for w in ws])

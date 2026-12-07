#!/usr/bin/env python3
"""Offline FX30 firmware extraction helpers (pure Python, no debugfs needed).

Pipeline: BODYDATA.DAT -> decrypted FDAT -> selective tar members -> ext4 file
extraction. Everything is read-only against the official update package and
self-validating: the caller is expected to compare the extracted appFw.so
SHA-256 against the pinned FX30 6.01 identity.

This tool never touches a camera.
"""

import argparse
import hashlib
import io
import shutil
import struct
import sys
import tarfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
FWTOOL_SDK = REPO_ROOT / "reference" / "fx30-qemu" / "runtime" / "analysis" / "vendor" / "fwtool-sdk"

PART_DIR = "0700_part_image/dev/"
ANALYSIS_PARTS = ("nflasha15",)
ANALYSIS_FILES = (
    "lib/appFw.so",
    "share/app/string_english.uxc",
    "share/app/string_english_f.uxc",
    "share/app/string_english_g.uxc",
)


def step(msg):
    print(f"[STEP] {msg}", flush=True)


def ok(msg):
    print(f"[OK] {msg}", flush=True)


def warn(msg):
    print(f"[WARN] {msg}", flush=True)


def fail(msg):
    print(f"[FAIL] {msg}", flush=True)


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        while True:
            block = stream.read(1 << 24)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def open_decrypted_fdat(bodydata):
    """Return a read-only decrypted FDAT temp file inside the system temp area."""
    sys.path.insert(0, str(FWTOOL_SDK))
    from fwtool.sony import dat as datmod, fdat as fdatmod  # noqa: PLC0415

    import tempfile

    tmp = Path(tempfile.mkdtemp(prefix="fx30-fdat-"))
    plain = tmp / "firmware.fdat"
    step(f"decrypting {bodydata} -> {plain}")
    with open(bodydata, "rb") as source:
        if not datmod.isDat(source):
            raise SystemExit("not a Sony UFU container: " + str(bodydata))
        container = datmod.readDat(source)
        crypter, decrypted = fdatmod.decryptFdat(container.firmwareData)
        with plain.open("wb") as out:
            while True:
                block = decrypted.read(1 << 20)
                if not block:
                    break
                out.write(block)
    size = plain.stat().st_size
    ok(f"decrypted {size} bytes (crypter {crypter})")
    return plain


def fdat_header(stream):
    head = stream.read(0x40)
    if head[:8] != b"UDTRFIRM":
        raise SystemExit("missing UDTRFIRM magic; decryption failed")
    minor, major = head[0x20], head[0x21]
    model, region = struct.unpack_from("<II", head, 0x24)
    fw_off, fw_size = struct.unpack_from("<II", head, 0x30)
    return {
        "version": f"{major:x}.{minor:02x}",
        "model": model,
        "region": region,
        "tar_offset": fw_off,
        "tar_size": fw_size,
    }


def extract_members(fdat_path, members, destination):
    """Extract an allowlist of tar members from the FDAT payload."""
    wanted = set(members)
    destination = Path(destination)
    with open(fdat_path, "rb") as stream:
        info = fdat_header(stream)
        step(f"fdat version {info['version']} model 0x{info['model']:08x} tar@0x{info['tar_offset']:x}")
        stream.seek(info["tar_offset"])
        bounded = io.BytesIO(stream.read(info["tar_size"]))
    found = set()
    with tarfile.open(fileobj=bounded, mode="r|") as archive:
        for entry in archive:
            name = entry.name.lstrip("./")
            if name not in wanted:
                continue
            target = destination / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if entry.isreg():
                step(f"extract {name} ({entry.size} bytes)")
                with archive.extractfile(entry) as source, target.open("wb") as output:
                    while True:
                        block = source.read(1 << 20)
                        if not block:
                            break
                        output.write(block)
                found.add(name)
    missing = wanted - found
    if missing:
        fail("missing tar members: " + ", ".join(sorted(missing)))
        return 1
    ok(f"extracted {len(found)} members into {destination}")
    return 0


# ---------------------------------------------------------------------------
# Minimal read-only ext2/3/4 implementation (extent based files, htree aware)
# ---------------------------------------------------------------------------

INCOMPAT_64BIT = 0x80
EXT4_EXTENTS_FL = 0x00080000
EXT4_INDEX_FL = 0x00001000


class Ext4Error(Exception):
    pass


class Ext4:
    def __init__(self, path):
        self.path = Path(path)
        self.image = open(self.path, "rb")
        self.image.seek(1024)
        sb = self.image.read(1024)
        if len(sb) != 1024 or sb[0x38:0x3A] != b"\x53\xef":
            raise Ext4Error("bad ext superblock magic")
        self.inodes_count = struct.unpack_from("<I", sb, 0x00)[0]
        self.log_block_size = struct.unpack_from("<I", sb, 0x18)[0]
        self.block_size = 1024 << self.log_block_size
        self.inodes_per_group = struct.unpack_from("<I", sb, 0x28)[0]
        self.inode_size = struct.unpack_from("<H", sb, 0x58)[0]
        incompat = struct.unpack_from("<I", sb, 0x60)[0]
        self.desc_size = struct.unpack_from("<H", sb, 0xFE)[0] if incompat & INCOMPAT_64BIT else 32
        self.desc_size = max(self.desc_size, 32)
        self.blocks_per_group = struct.unpack_from("<I", sb, 0x20)[0]
        self.first_data_block = struct.unpack_from("<I", sb, 0x14)[0]
        self.gdt_offset = (self.first_data_block + 1) * self.block_size

    def read_block(self, block, count=1):
        self.image.seek(block * self.block_size)
        data = self.image.read(count * self.block_size)
        if len(data) != count * self.block_size:
            raise Ext4Error(f"short read at block {block}")
        return data

    def group_desc(self, group):
        self.image.seek(self.gdt_offset + group * self.desc_size)
        return self.image.read(self.desc_size)

    def inode_table_block(self, group):
        desc = self.group_desc(group)
        lo = struct.unpack_from("<I", desc, 0x08)[0]
        hi = struct.unpack_from("<I", desc, 0x28)[0] if self.desc_size >= 0x2C else 0
        return (hi << 32) | lo

    def inode(self, number):
        if not 1 <= number <= self.inodes_count:
            raise Ext4Error(f"inode out of range: {number}")
        group, index = divmod(number - 1, self.inodes_per_group)
        table = self.inode_table_block(group)
        off = table * self.block_size + index * self.inode_size
        self.image.seek(off)
        return self.image.read(self.inode_size)

    @staticmethod
    def inode_mode(raw):
        return struct.unpack_from("<H", raw, 0)[0]

    @staticmethod
    def inode_size_of(raw):
        lo = struct.unpack_from("<I", raw, 4)[0]
        hi = struct.unpack_from("<I", raw, 0x6C)[0]
        return (hi << 32) | lo

    def extent_blocks(self, raw):
        """Yield physical block numbers covering the inode's extent tree."""
        flags = struct.unpack_from("<I", raw, 0x20)[0]
        if not flags & EXT4_EXTENTS_FL:
            return self.legacy_blocks(raw)
        iblock = raw[0x28:0x28 + 60]
        blocks = []

        def walk(node):
            magic, entries, _max, depth = struct.unpack_from("<HHHH", node, 0)
            if magic != 0xF30A:
                raise Ext4Error("bad extent magic")
            pos = 12
            for _ in range(entries):
                if depth == 0:
                    logical, length, start_hi, start_lo = struct.unpack_from("<IHHI", node, pos)
                    physical = (start_hi << 32) | start_lo
                    blocks.extend(range(physical, physical + length))
                else:
                    _logical, leaf_lo, leaf_hi = struct.unpack_from("<IIH", node, pos)
                    leaf = (leaf_hi << 32) | leaf_lo
                    walk(self.read_block(leaf))
                pos += 12

        walk(iblock)
        return blocks

    def legacy_blocks(self, raw):
        """ext2-style direct/indirect block mapping (the FX30 partitions are ext2)."""
        pointers = struct.unpack_from("<15I", raw, 0x28)
        per_block = self.block_size // 4
        blocks = list(pointers[:12])

        def indirect(block, depth):
            if not block:
                return
            entries = struct.unpack("<%dI" % per_block, self.read_block(block))
            if depth == 1:
                blocks.extend(entries)
            else:
                for entry in entries:
                    indirect(entry, depth - 1)

        indirect(pointers[12], 1)
        indirect(pointers[13], 2)
        indirect(pointers[14], 3)
        return [b for b in blocks if b]

    def read_file(self, raw, size):
        blocks = self.extent_blocks(raw)
        out = bytearray()
        for logical, physical in enumerate(blocks):
            need = size - logical * self.block_size
            if need <= 0:
                break
            data = self.read_block(physical)
            out += data[: min(need, self.block_size)]
        return bytes(out[:size])

    def dir_entries(self, raw):
        """Yield (name, inode) pairs; handles plain and single-level htree dirs."""
        size = self.inode_size_of(raw)
        flags = struct.unpack_from("<I", raw, 0x20)[0]
        blocks = self.extent_blocks(raw)
        total = (size + self.block_size - 1) // self.block_size
        data = b"".join(self.read_block(b) for b in blocks[:total])

        def scan(chunk):
            pos = 0
            while pos + 8 <= len(chunk):
                inode, rec_len, name_len = struct.unpack_from("<IHB", chunk, pos)
                if rec_len < 8 or pos + rec_len > len(chunk) + 4:
                    break
                if inode and name_len:
                    name = chunk[pos + 8: pos + 8 + name_len]
                    yield name, inode
                if rec_len == 0:
                    break
                pos += rec_len

        if flags & EXT4_INDEX_FL and size > self.block_size:
            # htree root: after '.' and '..' come dx_root_info + dx_entries.
            pos = 0
            for _ in range(2):
                _ino, rec_len, _nl = struct.unpack_from("<IHB", data, pos)
                pos += rec_len
            dx = data[pos:]
            if len(dx) < 8:
                raise Ext4Error("truncated dx root")
            info_len = dx[1]
            entries_area = dx[info_len:]
            leaf_blocks = []
            ep = 0
            while ep + 8 <= len(entries_area):
                _hash, block = struct.unpack_from("<II", entries_area, ep)
                if block == 0 or block >= len(blocks):
                    break
                leaf_blocks.append(block)
                ep += 8
            leaf_blocks = sorted(set(leaf_blocks), key=blocks.index)
            for block in leaf_blocks:
                yield from scan(self.read_block(blocks[block]))
        else:
            yield from scan(data)

    def lookup(self, path):
        number = 2
        for part in [p for p in path.split("/") if p]:
            raw = self.inode(number)
            mode = self.inode_mode(raw)
            if mode & 0xF000 != 0x4000:
                raise Ext4Error(f"not a directory along path: {part}")
            match = None
            for name, inode in self.dir_entries(raw):
                if name.decode("utf8", "replace") == part:
                    match = inode
                    break
            if match is None:
                raise Ext4Error(f"not found: {path} (missing {part})")
            number = match
        return number

    def pull(self, fs_path):
        raw = self.inode(self.lookup(fs_path))
        mode = self.inode_mode(raw)
        if mode & 0xF000 == 0xA000:
            raise Ext4Error(f"symlink extraction not supported here: {fs_path}")
        if mode & 0xF000 != 0x8000:
            raise Ext4Error(f"not a regular file: {fs_path}")
        size = self.inode_size_of(raw)
        return self.read_file(raw, size), size


def command_decrypt(args):
    plain = open_decrypted_fdat(args.bodydata)
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(plain, out)
    shutil.rmtree(plain.parent, ignore_errors=True)
    ok(f"wrote {out} ({out.stat().st_size} bytes)")
    return 0


def command_untar(args):
    members = [PART_DIR + name for name in ANALYSIS_PARTS] if not args.members else args.members
    return extract_members(args.fdat, members, args.output)


def command_pull(args):
    image = Ext4(args.image)
    outdir = Path(args.output)
    rc = 0
    for name in args.files:
        try:
            data, size = image.pull(name)
        except Ext4Error as exc:
            fail(str(exc))
            rc = 1
            continue
        target = outdir / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        ok(f"{name}: {len(data)} bytes sha256={hashlib.sha256(data).hexdigest()}")
    return rc


def command_ls(args):
    image = Ext4(args.image)
    raw = image.inode(image.lookup(args.path))
    if image.inode_mode(raw) & 0xF000 != 0x4000:
        fail(f"not a directory: {args.path}")
        return 1
    for name, inode in image.dir_entries(raw):
        print(f"{inode:>8}  {name.decode('utf8', 'replace')}")
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("decrypt", help="decrypt BODYDATA.DAT into a plain FDAT file")
    p.add_argument("bodydata")
    p.add_argument("output")
    p.set_defaults(func=command_decrypt)

    p = sub.add_parser("untar", help="extract needed tar members from a decrypted FDAT")
    p.add_argument("fdat")
    p.add_argument("output")
    p.add_argument("--members", nargs="*", default=None,
                   help="explicit tar member list (default: analysis partition set)")
    p.set_defaults(func=command_untar)

    p = sub.add_parser("pull", help="extract files from an ext partition image")
    p.add_argument("image")
    p.add_argument("output")
    p.add_argument("files", nargs="+")
    p.set_defaults(func=command_pull)

    p = sub.add_parser("ls", help="list a directory inside an ext partition image")
    p.add_argument("image")
    p.add_argument("path")
    p.set_defaults(func=command_ls)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        return 130
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        fail(str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())

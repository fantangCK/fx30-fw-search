#!/usr/bin/env python3
"""Measure Sony ARW color depth from decoded pixel data.

By default, verify the entire RAW payload with the encoding-specific decoder.
Use --quick for a Python-only sample check. TIFF/EXIF bit-depth tags are
treated as hints only.

Usage:
    python tools/arw_check.py image.ARW [more.ARW ...]
    python tools/arw_check.py dumps/arw --json
"""

import argparse
import json
import math
import struct
import sys
import unicodedata
from array import array
from dataclasses import dataclass
from pathlib import Path

TYPE_SIZES = {
    1: 1,   # BYTE
    2: 1,   # ASCII
    3: 2,   # SHORT
    4: 4,   # LONG
    5: 8,   # RATIONAL
    6: 1,   # SBYTE
    7: 1,   # UNDEFINED
    8: 2,   # SSHORT
    9: 4,   # SLONG
    10: 8,  # SRATIONAL
    11: 4,  # FLOAT
    12: 8,  # DOUBLE
    13: 4,  # IFD
}

COMPRESSION_NAMES = {
    1: "Uncompressed",
    6: "JPEG (old-style preview)",
    7: "Lossless JPEG",
    32766: "Sony Compressed RAW 2",
    32767: "Sony ARW compressed/packed",
    34892: "DNG lossy JPEG",
}

SONY_RAW_FILE_TYPES = {
    0: "Sony Uncompressed 14-bit RAW",
    1: "Sony Uncompressed 12-bit RAW",
    2: "Sony Compressed RAW",
    3: "Sony Lossless Compressed RAW",
    4: "Sony Lossless Compressed RAW 2",
    6: "Sony Compressed RAW 2",
}

TAG_NAMES = {
    256: "ImageWidth",
    257: "ImageLength",
    258: "BitsPerSample",
    259: "Compression",
    262: "PhotometricInterpretation",
    273: "StripOffsets",
    277: "SamplesPerPixel",
    278: "RowsPerStrip",
    279: "StripByteCounts",
    322: "TileWidth",
    323: "TileLength",
    324: "TileOffsets",
    325: "TileByteCounts",
    33421: "CFARepeatPatternDim",
    33422: "CFAPattern",
    28672: "SonyRawFileType",
    28688: "SonyToneCurve",
    28728: "SonyCropSize",
    29456: "SonyBlackLevel",
    50717: "WhiteLevel",
}


class ArwError(Exception):
    pass


@dataclass
class TiffEntry:
    tag: int
    typ: int
    count: int
    value_offset: int
    value: object
    raw: bytes


@dataclass
class Ifd:
    offset: int
    entries: dict
    next_offset: int

    def get(self, tag, default=None):
        entry = self.entries.get(tag)
        return entry.value if entry is not None else default


class TiffParse:
    def __init__(self, data):
        self.data = data
        if len(data) < 8 or data[:2] not in (b"II", b"MM"):
            raise ArwError("not a TIFF/ARW file")
        self.endian = "<" if data[:2] == b"II" else ">"
        magic = self.u16(2)
        if magic != 42:
            raise ArwError(f"unsupported TIFF magic {magic}")
        self.first_ifd = self.u32(4)
        self.ifds = []
        self._walk(self.first_ifd, 0, set())

    def u16(self, offset):
        return struct.unpack_from(self.endian + "H", self.data, offset)[0]

    def u32(self, offset):
        return struct.unpack_from(self.endian + "I", self.data, offset)[0]

    def _decode_value(self, typ, count, raw):
        fmt_map = {1: "B", 3: "H", 4: "I", 6: "b", 8: "h", 9: "i", 13: "I"}
        fmt = fmt_map.get(typ)
        if fmt:
            need = TYPE_SIZES[typ] * count
            if len(raw) < need:
                raise ArwError("truncated TIFF value")
            vals = struct.unpack(self.endian + fmt * count, raw[:need])
            return vals[0] if count == 1 else vals
        if typ in (5, 10):
            need = 8 * count
            if len(raw) < need:
                raise ArwError("truncated TIFF rational value")
            fmt_char = "I" if typ == 5 else "i"
            nums = struct.unpack(self.endian + (fmt_char * 2) * count, raw[:need])
            pairs = tuple((nums[2 * i], nums[2 * i + 1]) for i in range(count))
            return pairs[0] if count == 1 else pairs
        if typ == 2:
            return raw.split(b"\0", 1)[0].decode("ascii", "replace")
        return raw

    def parse_ifd(self, offset):
        if offset <= 0 or offset + 2 > len(self.data):
            raise ArwError(f"bad IFD offset 0x{offset:x}")
        count = self.u16(offset)
        if count > 1024:
            raise ArwError(f"implausible IFD entry count {count}")
        entries = {}
        for index in range(count):
            entry_offset = offset + 2 + index * 12
            if entry_offset + 12 > len(self.data):
                raise ArwError("truncated IFD")
            tag, typ, num, value_offset = struct.unpack_from(
                self.endian + "HHII", self.data, entry_offset
            )
            type_size = TYPE_SIZES.get(typ)
            if type_size is None:
                raw = b""
                value = None
            else:
                size = type_size * num
                inline = self.data[entry_offset + 8:entry_offset + 12]
                if size <= 4:
                    raw = inline[:size]
                else:
                    if value_offset + size > len(self.data):
                        raise ArwError(f"tag {tag} points outside file")
                    raw = self.data[value_offset:value_offset + size]
                value = self._decode_value(typ, num, raw)
            entries[tag] = TiffEntry(tag, typ, num, value_offset, value, raw)
        next_pos = offset + 2 + count * 12
        next_offset = self.u32(next_pos) if next_pos + 4 <= len(self.data) else 0
        return Ifd(offset, entries, next_offset)

    def _walk(self, offset, depth, seen):
        if not offset or offset in seen or depth > 8:
            return
        seen.add(offset)
        ifd = self.parse_ifd(offset)
        self.ifds.append(ifd)
        for sub in as_list(ifd.get(330)):
            if isinstance(sub, int):
                self._walk(sub, depth + 1, seen)
        self._walk(ifd.next_offset, depth, seen)


def as_list(value):
    if value is None:
        return []
    if isinstance(value, (tuple, list)):
        return list(value)
    return [value]


def scalar(value, default=None):
    if isinstance(value, (tuple, list)):
        return value[0] if value else default
    return value if value is not None else default


def select_rows(height, count):
    count = max(1, min(count, height))
    if count == 1:
        return [height // 2]
    return sorted({
        min(height - 1, max(0, round((0.05 + 0.90 * i / (count - 1)) * height)))
        for i in range(count)
    })


def choose_raw_ifd(tiff):
    candidates = []
    for ifd in tiff.ifds:
        width = scalar(ifd.get(256), 0)
        height = scalar(ifd.get(257), 0)
        samples = scalar(ifd.get(277), 1)
        photometric = scalar(ifd.get(262), 0)
        compression = scalar(ifd.get(259), 0)
        if not width or not height:
            continue
        is_cfa = photometric == 32803 or 33422 in ifd.entries
        if samples == 1 and (is_cfa or compression in (1, 7, 32766, 32767)):
            score = width * height + (10**9 if is_cfa else 0)
            candidates.append((score, ifd))
    if not candidates:
        raise ArwError("no CFA/raw IFD found")
    return max(candidates, key=lambda item: item[0])[1]


def rational_float(value):
    if value is None or not isinstance(value, tuple) or len(value) != 2:
        return None
    num, den = value
    if not den:
        return None
    return num / den


def cfa_pattern_name(pattern):
    if not pattern:
        return None
    names = {0: "R", 1: "G", 2: "B", 3: "G2"}
    try:
        return "".join(names.get(int(p), f"?{p}") for p in as_list(pattern))
    except (TypeError, ValueError):
        return None


def metadata_summary(tiff, raw_ifd):
    root = tiff.ifds[0] if tiff.ifds else raw_ifd
    compression = scalar(raw_ifd.get(259), 0)
    raw_type = scalar(raw_ifd.get(28672), None)
    white = scalar(raw_ifd.get(50717), None)
    black = raw_ifd.get(29456)
    tone_curve = raw_ifd.get(28688)
    width = scalar(raw_ifd.get(256))
    height = scalar(raw_ifd.get(257))

    exif = None
    exif_offset = root.get(34665) if root is not raw_ifd else None
    if exif_offset:
        try:
            exif = tiff.parse_ifd(exif_offset)
        except ArwError:
            exif = None

    def exif_get(tag, default=None):
        return exif.get(tag, default) if exif is not None else default

    tiles = tile_chunks(raw_ifd)
    strips = strip_chunks(raw_ifd)
    chunks = tiles or strips
    payload_bytes = sum(count for _, count in chunks)
    samples_total = width * height if width and height else 0
    bits_per_pixel = (payload_bytes * 8 / samples_total) if samples_total else None

    return {
        "make": root.get(271),
        "model": root.get(272),
        "software": root.get(305),
        "datetime": root.get(306),
        "width": width,
        "height": height,
        "compression": compression,
        "compression_name": COMPRESSION_NAMES.get(compression, f"unknown ({compression})"),
        "bits_per_sample_tag": scalar(raw_ifd.get(258)),
        "sony_raw_file_type": raw_type,
        "sony_raw_file_type_name": SONY_RAW_FILE_TYPES.get(raw_type, "unknown" if raw_type is not None else None),
        "white_level": white,
        "black_level": black,
        "sony_tone_curve": tone_curve,
        "tile_width": scalar(raw_ifd.get(322)),
        "tile_height": scalar(raw_ifd.get(323)),
        "tile_count": len(as_list(raw_ifd.get(324))),
        "strip_count": len(as_list(raw_ifd.get(273))),
        "rows_per_strip": scalar(raw_ifd.get(278)),
        "cfa_repeat_dim": raw_ifd.get(33421),
        "cfa_pattern": raw_ifd.get(33422),
        "cfa_pattern_name": cfa_pattern_name(raw_ifd.get(33422)),
        "sony_crop_size": raw_ifd.get(28728),
        "default_crop_origin": raw_ifd.get(50719),
        "default_crop_size": raw_ifd.get(50720),
        "payload_bytes": payload_bytes or None,
        "bits_per_pixel": round(bits_per_pixel, 3) if bits_per_pixel else None,
        "samples_total": samples_total or None,
        "iso": scalar(exif_get(34855)),
        "exposure_time": exif_get(33434),
        "exposure_seconds": rational_float(exif_get(33434)),
        "f_number": exif_get(33437),
        "f_number_value": rational_float(exif_get(33437)),
        "focal_length": exif_get(37386),
        "focal_length_mm": rational_float(exif_get(37386)),
        "exposure_bias": rational_float(exif_get(37380)),
        "datetime_original": exif_get(36867),
        "lens_model": exif_get(42036),
        "body_serial_number": exif_get(42033),
    }


def strip_chunks(raw_ifd):
    offsets = as_list(raw_ifd.get(273))
    counts = as_list(raw_ifd.get(279))
    return [(int(o), int(c)) for o, c in zip(offsets, counts) if o and c]


def tile_chunks(raw_ifd):
    offsets = as_list(raw_ifd.get(324))
    counts = as_list(raw_ifd.get(325))
    return [(int(o), int(c)) for o, c in zip(offsets, counts) if o and c]


def read_strip_row(data, raw_ifd, row, bytes_per_row):
    height = scalar(raw_ifd.get(257))
    rows_per_strip = scalar(raw_ifd.get(278), height) or height
    chunks = strip_chunks(raw_ifd)
    if not chunks:
        raise ArwError("raw strips missing")
    strip_index = min(row // rows_per_strip, len(chunks) - 1)
    row_in_strip = row - strip_index * rows_per_strip
    offset, byte_count = chunks[strip_index]
    start = offset + row_in_strip * bytes_per_row
    if start + bytes_per_row > offset + byte_count or start + bytes_per_row > len(data):
        raise ArwError("strip row outside file")
    return data[start:start + bytes_per_row]


def unpack12_lsb_rows(row_bytes, width):
    if array("H").itemsize != 2:
        raise ArwError("unsigned short is not 16-bit on this platform")
    out = array("H")
    pairs = width // 2
    whole = pairs * 3
    for pos in range(0, whole, 3):
        b0, b1, b2 = row_bytes[pos:pos + 3]
        out.append(b0 | ((b1 & 0x0F) << 8))
        out.append((b1 >> 4) | (b2 << 4))
    if width % 2 and len(row_bytes) >= whole + 2:
        out.append(row_bytes[whole] | ((row_bytes[whole + 1] & 0x0F) << 8))
    return out


def scan_uncompressed16_population(data, tiff, raw_ifd):
    chunks = strip_chunks(raw_ifd)
    minv = 0xFFFF
    maxv = 0
    for offset, byte_count in chunks:
        usable = byte_count - (byte_count % 2)
        if usable <= 0:
            continue
        arr = array("H")
        arr.frombytes(data[offset:offset + usable])
        if (tiff.endian == ">" and sys.byteorder == "little") or (tiff.endian == "<" and sys.byteorder == "big"):
            arr.byteswap()
        minv = min(minv, min(arr))
        maxv = max(maxv, max(arr))
    return {"population_min": minv, "population_max": maxv}


def sample_uncompressed(data, tiff, raw_ifd, sample_rows):
    width = scalar(raw_ifd.get(256))
    height = scalar(raw_ifd.get(257))
    chunks = strip_chunks(raw_ifd)
    total_bytes = sum(c for _, c in chunks)
    total_samples = width * height
    values = array("H")
    encoding = {}

    if total_bytes == total_samples * 2:
        if array("H").itemsize != 2:
            raise ArwError("unsigned short is not 16-bit on this platform")
        bytes_per_row = width * 2
        trim = min(width // 50, max(0, (width - 2) // 2))
        for row in select_rows(height, sample_rows):
            row_bytes = read_strip_row(data, raw_ifd, row, bytes_per_row)
            arr = array("H")
            arr.frombytes(row_bytes[:width * 2])
            if (tiff.endian == ">" and sys.byteorder == "little") or (tiff.endian == "<" and sys.byteorder == "big"):
                arr.byteswap()
            values.extend(arr[trim:width - trim if trim else width])
        encoding.update(
            kind="uncompressed-16bit-aligned",
            storage_bits=16,
            payload_bytes_per_sample=2.0,
            **scan_uncompressed16_population(data, tiff, raw_ifd),
        )
    elif total_bytes * 2 == total_samples * 3:
        bytes_per_row = (width * 3 + 1) // 2
        trim = min(width // 50, max(0, (width - 2) // 2))
        for row in select_rows(height, sample_rows):
            row_bytes = read_strip_row(data, raw_ifd, row, bytes_per_row)
            arr = unpack12_lsb_rows(row_bytes, width)
            values.extend(arr[trim:width - trim if trim else width])
        encoding.update(kind="uncompressed-12bit-packed", storage_bits=12, payload_bytes_per_sample=1.5)
    else:
        raise ArwError(
            "unsupported uncompressed packing: "
            f"{total_bytes} bytes for {total_samples} samples"
        )
    return list(values), encoding


def sony_curve(curve_tag, white_level):
    defaults = (8000, 10400, 12900, 14100)
    points_in = tuple(curve_tag) if isinstance(curve_tag, (tuple, list)) else ()
    if len(points_in) != 4 or not any(points_in):
        points_in = defaults
    points = [0] + [max(0, min(4095, int(x) >> 2)) for x in points_in] + [4095]
    curve = [0] * 4096
    for i in range(5):
        points[i + 1] = max(points[i + 1], points[i])
        for j in range(points[i] + 1, points[i + 1] + 1):
            curve[j] = curve[j - 1] + (1 << i)
    shift = 2 if white_level and white_level <= 4095 else 0
    return curve, shift


def decode_craw_block(block):
    val = int.from_bytes(block[:4], "little")
    maxv = val & 0x7FF
    minv = (val >> 11) & 0x7FF
    imax = (val >> 22) & 0x0F
    imin = (val >> 26) & 0x0F
    sh = 0
    while sh < 4 and (0x80 << sh) <= maxv - minv:
        sh += 1
    pix = []
    bit = 30
    for index in range(16):
        if index == imax:
            pix.append(maxv)
        elif index == imin:
            pix.append(minv)
        else:
            pos = bit >> 3
            raw = int.from_bytes(block[pos:pos + 2].ljust(2, b"\0"), "little")
            v = (((raw >> (bit & 7)) & 0x7F) << sh) + minv
            pix.append(min(v, 0x7FF))
            bit += 7
    return pix


def sample_sony_craw(data, raw_ifd, sample_rows):
    width = scalar(raw_ifd.get(256))
    height = scalar(raw_ifd.get(257))
    white = scalar(raw_ifd.get(50717))
    curve, shift = sony_curve(raw_ifd.get(28688), white)
    bytes_per_row = width
    values = []
    blocks = width // 16
    if blocks <= 0:
        raise ArwError("width too small for ARW2 blocks")
    for row in select_rows(height, sample_rows):
        row_bytes = read_strip_row(data, raw_ifd, row, bytes_per_row)
        for pos in range(0, blocks * 16, 16):
            for pix in decode_craw_block(row_bytes[pos:pos + 16]):
                values.append(curve[min(4095, pix * 2)] >> shift)
    encoding = {
        "kind": "sony-craw-lossy-companded",
        "storage_bits": None,
        "payload_bytes_per_sample": 1.0,
        "encoding_precision": "11-bit min/max + 7-bit deltas + nonlinear tone curve",
        "tone_curve_output_max": max(curve) >> shift,
        "tone_curve_output_shift": shift,
    }
    return values, encoding


def sample_packed12_as_craw_tag(data, raw_ifd, sample_rows):
    width = scalar(raw_ifd.get(256))
    height = scalar(raw_ifd.get(257))
    bytes_per_row = (width * 3 + 1) // 2
    trim = min(width // 50, max(0, (width - 2) // 2))
    values = array("H")
    for row in select_rows(height, sample_rows):
        row_bytes = read_strip_row(data, raw_ifd, row, bytes_per_row)
        arr = unpack12_lsb_rows(row_bytes, width)
        values.extend(arr[trim:width - trim if trim else width])
    return list(values), {
        "kind": "uncompressed-12bit-packed-in-compression32767",
        "storage_bits": 12,
        "payload_bytes_per_sample": 1.5,
    }


class BitReader:
    __slots__ = ("bitbuf", "bitcount", "data", "pos")

    def __init__(self, data):
        self.data = data
        self.pos = 0
        self.bitbuf = 0
        self.bitcount = 0

    def peek(self, count):
        while self.bitcount < count:
            if self.pos < len(self.data):
                self.bitbuf = (self.bitbuf << 8) | self.data[self.pos]
                self.pos += 1
            else:
                self.bitbuf <<= 8
            self.bitcount += 8
        return (self.bitbuf >> (self.bitcount - count)) & ((1 << count) - 1)

    def skip(self, count):
        self.bitcount -= count
        self.bitbuf &= (1 << self.bitcount) - 1 if self.bitcount else 0

    def bits(self, count):
        if count == 0:
            return 0
        value = self.peek(count)
        self.skip(count)
        return value


class HuffmanDecoder:
    def __init__(self, counts, symbols):
        self.max_len = max((i for i, count in enumerate(counts, 1) if count), default=0)
        if not self.max_len or self.max_len > 16:
            raise ArwError("bad JPEG Huffman table")
        self.table = [None] * (1 << self.max_len)
        code = 0
        symbol_index = 0
        for length, count in enumerate(counts, 1):
            for _ in range(count):
                symbol = symbols[symbol_index]
                symbol_index += 1
                base = code << (self.max_len - length)
                span = 1 << (self.max_len - length)
                for index in range(base, base + span):
                    self.table[index] = (symbol, length)
                code += 1
            code <<= 1

    def decode_symbol(self, reader):
        entry = self.table[reader.peek(self.max_len)]
        if entry is None:
            raise ArwError("invalid JPEG Huffman code")
        symbol, length = entry
        reader.skip(length)
        return symbol


def parse_dht(payload, tables):
    pos = 0
    while pos + 17 <= len(payload):
        table_info = payload[pos]
        pos += 1
        counts = list(payload[pos:pos + 16])
        pos += 16
        total = sum(counts)
        if pos + total > len(payload):
            raise ArwError("truncated JPEG Huffman table")
        symbols = list(payload[pos:pos + total])
        pos += total
        tables[table_info & 0x0F] = HuffmanDecoder(counts, symbols)


def entropy_segments(buf, start):
    segments = []
    current = bytearray()
    pos = start
    end = len(buf)
    while pos + 1 < end:
        byte = buf[pos]
        if byte == 0xFF:
            following = buf[pos + 1]
            if following == 0x00:
                current.append(0xFF)
                pos += 2
                continue
            if 0xD0 <= following <= 0xD7:
                segments.append(bytes(current))
                current = bytearray()
                pos += 2
                continue
            if following == 0xD9:
                break
        current.append(byte)
        pos += 1
    if current:
        segments.append(bytes(current))
    if not segments:
        raise ArwError("empty JPEG entropy stream")
    return segments


def parse_lossless_jpeg(buf):
    if len(buf) < 4 or buf[:2] != b"\xff\xd8":
        raise ArwError("lossless JPEG tile missing SOI")
    pos = 2
    tables = {}
    sof = None
    restart_interval = 0
    while pos + 4 <= len(buf):
        if buf[pos] != 0xFF:
            raise ArwError(f"JPEG marker expected at tile offset {pos}")
        while pos < len(buf) and buf[pos] == 0xFF:
            pos += 1
        if pos >= len(buf):
            break
        marker = buf[pos]
        pos += 1
        if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7 or marker == 0x01:
            continue
        length = int.from_bytes(buf[pos:pos + 2], "big")
        if length < 2 or pos + length > len(buf):
            raise ArwError("truncated JPEG segment")
        payload = buf[pos + 2:pos + length]
        pos += length
        if marker in (0xC0, 0xC1, 0xC3):
            if len(payload) < 6:
                raise ArwError("bad JPEG SOF")
            precision = payload[0]
            height = int.from_bytes(payload[1:3], "big")
            width = int.from_bytes(payload[3:5], "big")
            components = payload[5]
            sampling = []
            for comp in range(components):
                base = 6 + comp * 3
                sampling.append(payload[base + 1] if base + 2 < len(payload) else 0)
            sof = {
                "lossless": marker == 0xC3,
                "precision": precision,
                "height": height,
                "width": width,
                "components": components,
                "sampling": sampling,
            }
        elif marker == 0xC4:
            parse_dht(payload, tables)
        elif marker == 0xDD and len(payload) >= 2:
            restart_interval = int.from_bytes(payload[:2], "big")
        elif marker == 0xDA:
            ns = payload[0]
            if len(payload) < 1 + ns * 2 + 3:
                raise ArwError("bad JPEG SOS")
            table_ids = []
            for comp in range(ns):
                selector = payload[1 + comp * 2]
                table_ids.append((selector >> 4) & 0x0F)
            scan = {
                "components": ns,
                "table_ids": table_ids,
                "predictor": payload[1 + ns * 2],
                "point_transform": payload[3 + ns * 2] & 0x0F,
                "entropy_start": pos,
                "restart_interval": restart_interval,
            }
            if sof is None:
                raise ArwError("JPEG SOS before SOF")
            return sof, tables, scan
    raise ArwError("JPEG SOS not found")


def decode_jpeg_diff(reader, decoder):
    length = decoder.decode_symbol(reader)
    if length == 16:
        return -32768
    if length == 0:
        return 0
    diff = reader.bits(length)
    if (diff & (1 << (length - 1))) == 0:
        diff -= (1 << length) - 1
    return diff


def decode_lossless_jpeg_samples(buf, max_rows):
    sof, tables, scan = parse_lossless_jpeg(buf)
    if not sof["lossless"]:
        raise ArwError("JPEG is not lossless SOF3")
    if any(item != 0x11 for item in sof["sampling"]):
        raise ArwError("unsupported lossless JPEG sampling factors")
    width = sof["width"]
    height = sof["height"]
    components = scan["components"]
    if components != sof["components"] or components <= 0:
        raise ArwError("unsupported lossless JPEG component layout")
    decoders = []
    for table_id in scan["table_ids"]:
        decoder = tables.get(table_id)
        if decoder is None:
            raise ArwError(f"missing JPEG Huffman table {table_id}")
        decoders.append(decoder)
    precision = sof["precision"] - scan["point_transform"]
    if precision <= 0 or precision > 16:
        raise ArwError(f"unsupported lossless JPEG precision {precision}")
    rows_to_decode = min(height, max_rows)
    segments = entropy_segments(buf, scan["entropy_start"])
    segment_index = 0
    reader = BitReader(segments[0])
    restart_interval = scan["restart_interval"] or 0
    initial_pred = 1 << (precision - 1)
    vpred = [initial_pred] * components
    prev_row = [0] * (width * components)
    values = []
    psv = scan["predictor"]
    limit = 1 << precision

    for row_index in range(rows_to_decode):
        row = [0] * (width * components)
        for x in range(width):
            position = row_index * width + x
            restart_boundary = False
            if restart_interval and position and position % restart_interval == 0:
                segment_index = min(segment_index + 1, len(segments) - 1)
                reader = BitReader(segments[segment_index])
                vpred = [initial_pred] * components
                restart_boundary = True
            for comp in range(components):
                diff = decode_jpeg_diff(reader, decoders[comp])
                if x == 0 or restart_boundary:
                    pred = vpred[comp]
                else:
                    pred = row[(x - 1) * components + comp]
                if row_index and x and not restart_boundary:
                    left = row[(x - 1) * components + comp]
                    above = prev_row[x * components + comp]
                    above_left = prev_row[(x - 1) * components + comp]
                    if psv == 2:
                        pred = above
                    elif psv == 3:
                        pred = above_left
                    elif psv == 4:
                        pred = left + above - above_left
                    elif psv == 5:
                        pred = left + ((above - above_left) >> 1)
                    elif psv == 6:
                        pred = above + ((left - above_left) >> 1)
                    elif psv == 7:
                        pred = (left + above) >> 1
                    elif psv != 1:
                        pred = 0
                value = pred + diff
                if value < 0 or value >= limit:
                    raise ArwError(
                        f"lossless JPEG value out of range at row {row_index}, x {x}, comp {comp}: {value}"
                    )
                row[x * components + comp] = value
                values.append(value)
                if x == 0 or restart_boundary:
                    vpred[comp] = value
        prev_row = row

    info = {
        "jpeg_precision": sof["precision"],
        "jpeg_valid_bits": precision,
        "jpeg_width": width,
        "jpeg_height": height,
        "jpeg_components": components,
        "jpeg_predictor": scan["predictor"],
        "jpeg_restart_interval": restart_interval,
        "rows_decoded_per_tile": rows_to_decode,
    }
    return values, info


def select_tiles(raw_ifd, count, max_tiles):
    tile_width = scalar(raw_ifd.get(322))
    tile_height = scalar(raw_ifd.get(323))
    width = scalar(raw_ifd.get(256))
    height = scalar(raw_ifd.get(257))
    if not tile_width or not tile_height:
        indexes = [0, count // 2, count - 1]
        return sorted({i for i in indexes if 0 <= i < count})[:max_tiles]
    nx = math.ceil(width / tile_width)
    ny = math.ceil(height / tile_height)
    pairs = (
        (0.5, 0.5), (1 / 3, 1 / 3), (2 / 3, 2 / 3),
        (1 / 3, 2 / 3), (2 / 3, 1 / 3), (0.25, 0.5),
        (0.75, 0.5), (0.5, 0.25), (0.5, 0.75),
        (0.1, 0.5), (0.9, 0.5), (0.5, 0.1), (0.5, 0.9),
    )
    selected = []
    seen = set()
    for fx, fy in pairs:
        x = min(nx - 1, max(0, round(fx * (nx - 1))))
        y = min(ny - 1, max(0, round(fy * (ny - 1))))
        idx = y * nx + x
        if idx not in seen and idx < count:
            seen.add(idx)
            selected.append(idx)
        if len(selected) >= max_tiles:
            break
    return selected


def sample_lossless_jpeg(data, raw_ifd, max_tiles, rows_per_tile):
    chunks = tile_chunks(raw_ifd) or strip_chunks(raw_ifd)
    if not chunks:
        raise ArwError("lossless JPEG raw data chunks missing")
    selected = select_tiles(raw_ifd, len(chunks), max_tiles)
    values = []
    jpeg_info = None
    tile_errors = []
    for index in selected:
        offset, byte_count = chunks[index]
        if offset + byte_count > len(data):
            tile_errors.append(f"tile {index} outside file")
            continue
        try:
            tile_values, jpeg_info = decode_lossless_jpeg_samples(
                data[offset:offset + byte_count], rows_per_tile
            )
            values.extend(tile_values)
        except ArwError as exc:
            tile_errors.append(f"tile {index}: {exc}")
    if not values:
        raise ArwError("no lossless JPEG tiles decoded" + (": " + "; ".join(tile_errors) if tile_errors else ""))
    encoding = {
        "kind": "sony-lossless-jpeg",
        "storage_bits": jpeg_info["jpeg_valid_bits"] if jpeg_info else None,
        "payload_bytes_per_sample": sum(c for _, c in chunks) / (scalar(raw_ifd.get(256)) * scalar(raw_ifd.get(257))),
        "tiles_decoded": len(selected),
        "tile_errors": tile_errors,
    }
    if jpeg_info:
        encoding.update(jpeg_info)
    return values, encoding


def analyze_values(values):
    count = len(values)
    if not count:
        raise ArwError("no samples decoded")
    bit_ones = [0] * 16
    mod16 = [0] * 16
    or_values = 0
    minv = min(values)
    maxv = max(values)
    total = 0
    gcd_value = 0
    unique = set()
    unique_capped = False
    for value in values:
        total += value
        or_values |= value
        gcd_value = math.gcd(gcd_value, value)
        mod16[value & 15] += 1
        for bit in range(16):
            bit_ones[bit] += (value >> bit) & 1
        if len(unique) < 200000:
            unique.add(value)
        else:
            unique_capped = True
    low_zero_bits = 0
    for bit in range(16):
        if (or_values >> bit) & 1:
            break
        low_zero_bits += 1
    ordered = sorted(values)
    gcd_diff = 0
    previous = ordered[0]
    for value in ordered[1:]:
        diff = value - previous
        if diff:
            gcd_diff = math.gcd(gcd_diff, diff)
        previous = value
    def pct(q):
        if count == 1:
            return ordered[0]
        pos = (count - 1) * q / 100.0
        lo = math.floor(pos)
        hi = math.ceil(pos)
        if lo == hi:
            return ordered[lo]
        frac = pos - lo
        return ordered[lo] * (1 - frac) + ordered[hi] * frac
    return {
        "count": count,
        "min": minv,
        "max": maxv,
        "mean": total / count,
        "p01": pct(1),
        "p50": pct(50),
        "p99": pct(99),
        "highest_nonzero_bit": maxv.bit_length(),
        "low_zero_bits": low_zero_bits,
        "bit_one_rates": {str(bit): bit_ones[bit] / count for bit in range(16)},
        "mod16_covered_bins": sum(1 for item in mod16 if item),
        "mod16_min_frequency": min(item / count for item in mod16),
        "mod16_max_frequency": max(item / count for item in mod16),
        "gcd_step": gcd_value,
        "gcd_diff_step": gcd_diff,
        "unique_count": len(unique),
        "unique_capped": unique_capped,
    }


def range_bits_from_metadata(white_level, metadata_bits, max_value):
    if white_level:
        return int(white_level).bit_length()
    if metadata_bits:
        return int(metadata_bits)
    return max(1, int(max_value).bit_length())


def infer_verdict(kind, stats, meta, encoding):
    white = meta.get("white_level")
    metadata_bits = meta.get("bits_per_sample_tag")
    warnings = []
    observed_max = int(stats.get("population_max", stats["max"]))
    range_bits = range_bits_from_metadata(white, metadata_bits, observed_max)
    if kind != "sony-craw-lossy-companded":
        range_bits = max(range_bits, max(1, observed_max.bit_length()))
    valid_bits = encoding.get("jpeg_valid_bits") or range_bits
    valid_bits = min(16, valid_bits)
    exposure_note = observed_max < (1 << (valid_bits - 1)) if valid_bits > 1 else False
    if exposure_note:
        warnings.append(
            f"样片最高值 {observed_max} 未达到 {valid_bits}-bit 中点；上位深判断主要依赖低位量化而非触顶值"
        )

    base = {
        "white_level_bits": range_bits,
        "metadata_bits": metadata_bits,
        "storage_bits": encoding.get("storage_bits"),
        "warnings": warnings,
    }

    if kind == "sony-craw-lossy-companded":
        return {
            **base,
            "status": "verified-encoding",
            "bit_depth_class": "lossy-companded",
            "effective_bits": None,
            "output_scale_bits": range_bits,
            "confidence": "high",
            "summary": (
                "有损 cRAW 没有单一固定色彩深度：结构为 11-bit min/max + "
                "7-bit delta + 非线性 tone curve，重建到约 "
                f"{range_bits}-bit 标尺；不能等同于无损 {range_bits}-bit。"
            ),
        }

    if kind.startswith("uncompressed") or kind == "sony-lossless-jpeg":
        low_zero = min(stats["low_zero_bits"], max(0, valid_bits - 1))
        effective = max(1, valid_bits - low_zero)
        coverage = stats["mod16_covered_bins"]
        bit0_rate = stats["bit_one_rates"]["0"]
        bit1_rate = stats["bit_one_rates"]["1"]
        dense_low_bits = coverage >= 12 and bit0_rate > 0.005 and bit1_rate > 0.005
        consistent_shift = low_zero > 0 and stats.get("gcd_diff_step", 1) >= (1 << low_zero)
        highest_bit_seen = max(1, observed_max.bit_length()) >= valid_bits
        if stats["count"] >= 100000 and (dense_low_bits or consistent_shift):
            confidence = "high" if highest_bit_seen or consistent_shift else "medium"
        elif stats["count"] >= 20000 and (coverage >= 8 or low_zero > 0):
            confidence = "medium"
        else:
            confidence = "low"
        mismatch = metadata_bits is not None and int(metadata_bits) != effective
        if low_zero == 0:
            evidence = "实测最低位非恒零，mod16 余数覆盖 " + f"{coverage}/16"
        else:
            evidence = f"实测低 {low_zero} 位恒为 0"
        return {
            **base,
            "status": "verified-pixels",
            "bit_depth_class": "fixed",
            "effective_bits": effective,
            "confidence": confidence,
            "metadata_mismatch": mismatch,
            "summary": (
                f"{effective}-bit（{confidence} 置信度）— {evidence}；"
                f"存储/压缩流位宽 {encoding.get('storage_bits') or valid_bits}，"
                f"WhiteLevel≈{white}。"
            ),
        }

    return {
        **base,
        "status": "unsupported",
        "bit_depth_class": "unknown",
        "effective_bits": None,
        "confidence": "none",
        "summary": "该编码暂不支持像素级验证，元数据只能作为参考。",
    }


def analyze_arw(path, options):
    data = Path(path).read_bytes()
    tiff = TiffParse(data)
    raw_ifd = choose_raw_ifd(tiff)
    meta = metadata_summary(tiff, raw_ifd)
    compression = meta["compression"]
    width = meta["width"]
    height = meta["height"]
    chunks = strip_chunks(raw_ifd)
    total_bytes = sum(c for _, c in chunks)
    total_samples = width * height if width and height else 0

    values = None
    encoding = {"kind": "unknown"}
    error = None
    try:
        if compression == 1:
            values, encoding = sample_uncompressed(data, tiff, raw_ifd, options.sample_rows)
        elif compression == 7:
            values, encoding = sample_lossless_jpeg(data, raw_ifd, options.max_tiles, options.rows_per_tile)
        elif compression == 32767:
            if total_bytes == total_samples:
                values, encoding = sample_sony_craw(data, raw_ifd, options.sample_rows)
            elif total_bytes * 2 == total_samples * 3:
                values, encoding = sample_packed12_as_craw_tag(data, raw_ifd, options.sample_rows)
            else:
                raise ArwError(
                    "unknown compression=32767 payload geometry: "
                    f"{total_bytes} bytes / {total_samples} samples"
                )
        else:
            raise ArwError(f"unsupported raw compression {compression}")
    except ArwError as exc:
        error = str(exc)

    result = {
        "file": str(path),
        "size_bytes": len(data),
        "metadata": meta,
        "encoding": encoding,
    }
    if values is not None:
        stats = analyze_values(values)
        for key in ("population_min", "population_max"):
            if key in encoding:
                stats[key] = encoding[key]
        verdict = infer_verdict(encoding["kind"], stats, meta, encoding)
        result["analysis"] = stats
        result["verdict"] = verdict
    else:
        result["analysis"] = None
        result["verdict"] = {
            "status": "unsupported" if error and error.startswith("unsupported") else "error",
            "effective_bits": None,
            "confidence": "none",
            "summary": error or "unable to decode raw pixels",
            "metadata_bits": meta.get("bits_per_sample_tag"),
            "warnings": ["未做像素级验证；以下元数据仅供参考"],
        }
        result["error"] = error
    return result


def format_int_or_dash(value):
    return str(value) if value is not None else "-"


def format_exposure_time(value):
    if not value or not isinstance(value, tuple):
        return None
    num, den = value
    if not den or not num:
        return None
    if num == 1:
        return f"1/{den}s"
    if den % num == 0 and den // num > 1:
        return f"1/{den // num}s"
    seconds = num / den
    return f"{seconds:.1f}s" if seconds >= 0.5 else f"1/{round(den / num)}s"


def format_datetime(value):
    if not value or not isinstance(value, str):
        return None
    value = value.strip()
    if len(value) >= 10 and value[4] == ":" and value[7] == ":":
        return value[:4] + "-" + value[5:7] + "-" + value[8:]
    return value or None


def format_mib(size_bytes):
    if size_bytes is None:
        return None
    return f"{size_bytes / (1024 * 1024):.1f} MiB"


def disp_width(text):
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def pad_label(text, width):
    return text + " " * max(1, width - disp_width(text))


LABEL_WIDTH = 18


def print_human(result):
    meta = result["metadata"]
    verdict = result["verdict"]

    def kv(label, value):
        if value is None or value == "":
            return
        print(f"  {pad_label(label, LABEL_WIDTH)}: {value}")

    print()
    print(f"=== {result['file']} ===")

    effective = verdict.get("effective_bits")
    if effective is not None:
        top = f"{effective}-bit 有效色彩深度（{verdict.get('confidence')} 置信度）"
    elif verdict.get("bit_depth_class") == "lossy-companded":
        top = f"无单一固定色彩深度（有损 companded，重建于约 {verdict.get('output_scale_bits')}-bit 标尺）"
    else:
        top = "无法实测判定（" + (verdict.get("summary") or "unsupported") + "）"
    print(f"  {pad_label('★ 最终判定', LABEL_WIDTH)}: {top}")
    print(f"  {pad_label('判定摘要', LABEL_WIDTH)}: {verdict.get('summary')}")
    print()

    print("[文件信息]")
    size_bytes = result.get("size_bytes")
    if size_bytes:
        kv("文件大小", f"{size_bytes:,} bytes ({format_mib(size_bytes)})")
    kv("相机品牌", meta.get("make"))
    kv("相机型号", meta.get("model"))
    kv("固件版本", meta.get("software"))
    kv("机身序列号", meta.get("body_serial_number"))
    kv("镜头型号", meta.get("lens_model"))
    if meta.get("focal_length_mm"):
        kv("焦距", f"{meta['focal_length_mm']:g} mm")
    kv("ISO", meta.get("iso"))
    kv("快门速度", format_exposure_time(meta.get("exposure_time")))
    if meta.get("f_number_value"):
        kv("光圈", f"f/{meta['f_number_value']:.1f}")
    kv("拍摄时间", format_datetime(meta.get("datetime_original") or meta.get("datetime")))
    print()

    print("[元数据参考]（仅佐证，不作判定依据）")
    kv("RAW 尺寸", f"{meta['width']} x {meta['height']}")
    cfa = meta.get("cfa_pattern_name")
    cfa_dim = meta.get("cfa_repeat_dim")
    if cfa:
        kv("CFA 排列", cfa + (f" ({cfa_dim[0]}x{cfa_dim[1]})" if cfa_dim else ""))
    crop = meta.get("default_crop_size") or meta.get("sony_crop_size")
    crop_origin = meta.get("default_crop_origin")
    if crop:
        txt = f"{crop[0]} x {crop[1]}"
        if crop_origin:
            txt += f" @ ({crop_origin[0]}, {crop_origin[1]})"
        kv("有效成像区域", txt)
    kv("Compression", f"{meta['compression']} ({meta['compression_name']})")
    kv("BitsPerSample", f"{format_int_or_dash(meta.get('bits_per_sample_tag'))} (tag 值，索尼此标签不可靠)")
    if meta.get("sony_raw_file_type") is not None:
        kv("SonyRawFileType", f"{meta['sony_raw_file_type']} ({meta.get('sony_raw_file_type_name') or '-'})")
    kv("黑电平(极小基准)", str(meta.get("black_level")))
    white = meta.get("white_level")
    if white:
        kv("白电平(极大饱和)", f"{white} (≈{int(white).bit_length()}-bit 满量程)")
    payload = meta.get("payload_bytes")
    if payload:
        kv("RAW 负载", f"{payload:,} bytes")
        kv("负载位率", f"{meta.get('bits_per_pixel'):.2f} bits/pixel")
        if meta.get("samples_total"):
            kv("等效压缩比", f"{meta['samples_total'] * 2 / payload:.2f}x (相对 16-bit 未压缩)")
        if meta.get("tile_width") and meta.get("tile_height"):
            kv("存储布局", f"tile {meta['tile_width']}x{meta['tile_height']}, {meta.get('tile_count')} tiles")
        else:
            n_strips = meta.get('strip_count')
            kv("存储布局", f"strip, {n_strips} strip{'s' if n_strips != 1 else ''}, RowsPerStrip={meta.get('rows_per_strip')}")
    if meta.get("sony_tone_curve") is not None and meta.get("compression") == 32767:
        kv("Sony tone curve", str(meta.get("sony_tone_curve")))
    print()

    print("[像素实测]")
    stats = result.get("analysis")
    if stats:
        kv("采样数", f"{stats['count']:,}")
        kv("实测最小值", stats["min"])
        kv("实测最大值", stats["max"])
        kv("平均值", f"{stats['mean']:.1f}")
        kv("P1 / P50 / P99", f"{stats['p01']:.0f} / {stats['p50']:.0f} / {stats['p99']:.0f}")
        kv("实测最高位宽", f"{stats['highest_nonzero_bit']}-bit")
        kv("低位恒零位数", stats["low_zero_bits"])
        kv("mod16 余数覆盖", f"{stats['mod16_covered_bins']}/16")
        kv("量化 gcd", stats["gcd_step"])
        kv("唯一值数量", f"{stats['unique_count']:,}" + ("+" if stats.get("unique_capped") else ""))
        if stats.get("population_max") is not None:
            kv("全量扫描 min/max", f"{stats.get('population_min')} / {stats.get('population_max')}（高位证据）")
    else:
        kv("采样", "未能解码")
    enc = result.get("encoding") or {}
    if enc.get("encoding_precision"):
        kv("编码结构", enc["encoding_precision"])
    elif enc.get("jpeg_valid_bits"):
        kv("编码结构", f"lossless JPEG SOF precision={enc.get('jpeg_precision')}, "
           f"valid_bits={enc.get('jpeg_valid_bits')}, tile {enc.get('jpeg_width')}x{enc.get('jpeg_height')}x{enc.get('jpeg_components')}")
    else:
        kv("编码结构", enc.get("kind", "unknown"))
    print()

    warnings = list(verdict.get("warnings", []))
    if verdict.get("metadata_mismatch"):
        warnings.append(
            f"BitsPerSample(tag)={verdict.get('metadata_bits')} 与实测 "
            f"{effective}-bit 不一致；这里以像素数据为准。"
        )
    if warnings:
        print("[注意]")
        for warning in warnings:
            print(f"  ! {warning}")


def collect_paths(paths):
    out = []
    for item in paths:
        path = Path(item)
        if path.is_dir():
            out.extend(sorted(path.glob("*.ARW")))
            out.extend(sorted(path.glob("*.arw")))
        else:
            out.append(path)
    seen = set()
    unique = []
    for path in out:
        key = str(path).lower()
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique


def build_parser():
    parser = argparse.ArgumentParser(
        description="Verify the full Sony ARW payload (default), or sample it with --quick."
    )
    parser.add_argument("files", nargs="+", help="ARW files or directories containing ARW files")
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    parser.add_argument("--quick", action="store_true", help="sample pixels using Python only")
    parser.add_argument("--sample-rows", type=int, help="quick mode: rows sampled for uncompressed/cRAW data (default: 64)")
    parser.add_argument("--max-tiles", type=int, help="quick mode: lossless RAW tiles sampled (default: 5)")
    parser.add_argument("--rows-per-tile", type=int, help="quick mode: rows decoded per tile (default: 128)")
    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)
    for name, default in (("sample_rows", 64), ("max_tiles", 5), ("rows_per_tile", 128)):
        value = getattr(args, name)
        if value is not None and (not args.quick or value < 1):
            parser.error(f"--{name.replace('_', '-')} requires --quick and a positive count")
        if value is None:
            setattr(args, name, default)
    paths = collect_paths(args.files)
    if not paths:
        print("no ARW files found", file=sys.stderr)
        return 2
    if not args.quick:
        # The full verifier also imports the shared TIFF helpers in this file.
        from arw.verify_arw_bitdepth import report_files

        return report_files(paths, json_output=args.json)
    results = []
    for path in paths:
        try:
            results.append(analyze_arw(path, args))
        except Exception as exc:  # noqa: BLE001 - batch mode should report corrupt files and continue
            results.append({
                "file": str(path),
                "error": str(exc),
                "analysis": None,
                "verdict": {
                    "status": "error",
                    "effective_bits": None,
                    "confidence": "none",
                    "summary": str(exc),
                    "warnings": [],
                },
                "metadata": {},
                "encoding": {},
            })
    if args.json:
        print(json.dumps(results[0] if len(results) == 1 else results, ensure_ascii=False, indent=2))
    else:
        for result in results:
            print_human(result)
    return 1 if any((item.get("verdict") or {}).get("status") == "error" for item in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())

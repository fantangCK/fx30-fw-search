#!/usr/bin/env python3
"""Validate Sony legacy compressed ARW/cRAW files with the exact ARW2 block decoder.

The heavy decoder is bin/sony_arw2_verify.exe, a small C implementation whose
bitstream unpacking and pixel ordering replicate dcraw/LibRaw's
sony_arw2_load_raw().  This Python driver parses the ARW/TIFF metadata, invokes
that decoder, verifies structural invariants, and summarizes the effective
quantization of the decoded data.

Usage:
    python tools/arw/verify_arw2_libraw.py dumps/arw/DSC03870.ARW
    python tools/arw/verify_arw2_libraw.py dumps/arw/DSC03870.ARW --json
"""

import argparse
import hashlib
import json
import math
import struct
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from shutil import copyfileobj

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from arw_check import TiffParse, choose_raw_ifd, metadata_summary, strip_chunks, scalar

DEFAULT_CURVE = (8000, 10400, 12900, 14100)
HIST_BINS = 65536


def build_tone_curve(curve_tag):
    values = tuple(int(x) for x in (curve_tag or DEFAULT_CURVE))
    if len(values) != 4 or not any(values):
        values = DEFAULT_CURVE
    points = [0] + [(x >> 2) & 0xFFF for x in values] + [4095]
    curve = [0] * 4096
    for index in range(5):
        for pos in range(points[index] + 1, points[index + 1] + 1):
            curve[pos] = curve[pos - 1] + (1 << index)
    return curve, points, values


def read_histogram(path):
    data = Path(path).read_bytes()
    expected = HIST_BINS * 8
    if len(data) != expected:
        raise ValueError(f"histogram size {len(data)} != {expected}")
    return struct.unpack("<" + "Q" * HIST_BINS, data)


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def histogram_stats(hist):
    total = sum(hist)
    nonzero = [index for index, count in enumerate(hist) if count]
    if not total or not nonzero:
        raise ValueError("empty histogram")
    weighted = sum(index * count for index, count in enumerate(hist))
    or_value = 0
    for index in nonzero:
        or_value |= index
    low_zero_bits = 0
    for bit in range(16):
        if (or_value >> bit) & 1:
            break
        low_zero_bits += 1

    gcd_values = 0
    for index in nonzero:
        gcd_values = math.gcd(gcd_values, index)
    gcd_diff = 0
    for left, right in zip(nonzero, nonzero[1:]):
        gcd_diff = math.gcd(gcd_diff, right - left)

    mod16 = [sum(hist[remainder::16]) for remainder in range(16)]
    mod4 = [sum(hist[remainder::4]) for remainder in range(4)]
    mod2 = [sum(hist[remainder::2]) for remainder in range(2)]

    def percentile(q):
        target = (total - 1) * q / 100.0
        seen = 0
        for index, count in enumerate(hist):
            if not count:
                continue
            if seen <= target < seen + count:
                return index
            seen += count
        return nonzero[-1]

    return {
        "count": total,
        "zero_count": hist[0],
        "min": nonzero[0],
        "max": nonzero[-1],
        "mean": weighted / total,
        "p01": percentile(1),
        "p50": percentile(50),
        "p99": percentile(99),
        "unique_count": len(nonzero),
        "low_zero_bits": low_zero_bits,
        "gcd_values": gcd_values,
        "gcd_diff": gcd_diff,
        "mod2": mod2,
        "mod4": mod4,
        "mod16": mod16,
        "mod16_covered_bins": sum(1 for count in mod16 if count),
    }


def theoretical_output_levels(curve):
    levels = sorted({curve[pix << 1] for pix in range(2048)})
    steps = Counter(right - left for left, right in zip(levels, levels[1:]))
    return levels, dict(sorted(steps.items()))


def parse_key_value_output(text):
    result = {}
    for line in text.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            result[key.strip()] = value.strip()
    return result


def verify_file(path, keep_decoded=None):
    path = Path(path)
    data = path.read_bytes()
    tiff = TiffParse(data)
    raw_ifd = choose_raw_ifd(tiff)
    meta = metadata_summary(tiff, raw_ifd)

    width = meta.get("width")
    height = meta.get("height")
    compression = meta.get("compression")
    chunks = strip_chunks(raw_ifd)
    if compression != 32767:
        raise ValueError(f"not legacy Sony cRAW: compression={compression}")
    if len(chunks) != 1:
        raise ValueError(f"expected one cRAW strip, got {len(chunks)}")
    if not width or not height or chunks[0][1] != width * height:
        raise ValueError(
            "not ARW2 one-byte-per-pixel cRAW geometry: "
            f"strip={chunks[0][1] if chunks else None}, width*height={width * height if width and height else None}"
        )
    if width % 32:
        raise ValueError(f"width {width} is not divisible by 32")

    curve, curve_points, curve_tag = build_tone_curve(meta.get("sony_tone_curve"))
    levels, theoretical_steps = theoretical_output_levels(curve)
    theoretical_set = set(levels)

    exe = Path(__file__).parent / "bin" / "sony_arw2_verify.exe"
    if not exe.exists():
        raise FileNotFoundError(f"decoder executable missing: {exe}; run tools/arw/build_arw_verify_tools.ps1")

    with tempfile.TemporaryDirectory(prefix="arw2verify-") as temp_dir:
        temp = Path(temp_dir)
        decoded = temp / "decoded.u16le"
        hist_path = temp / "decoded.hist"
        command = [
            str(exe),
            str(path),
            str(chunks[0][0]),
            str(width),
            str(height),
            *(str(x) for x in curve_tag),
            str(decoded),
            str(hist_path),
        ]
        completed = subprocess.run(command, capture_output=True, text=True, check=False)
        decoder_output = parse_key_value_output(completed.stdout)
        if completed.returncode != 0:
            raise RuntimeError(
                f"decoder failed with exit {completed.returncode}: {completed.stderr.strip() or completed.stdout.strip()}"
            )

        expected_bytes = width * height * 2
        actual_bytes = decoded.stat().st_size
        if actual_bytes != expected_bytes:
            raise RuntimeError(f"decoded size {actual_bytes} != expected {expected_bytes}")
        hist = read_histogram(hist_path)
        stats = histogram_stats(hist)
        if stats["count"] != width * height:
            raise RuntimeError(f"histogram samples {stats['count']} != expected {width * height}")

        used_levels = {index for index, count in enumerate(hist) if count}
        unexpected = sorted(used_levels - theoretical_set)
        even_count = sum(hist[0::2])
        odd_count = sum(hist[1::2])
        sha256 = sha256_file(decoded)
        if keep_decoded:
            destination = Path(keep_decoded)
            destination.parent.mkdir(parents=True, exist_ok=True)
            with decoded.open("rb") as source, destination.open("xb") as output:
                copyfileobj(source, output)

    output_scale_bits = int(meta.get("white_level") or 0).bit_length() or 14
    invariant_ok = not unexpected and stats["count"] == width * height and actual_bytes == expected_bytes
    result = {
        "file": str(path),
        "decoder": "bin/sony_arw2_verify.exe (dcraw/LibRaw sony_arw2_load_raw-compatible)",
        "metadata": {
            "model": meta.get("model"),
            "software": meta.get("software"),
            "width": width,
            "height": height,
            "compression": compression,
            "bits_per_sample_tag": meta.get("bits_per_sample_tag"),
            "sony_raw_file_type": meta.get("sony_raw_file_type"),
            "white_level": meta.get("white_level"),
            "black_level": meta.get("black_level"),
            "sony_tone_curve_tag": curve_tag,
        },
        "decoder_selftest": decoder_output,
        "decoded_sha256": sha256,
        "decoded_bytes": actual_bytes,
        "analysis": stats,
        "craw_structure": {
            "compressed_bytes_per_sample": 1.0,
            "block_pixels": 16,
            "block_bytes": 16,
            "endpoint_bits_each": 11,
            "delta_bits": 7,
            "tone_curve_points": curve_points,
            "theoretical_output_levels": len(levels),
            "theoretical_output_step_histogram": theoretical_steps,
            "output_scale_bits": output_scale_bits,
        },
        "validation": {
            "structural_invariants_ok": invariant_ok,
            "unexpected_tone_curve_levels": len(unexpected),
            "unexpected_examples": unexpected[:16],
            "histogram_samples_match": stats["count"] == width * height,
            "decoded_size_match": actual_bytes == expected_bytes,
            "even_value_count": even_count,
            "odd_value_count": odd_count,
        },
        "verdict": {
            "class": "lossy-companded-craw",
            "is_true_lossless_14bit": False,
            "is_lossless_12bit": False,
            "max_tonal_levels": len(levels),
            "effective_tonal_bits_at_most": math.log2(len(levels)) if levels else None,
            "summary": (
                "有损 cRAW：11-bit min/max endpoints + 7-bit deltas + 非线性 tone curve；"
                f"重建到约 {output_scale_bits}-bit 标尺，但全局色调层级最多 {len(levels)} 个"
                f"（约 {math.log2(len(levels)):.1f}-bit 层级数），不是无损 14-bit 或无损 12-bit。"
            ),
        },
    }
    return result


def print_human(result):
    meta = result["metadata"]
    stats = result["analysis"]
    structure = result["craw_structure"]
    validation = result["validation"]
    verdict = result["verdict"]
    print(f"=== {result['file']} ===")
    print(f"解码器: {result['decoder']}")
    print(f"相机/固件: {meta['model']} / {meta['software']}")
    print(f"RAW: {meta['width']}x{meta['height']}, compression={meta['compression']}, "
          f"BitsPerSample(tag)={meta['bits_per_sample_tag']}, WhiteLevel={meta['white_level']}")
    print(f"解码样本: {stats['count']:,}, min/max/mean = {stats['min']} / {stats['max']} / {stats['mean']:.2f}")
    print(f"唯一输出值: {stats['unique_count']:,} / 理论最多 {structure['theoretical_output_levels']:,}")
    print(f"mod2 分布: {stats['mod2']}, mod4 分布: {stats['mod4']}")
    print(f"低位恒零位数: {stats['low_zero_bits']}, mod16 覆盖: {stats['mod16_covered_bins']}/16")
    print(f"tone curve 点: {structure['tone_curve_points']}, 理论相邻输出步长分布: {structure['theoretical_output_step_histogram']}")
    print(f"结构校验: {'通过' if validation['structural_invariants_ok'] else '失败'}, "
          f"曲线外异常值: {validation['unexpected_tone_curve_levels']}, "
          f"奇数值: {validation['odd_value_count']}")
    print(f"解码 RAW SHA-256: {result['decoded_sha256']}")
    print(f"结论: {verdict['summary']}")


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Verify Sony ARW2/cRAW effective bit depth using a LibRaw-compatible block decoder.")
    parser.add_argument("file", help="legacy compressed Sony ARW file")
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    parser.add_argument("--keep-decoded", help="optional path for the decoded little-endian uint16 RAW plane")
    args = parser.parse_args(argv)
    try:
        result = verify_file(args.file, args.keep_decoded)
    except Exception as exc:  # noqa: BLE001 - CLI should print concise validation errors
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_human(result)
    return 0 if result["validation"]["structural_invariants_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

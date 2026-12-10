#!/usr/bin/env python3
"""Full-payload Sony ARW bit-depth verifier.

This is the batch driver for the verification decoders in this directory:

* compression 32767 legacy cRAW -> bin/sony_arw2_verify.exe
  (dcraw/LibRaw sony_arw2_load_raw-compatible block decoder)
* compression 7 ARW lossless-compressed RAW -> bin/sony_arw_lossless_verify.exe
  (decodes the lossless bitstream embedded in the ARW; this is not a JPEG photo)
* compression 1 uncompressed 16-bit-aligned RAW -> direct full histogram scan

The report distinguishes file/encoding bit depth from the harder question of
what the sensor ADC originally produced.  TIFF BitsPerSample is metadata only.
"""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from arw_check import (
    TiffParse,
    choose_raw_ifd,
    collect_paths,
    format_exposure_time,
    metadata_summary,
    parse_lossless_jpeg,
    strip_chunks,
    tile_chunks,
)
from arw.verify_arw2_libraw import (
    histogram_stats,
    read_histogram,
    verify_file as verify_craw_file,
)


def run_command(command):
    completed = subprocess.run(command, capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        raise RuntimeError(
            f"command failed ({completed.returncode}): {' '.join(command)}\n"
            f"{completed.stderr.strip() or completed.stdout.strip()}"
        )
    return completed


def parse_key_values(text):
    result = {}
    for line in text.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            result[key] = value
    return result


def fixed_width_verdict(valid_bits, stats, compression_kind, metadata_bits):
    low_zero = stats["low_zero_bits"]
    effective = max(1, valid_bits - low_zero)
    dense_low_bits = stats["mod16_covered_bins"] == 16
    shifted_signature = low_zero > 0
    if stats["count"] >= 1_000_000 and (dense_low_bits or shifted_signature):
        confidence = "high"
    elif stats["count"] >= 100_000:
        confidence = "medium"
    else:
        confidence = "low"
    if low_zero == 0:
        quantization = "最低位非恒零，未观察到简单低位补零/左移痕迹"
    else:
        quantization = f"低 {low_zero} 位恒为 0，等效量化精度至多 {effective}-bit"
    return {
        "class": "fixed-width",
        "valid_scale_bits": valid_bits,
        "effective_file_bits": effective,
        "confidence": confidence,
        "metadata_bits": metadata_bits,
        "is_lossless_type": compression_kind in (1, 7),
        "summary": (
            f"文件量化表现为 {effective}-bit 量级（{confidence}）：{quantization}；"
            f"mod16 覆盖 {stats['mod16_covered_bins']}/16，gcd_diff={stats['gcd_diff']}。"
        ),
        "caveat": "这证明的是文件/编码层面的量化位深；传感器 ADC 原始位深仍可能被黑电平、数字增益或 ISP 处理掩盖。",
    }


def verify_lossless_compressed(path, data, raw_ifd, meta):
    chunks = tile_chunks(raw_ifd)
    if not chunks:
        raise ValueError("lossless-compressed ARW has no tile chunks")
    width = meta["width"]
    height = meta["height"]
    exe = Path(__file__).parent / "bin" / "sony_arw_lossless_verify.exe"
    if not exe.exists():
        raise FileNotFoundError(f"missing {exe}; run tools/arw/build_arw_verify_tools.ps1")

    sof, scan = None, None
    for offset, count in chunks:
        tile_sof, _tables, tile_scan = parse_lossless_jpeg(data[offset:offset + count])
        if sof is None:
            sof, scan = tile_sof, tile_scan
        elif tile_sof != sof or tile_scan["point_transform"] != scan["point_transform"]:
            raise ValueError("inconsistent lossless ARW tile headers")
    stream_precision = sof["precision"]

    with tempfile.TemporaryDirectory(prefix="arw-lossless-verify-") as temp_dir:
        temp = Path(temp_dir)
        manifest = temp / "tiles.manifest"
        hist_path = temp / "samples.hist"
        manifest.write_text("".join(f"{offset} {count}\n" for offset, count in chunks), encoding="ascii")
        completed = run_command([str(exe), str(path), str(manifest), str(hist_path)])
        decoder_output = parse_key_values(completed.stdout)
        hist = read_histogram(hist_path)

    stats = histogram_stats(hist)
    expected = width * height
    structure_ok = stats["count"] == expected and int(decoder_output.get("tiles", "0")) == len(chunks)
    if not structure_ok:
        raise RuntimeError(
            f"lossless decode geometry mismatch: samples {stats['count']} expected {expected}, "
            f"tiles {decoder_output.get('tiles')} expected {len(chunks)}"
        )
    verdict = fixed_width_verdict(stream_precision, stats, 7, meta.get("bits_per_sample_tag"))
    return {
        "encoding": {
            "kind": "arw-lossless-compressed",
            "decoder": "bin/sony_arw_lossless_verify.exe",
            "stream_precision_bits": stream_precision,
            "frame": f"{sof['width']}x{sof['height']}x{sof['components']}",
            "predictor": scan["predictor"],
            "tiles": len(chunks),
            "decoder_output": decoder_output,
        },
        "analysis": stats,
        "validation": {"structural_invariants_ok": structure_ok, "full_payload_decoded": True},
        "verdict": verdict,
    }


def histogram_from_uncompressed16(path, tiff, raw_ifd, meta):
    chunks = strip_chunks(raw_ifd)
    width = meta["width"]
    height = meta["height"]
    if len(chunks) != 1:
        raise ValueError(f"uncompressed verifier currently expects one strip, got {len(chunks)}")
    offset, byte_count = chunks[0]
    if byte_count != width * height * 2:
        raise ValueError(f"unsupported uncompressed strip size {byte_count}; expected {width * height * 2}")
    try:
        import numpy as np
    except ImportError as exc:
        raise RuntimeError("numpy is required for fast full uncompressed histogram verification") from exc
    dtype = np.dtype("<u2" if tiff.endian == "<" else ">u2")
    samples = np.memmap(path, dtype=dtype, mode="r", offset=offset, shape=(height, width))
    hist = np.bincount(samples.reshape(-1), minlength=65536).astype(np.uint64)
    return tuple(int(x) for x in hist), samples


def verify_uncompressed(path, tiff, raw_ifd, meta):
    hist, samples = histogram_from_uncompressed16(path, tiff, raw_ifd, meta)
    stats = histogram_stats(hist)
    width = meta["width"]
    height = meta["height"]
    structure_ok = stats["count"] == width * height
    white_bits = int(meta.get("white_level") or 0).bit_length()
    valid_bits = max(white_bits, int(stats["max"]).bit_length())
    verdict = fixed_width_verdict(valid_bits, stats, 1, meta.get("bits_per_sample_tag"))

    crop_stats = None
    origin = meta.get("default_crop_origin")
    crop = meta.get("default_crop_size")
    if origin and crop:
        try:
            import numpy as np
            x0, y0 = int(origin[0]), int(origin[1])
            cw, ch = int(crop[0]), int(crop[1])
            active = samples[y0:y0 + ch, x0:x0 + cw]
            active_hist = np.bincount(active.reshape(-1), minlength=65536).astype(np.uint64)
            crop_stats = histogram_stats(tuple(int(x) for x in active_hist))
        except Exception:
            crop_stats = None

    return {
        "encoding": {
            "kind": "arw-uncompressed-16bit-aligned",
            "decoder": "direct full-strip scan",
            "storage_bits": 16,
        },
        "analysis": stats,
        "active_crop_analysis": crop_stats,
        "validation": {"structural_invariants_ok": structure_ok, "full_payload_decoded": True},
        "verdict": verdict,
    }


def normalize_craw_result(result):
    return {
        "encoding": {
            "kind": "sony-legacy-craw",
            "decoder": result["decoder"],
            "compressed_bytes_per_sample": result["craw_structure"]["compressed_bytes_per_sample"],
        },
        "analysis": result["analysis"],
        "active_crop_analysis": None,
        "validation": {**result["validation"], "full_payload_decoded": True},
        "craw_structure": result["craw_structure"],
        "verdict": result["verdict"],
        "decoded_sha256": result["decoded_sha256"],
    }


def verify_arw(path):
    path = Path(path)
    data = path.read_bytes()
    tiff = TiffParse(data)
    raw_ifd = choose_raw_ifd(tiff)
    meta = metadata_summary(tiff, raw_ifd)
    compression = meta.get("compression")

    if compression == 7:
        specific = verify_lossless_compressed(path, data, raw_ifd, meta)
    elif compression == 1:
        specific = verify_uncompressed(path, tiff, raw_ifd, meta)
    elif compression == 32767:
        specific = normalize_craw_result(verify_craw_file(path))
    else:
        raise ValueError(f"unsupported ARW compression {compression}")

    return {
        "file": str(path),
        "size_bytes": len(data),
        "metadata": meta,
        **specific,
    }


def compact_line(result):
    meta = result["metadata"]
    verdict = result["verdict"]
    stats = result["analysis"]
    if verdict.get("class") == "lossy-companded-craw":
        bits = "lossy cRAW ≤11-bit tonal levels"
    else:
        bits = f"{verdict.get('effective_file_bits')}-bit file quantization"
    return (
        f"{Path(result['file']).name}: {bits}; model={meta.get('model')}; "
        f"unique={stats['unique_count']}; lowzero={stats['low_zero_bits']}; "
        f"mod16={stats['mod16_covered_bins']}/16; min/max={stats['min']}/{stats['max']}"
    )


def print_human(result):
    meta = result["metadata"]
    enc = result["encoding"]
    stats = result["analysis"]
    verdict = result["verdict"]
    validation = result["validation"]
    print(f"=== {result['file']} ===")
    print(f"解码方式: {enc['decoder']} ({enc['kind']})")
    print(f"相机/固件: {meta['model']} / {meta['software']}")
    exposure = format_exposure_time(meta.get("exposure_time")) or "-"
    print(f"拍摄: {meta.get('datetime_original') or meta.get('datetime') or '-'}, "
          f"ISO {meta.get('iso') or '-'}, 快门 {exposure}")
    print(f"RAW: {meta['width']}x{meta['height']}, compression={meta['compression']}, "
          f"BitsPerSample(tag)={meta['bits_per_sample_tag']}, WhiteLevel={meta['white_level']}, "
          f"RawFileType={meta['sony_raw_file_type']}")
    print(f"RAW 负载: {meta['payload_bytes']:,} / 文件 {result['size_bytes']:,} bytes, "
          f"CFA={meta.get('cfa_pattern_name')}, 黑电平={meta.get('black_level')}")
    print(f"全量样本: {stats['count']:,} (零值 {stats.get('zero_count', 0):,}), min/max/mean = {stats['min']} / {stats['max']} / {stats['mean']:.2f}, "
          f"P1/P50/P99 = {stats['p01']} / {stats['p50']} / {stats['p99']}")
    print(f"唯一值: {stats['unique_count']:,}, 低位恒零: {stats['low_zero_bits']}, "
          f"mod16覆盖: {stats['mod16_covered_bins']}/16, gcd_diff={stats['gcd_diff']}")
    print(f"mod2: {stats['mod2']}, mod4: {stats['mod4']}")
    if enc.get("stream_precision_bits"):
        print(f"ARW 内嵌无损压缩流精度: {enc['stream_precision_bits']}-bit, "
              f"tile帧={enc.get('frame')}, tiles={enc.get('tiles')}")
    if result.get("craw_structure"):
        structure = result["craw_structure"]
        print(f"cRAW 结构: 11-bit endpoints + 7-bit deltas, 理论输出层级={structure['theoretical_output_levels']}, "
              f"步长分布={structure['theoretical_output_step_histogram']}")
    if result.get("active_crop_analysis"):
        active = result["active_crop_analysis"]
        print(f"有效成像区: unique={active['unique_count']:,}, min/max={active['min']}/{active['max']}, "
              f"lowzero={active['low_zero_bits']}, mod16={active['mod16_covered_bins']}/16")
    print(f"结构校验: {'通过' if validation.get('structural_invariants_ok') else '失败'}, "
          f"全量解码: {'是' if validation.get('full_payload_decoded') else '否'}")
    print(f"结论: {verdict['summary']}")
    if verdict.get("caveat"):
        print(f"限制: {verdict['caveat']}")
    print()


def report_files(paths, *, json_output=False):
    results = []
    for path in paths:
        try:
            results.append(verify_arw(path))
        except Exception as exc:  # noqa: BLE001 - batch CLI reports and continues
            results.append({"file": str(path), "error": str(exc), "verdict": {"summary": str(exc)}, "metadata": {}, "encoding": {}, "analysis": {}, "validation": {}})

    if json_output:
        print(json.dumps(results[0] if len(results) == 1 else results, ensure_ascii=False, indent=2))
    else:
        for result in results:
            if result.get("error"):
                print(f"=== {result['file']} ===\nerror: {result['error']}\n")
            else:
                print_human(result)
        print("摘要:")
        for result in results:
            if not result.get("error"):
                print("  " + compact_line(result))
    return 0 if all(result["validation"].get("structural_invariants_ok") for result in results) else 1


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Full-payload Sony ARW bit-depth verifier")
    parser.add_argument("files", nargs="+", help="ARW files or directories containing ARW files")
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    args = parser.parse_args(argv)
    paths = collect_paths(args.files)
    if not paths:
        parser.error("no ARW files found")
    return report_files(paths, json_output=args.json)


if __name__ == "__main__":
    raise SystemExit(main())

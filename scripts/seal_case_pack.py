#!/usr/bin/env python3
"""
Seal a benchmark case pack under docs/validation/BENCHMARK_PROTOCOL.md.

Generates disk.img bit-for-bit from definition.json, writes ground_truth.json,
and records image_sha256 in case_manifest.json.

Usage:
    python3 scripts/seal_case_pack.py --case txt-header-wipe-contig-v1
    python3 scripts/seal_case_pack.py --all
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.data.corruptor import DiskCorruptor  # noqa: E402

CASE_PACKS = ROOT / "data" / "case_packs"


def _build_content(spec: dict) -> bytes:
    content = spec["content"]
    kind = content.get("kind", "raw")
    if kind == "template":
        marker = content["marker"]
        body = content["body"]
        repeat = int(content.get("repeat", 1))
        return ((marker + body) * repeat).encode("utf-8")
    if kind == "raw_utf8":
        return content["text"].encode("utf-8")
    if kind == "file":
        path = ROOT / content["path"]
        return path.read_bytes()
    if kind == "synthetic_jpeg":
        return _synthetic_jpeg(
            width=int(content.get("width", 48)),
            height=int(content.get("height", 48)),
            quality=int(content.get("quality", 85)),
            seed=int(content.get("seed", 42)),
        )
    if kind == "synthetic_png":
        return _synthetic_png(
            width=int(content.get("width", 48)),
            height=int(content.get("height", 48)),
            seed=int(content.get("seed", 42)),
        )
    if kind == "synthetic_zip":
        return _synthetic_zip(
            members=content.get("members")
            or {"readme.txt": b"UNDELETION_ZIP_MARKER\npayload for truncated zip case\n"},
        )
    raise ValueError(f"Unknown content kind: {kind}")


def _synthetic_jpeg(width: int, height: int, quality: int, seed: int) -> bytes:
    import io

    from PIL import Image, ImageDraw

    rng = __import__("random").Random(seed)
    img = Image.new("RGB", (width, height), color=(rng.randint(0, 255), rng.randint(0, 255), rng.randint(0, 255)))
    draw = ImageDraw.Draw(img)
    draw.rectangle([4, 4, width - 5, height - 5], outline=(255, 255, 0), width=2)
    draw.line([0, 0, width, height], fill=(0, 255, 0), width=1)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def _synthetic_png(width: int, height: int, seed: int) -> bytes:
    import io

    from PIL import Image, ImageDraw

    rng = __import__("random").Random(seed)
    img = Image.new("RGB", (width, height), color=(rng.randint(0, 200), rng.randint(0, 200), rng.randint(0, 200)))
    draw = ImageDraw.Draw(img)
    draw.ellipse([6, 6, width - 7, height - 7], outline=(255, 0, 0), width=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _synthetic_zip(members: dict) -> bytes:
    import io
    import zipfile

    buf = io.BytesIO()
    # Fixed timestamps for bit-stable ground truth across seal vs protocol rebuild
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, payload in sorted(members.items()):
            data = payload.encode("utf-8") if isinstance(payload, str) else bytes(payload)
            info = zipfile.ZipInfo(filename=name, date_time=(2020, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, data)
    return buf.getvalue()


def _wipe_tail_bytes(corruptor: DiskCorruptor, block_map: list[int], data_len: int, truncate_bytes: int) -> None:
    """Zero the last ``truncate_bytes`` of the payload on disk (partial overwrite / truncation)."""
    if truncate_bytes <= 0 or not block_map:
        return
    wipe_n = min(truncate_bytes, data_len)
    # File spans block_map in order, each block up to block_size bytes of payload
    bs = corruptor.block_size
    # Absolute byte offset of end of payload within the image layout
    end_off = data_len
    start_off = max(0, end_off - wipe_n)
    with open(corruptor.output_path, "r+b") as dst:
        for byte_i in range(start_off, end_off):
            local_block = byte_i // bs
            if local_block >= len(block_map):
                break
            disk_block = block_map[local_block]
            within = byte_i % bs
            dst.seek(disk_block * bs + within)
            dst.write(b"\x00")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def seal_case(case_id: str) -> Path:
    case_dir = CASE_PACKS / case_id
    definition_path = case_dir / "definition.json"
    if not definition_path.is_file():
        raise FileNotFoundError(f"Missing definition: {definition_path}")

    definition = json.loads(definition_path.read_text(encoding="utf-8"))
    if definition.get("case_id") != case_id:
        raise ValueError(f"case_id mismatch in {definition_path}")

    disk_cfg = definition["disk"]
    img_path = case_dir / "disk.img"
    ground_truth_path = case_dir / "ground_truth.json"
    manifest_path = case_dir / "case_manifest.json"

    corruptor = DiskCorruptor(
        str(img_path),
        disk_size_mb=int(disk_cfg["size_mb"]),
        block_size=int(disk_cfg.get("block_size", 512)),
        seed=int(disk_cfg.get("seed", 42)),
    )
    corruptor.create_empty_disk(fill_byte=int(disk_cfg.get("fill_byte", 0)))

    gt_files = []
    protected: list[int] = []

    for spec in definition["files"]:
        data = _build_content(spec)
        layout = spec.get("layout", "contiguous")
        start_block = int(spec["start_block"])

        if layout == "contiguous":
            corruptor.inject_bytes(data, start_block=start_block)
            block_map = corruptor.contiguous_block_map(start_block, len(data))
        elif layout == "non_contiguous":
            block_map = list(spec["block_indices"])
            corruptor.inject_bytes_at_blocks(data, block_map)
        else:
            raise ValueError(f"Unknown layout: {layout}")

        protected.extend(block_map)

        wipe = int(spec.get("wipe_header_bytes", 0))
        if wipe > 0:
            corruptor.wipe_header(block_map[0], bytes_to_wipe=wipe)

        truncate = int(spec.get("truncate_bytes", 0))
        if truncate > 0:
            _wipe_tail_bytes(corruptor, block_map, data_len=len(data), truncate_bytes=truncate)

        gt_files.append(
            {
                "file_id": spec["file_id"],
                "format": spec["format"],
                "original_sha256": _sha256_bytes(data),
                "size_bytes": len(data),
                "block_map": block_map,
                "corruption_applied": spec.get("corruption_applied", "none"),
                "wipe_header_bytes": wipe,
                "truncate_bytes": truncate,
                "layout": layout,
                "success_criteria": spec.get("success_criteria", {}),
                "marker": (spec.get("content") or {}).get("marker"),
                "expected_triage": spec.get("expected_triage"),
                "allowed_buckets": spec.get("allowed_buckets"),
            }
        )

    junk_records = []

    def _write_junk_block(kind: str, bi: int) -> None:
        protected.append(bi)
        if kind == "partial_jpeg_soi":
            payload = b"\xff\xd8\xff" + b"\x00" * (corruptor.block_size - 3)
        elif kind == "partial_png_sig":
            payload = b"\x89PNG\r\n\x1a\n" + b"\x00" * (corruptor.block_size - 8)
        elif kind == "orphan_text":
            payload = b"ORPHAN_NO_GT_MARKER\n" + b"x" * (corruptor.block_size - 20)
        else:
            rng = __import__("random").Random(int(disk_cfg.get("seed", 42)) + bi)
            payload = bytes(rng.getrandbits(8) for _ in range(corruptor.block_size))
        with open(corruptor.output_path, "r+b") as dst:
            dst.seek(bi * corruptor.block_size)
            dst.write(payload[: corruptor.block_size])

    for junk in definition.get("junk", []):
        kind = junk.get("kind", "noise_block")
        start = int(junk["start_block"])
        n_blocks = int(junk.get("blocks", 1))
        for i in range(n_blocks):
            _write_junk_block(kind, start + i)
        junk_records.append(
            {
                "kind": kind,
                "start_block": start,
                "blocks": n_blocks,
                "is_ground_truth": False,
            }
        )

    # Dense decoy pattern for scale spikes (avoid huge definition.json arrays)
    for pat in definition.get("junk_patterns", []):
        kind = pat.get("kind", "partial_jpeg_soi")
        start = int(pat["start_block"])
        stride = int(pat.get("stride", 1))
        count = int(pat.get("count", 1))
        written = 0
        bi = start
        while written < count and bi < corruptor.total_blocks:
            _write_junk_block(kind, bi)
            written += 1
            bi += stride
        junk_records.append(
            {
                "kind": kind,
                "start_block": start,
                "stride": stride,
                "count": written,
                "pattern": True,
                "is_ground_truth": False,
            }
        )

    noise = float(disk_cfg.get("noise_intensity", 0.0))
    if noise > 0:
        corruptor.add_noise(intensity=noise, protected_blocks=protected)

    image_sha256 = _sha256_file(img_path)

    ground_truth = {
        "case_id": case_id,
        "protocol_version": definition.get("protocol_version", "0.1.0"),
        "block_size": corruptor.block_size,
        "files": gt_files,
        "junk": junk_records,
        "non_ground_truth_note": (
            "Blocks listed under junk/ and noise are not recoverable objects; "
            "outputs matching only junk inflate false_file_rate."
        ),
    }
    ground_truth_path.write_text(json.dumps(ground_truth, indent=2) + "\n", encoding="utf-8")

    manifest = {
        "case_id": case_id,
        "protocol_version": definition.get("protocol_version", "0.1.0"),
        "description": definition.get("description", ""),
        "image_path": "disk.img",
        "image_sha256": image_sha256,
        "ground_truth_path": "ground_truth.json",
        "definition_path": "definition.json",
        "disk": disk_cfg,
        "carver_expectation": {
            x["file_id"]: x.get("carver_expectation") for x in definition["files"]
        },
        "seal_note": "Regenerate with: python3 scripts/seal_case_pack.py --case " + case_id,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    print(f"Sealed {case_id}")
    print(f"  image: {img_path} ({image_sha256[:16]}…)")
    print(f"  files: {len(gt_files)}")
    return case_dir


def main() -> int:
    parser = argparse.ArgumentParser(description="Seal benchmark case packs")
    parser.add_argument("--case", help="Case id under data/case_packs/")
    parser.add_argument("--all", action="store_true", help="Seal every case with definition.json")
    args = parser.parse_args()

    if args.all:
        cases = sorted(p.parent.name for p in CASE_PACKS.glob("*/definition.json"))
        if not cases:
            print("No case definitions found", file=sys.stderr)
            return 1
        for case_id in cases:
            seal_case(case_id)
        return 0

    if not args.case:
        parser.error("Provide --case ID or --all")
    seal_case(args.case)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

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
    raise ValueError(f"Unknown content kind: {kind}")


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

        gt_files.append(
            {
                "file_id": spec["file_id"],
                "format": spec["format"],
                "original_sha256": _sha256_bytes(data),
                "size_bytes": len(data),
                "block_map": block_map,
                "corruption_applied": spec.get("corruption_applied", "none"),
                "wipe_header_bytes": wipe,
                "layout": layout,
                "success_criteria": spec.get("success_criteria", {}),
                "marker": (spec.get("content") or {}).get("marker"),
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

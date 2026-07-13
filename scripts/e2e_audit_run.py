#!/usr/bin/env python3
"""End-to-end audit: corrupt a known file, recover, resurrect, compare."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

# Project root on path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.config import CLASSIFIER_PATH, SEQUENCER_PATH, REPAIRER_PATH, REPAIRER_FALLBACK_PATH
from src.data.corruptor import DiskCorruptor
from src.models.ipc_contracts import ResurrectBatchRequest
from src.services.manager import UndeletionManager


ORIGINAL_TEXT = (
    "UNDELETION_E2E_AUDIT_MARKER\n"
    "The quick brown fox jumps over the lazy dog.\n"
    "Line three: binary forensic recovery test payload.\n"
    "END_OF_FILE\n"
) * 15  # multi-block span


def _similarity(a: bytes, b: bytes) -> float:
    if not a and not b:
        return 1.0
    common = sum(1 for x, y in zip(a, b) if x == y)
    return common / max(len(a), len(b))


def run_case(name: str, work_dir: Path, source_path: Path, wipe_bytes: int, file_label: str) -> dict:
    img_path = work_dir / f"{name}.img"
    out_dir = work_dir / f"{name}_out"
    shutil.rmtree(out_dir, ignore_errors=True)
    out_dir.mkdir(parents=True)

    corruptor = DiskCorruptor(str(img_path), disk_size_mb=2)
    corruptor.create_empty_disk(fill_byte=0x00)
    start_block = corruptor.inject_file(str(source_path), start_block=20)
    corruptor.wipe_header(start_block, bytes_to_wipe=wipe_bytes)
    corruptor.add_noise(intensity=0.03)

    manager = UndeletionManager(
        classifier_path=str(CLASSIFIER_PATH),
        sequencer_path=str(SEQUENCER_PATH),
    )
    recover = manager.run_full_recovery(str(img_path), str(out_dir))

    # Rules-only resurrect
    manager2 = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    rules_resp = manager2.resurrect_batch(
        ResurrectBatchRequest(output_dir=str(out_dir), rules_only=True)
    )

    # GGUF resurrect if model + llama_cpp available
    gguf_resp = None
    gguf_error = None
    try:
        import llama_cpp  # noqa: F401

        repair_path = REPAIRER_PATH if REPAIRER_PATH.exists() else REPAIRER_FALLBACK_PATH
        manager3 = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
        if manager3.enable_ai_repair(str(repair_path)):
            gguf_resp = manager3.resurrect_batch(
                ResurrectBatchRequest(output_dir=str(out_dir), rules_only=False)
            )
        else:
            gguf_error = f"GGUF model not found: {repair_path}"
    except ImportError as e:
        gguf_error = str(e)

    original = source_path.read_bytes()
    buckets = {b.name: list(b.iterdir()) if b.is_dir() else [] for b in out_dir.iterdir() if b.is_dir()}

    best_match = {"bucket": None, "file": None, "similarity": 0.0, "contains_marker": False}
    for bucket, files in buckets.items():
        for f in files:
            if not f.is_file():
                continue
            data = f.read_bytes()
            sim = _similarity(original, data)
            marker = b"UNDELETION_E2E_AUDIT_MARKER" in data
            if sim > best_match["similarity"] or (sim == best_match["similarity"] and marker):
                best_match = {
                    "bucket": bucket,
                    "file": f.name,
                    "similarity": round(sim, 4),
                    "contains_marker": marker,
                    "size": len(data),
                }

    return {
        "case": name,
        "file_type": file_label,
        "degraded_mode": manager.degraded_mode,
        "start_block": start_block,
        "wipe_bytes": wipe_bytes,
        "recover": {
            "healthy": recover.healthy_count,
            "corrupted": recover.corrupted_count,
            "unrecoverable": recover.unrecoverable_count,
            "files": [
                {"name": e.filename, "bucket": e.bucket, "integrity": round(e.integrity, 3), "type": e.type}
                for e in recover.files
            ],
        },
        "resurrect_rules_only": {
            "attempted": rules_resp.attempted,
            "resurrected": rules_resp.resurrected,
            "still_broken": rules_resp.still_broken,
        },
        "resurrect_gguf": (
            {
                "attempted": gguf_resp.attempted,
                "resurrected": gguf_resp.resurrected,
                "still_broken": gguf_resp.still_broken,
            }
            if gguf_resp
            else {"error": gguf_error}
        ),
        "best_recovered_match": best_match,
        "buckets": {k: [p.name for p in v] for k, v in buckets.items()},
    }


def main() -> int:
    work_dir = Path(tempfile.mkdtemp(prefix="undeletion_e2e_"))
    os.environ.setdefault("UNDELETE_IMAGE_ROOTS", f"{work_dir}{os.pathsep}/tmp{os.pathsep}/var/tmp")

    txt_path = work_dir / "audit_source.txt"
    txt_path.write_text(ORIGINAL_TEXT, encoding="utf-8")

    # Minimal JPEG for rule+GGUF path
    jpeg_path = work_dir / "audit_source.jpg"
    jpeg_path.write_bytes(
        b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
        + b"\xff\xd9" + b"\x00" * 400
    )

    results = [
        run_case("txt_wipe8", work_dir, txt_path, wipe_bytes=8, file_label="text"),
        run_case("txt_wipe64", work_dir, txt_path, wipe_bytes=64, file_label="text"),
        run_case("jpeg_wipe3", work_dir, jpeg_path, wipe_bytes=3, file_label="jpeg"),
    ]

    report = {
        "work_dir": str(work_dir),
        "classifier": str(CLASSIFIER_PATH),
        "sequencer": str(SEQUENCER_PATH),
        "repairer": str(REPAIRER_PATH),
        "original_text_bytes": len(ORIGINAL_TEXT.encode()),
        "original_text_preview": ORIGINAL_TEXT[:120],
        "cases": results,
    }

    report_path = work_dir / "E2E_AUDIT_RESULTS.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"\nReport: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
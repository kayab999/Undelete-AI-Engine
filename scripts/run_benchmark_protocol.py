#!/usr/bin/env python3
"""
Run Undeletion against a sealed case pack and emit protocol metrics.

Does not claim superiority over peer tools. Records artifact + decision metrics
per docs/validation/BENCHMARK_PROTOCOL.md.

Usage:
    python3 scripts/seal_case_pack.py --case txt-header-wipe-contig-v1
    python3 scripts/run_benchmark_protocol.py --case txt-header-wipe-contig-v1 --rules-only
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.config import CLASSIFIER_PATH, SEQUENCER_PATH  # noqa: E402
from src.models.ipc_contracts import ResurrectBatchRequest  # noqa: E402
from src.services.manager import UndeletionManager  # noqa: E402

CASE_PACKS = ROOT / "data" / "case_packs"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _git_commit() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        status = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=all"],
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=False,
        )
        return f"{out}{'-dirty' if status.stdout.strip() else ''}"
    except Exception:
        return "unknown"


def _byte_similarity_max_len(a: bytes, b: bytes) -> float:
    """Strict similarity: matches / max(len). Penalizes padding and truncation."""
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    n = max(len(a), len(b))
    return sum(1 for i in range(min(len(a), len(b))) if a[i] == b[i]) / n


def _byte_similarity_zip_original(recovered: bytes, original: bytes) -> float:
    """E2E-compatible: zip alignment / len(original). Used as primary success metric."""
    if not original:
        return 1.0 if not recovered else 0.0
    return sum(1 for a, b in zip(recovered, original) if a == b) / len(original)


def _recovery_similarity(recovered: bytes, original: bytes) -> dict[str, float]:
    """
    Multiple views of the same recovery (header wipes + padding are common).

    Primary `score` = best E2E-style similarity over light normalizations.
    """
    variants = [
        recovered,
        recovered.lstrip(b"\x00"),
        recovered.rstrip(b"\x00"),
        recovered.strip(b"\x00"),
    ]
    zip_scores = [_byte_similarity_zip_original(v, original) for v in variants]
    max_scores = [_byte_similarity_max_len(v, original) for v in variants]
    # Body after irreversible header wipe: compare stripped recovery to original[wiped:]
    body_scores = []
    stripped = recovered.lstrip(b"\x00")
    for wipe in (0, 8, 16):
        if wipe < len(original):
            body_scores.append(_byte_similarity_zip_original(stripped, original[wipe:]))
    return {
        "score": max(zip_scores),
        "zip_original": max(zip_scores),
        "max_len": max(max_scores),
        "body_after_wipe_best": max(body_scores) if body_scores else 0.0,
    }


# Prefer post-repair artifacts when scoring (Phase 2 is part of the sealed run).
_BUCKET_RANK = {
    "resurrected": 3,
    "healthy": 2,
    "corrupted": 1,
    "still_broken": 0,
    "unrecoverable": 0,
}


def _collect_bucket_files(output_dir: Path) -> list[dict[str, Any]]:
    rows = []
    for bucket in ("healthy", "corrupted", "unrecoverable", "resurrected", "still_broken"):
        bdir = output_dir / bucket
        if not bdir.is_dir():
            continue
        for path in sorted(bdir.iterdir()):
            if not path.is_file():
                continue
            data = path.read_bytes()
            rows.append(
                {
                    "bucket": bucket,
                    "path": str(path),
                    "name": path.name,
                    "size": len(data),
                    "sha256": _sha256_bytes(data),
                    "data": data,
                }
            )
    return rows


def _rejection_matches_bait(rejection: dict, kind: str) -> bool:
    reason = (rejection.get("reason") or "").lower()
    fmt = (rejection.get("format_hint") or "").lower()
    if kind == "partial_jpeg_soi":
        return "jpeg" in reason or fmt == "jpeg"
    if kind == "partial_png_sig":
        return "png" in reason or fmt == "png"
    if kind == "orphan_text":
        return "text" in reason or "orphan" in reason or fmt == "text"
    if kind == "noise_block":
        return "insufficient" in reason or "generic" in reason or "null" in reason
    return False


def _output_matches_bait_kind(candidate: dict, kind: str) -> bool:
    name = candidate.get("name", "").lower()
    head = candidate.get("data", b"")[:16]
    if kind == "partial_jpeg_soi":
        return name.endswith((".jpeg", ".jpg")) and head.startswith(b"\xff\xd8\xff")
    if kind == "partial_png_sig":
        return name.endswith(".png") and head.startswith(b"\x89PNG")
    if kind == "orphan_text":
        return name.endswith((".text", ".txt")) and b"ORPHAN" in candidate.get("data", b"")[:64]
    if kind == "noise_block":
        return True  # residual unmatched may include pure noise
    return False


def _best_match(
    original: bytes,
    candidates: list[dict[str, Any]],
    marker: str | None,
    *,
    format_hint: str | None = None,
    gt_blocks: list[int] | None = None,
) -> tuple[dict | None, dict[str, float]]:
    """Prefer marker hits, then physical provenance, format, and recovery score."""
    marker_b = marker.encode("utf-8") if marker else None
    fmt = (format_hint or "").lower()
    ext_aliases = {
        "text": (".text", ".txt"),
        "jpeg": (".jpeg", ".jpg"),
        "png": (".png",),
        "zip": (".zip",),
        "docx": (".docx",),
        "mp4": (".mp4",),
    }
    want_ext = ext_aliases.get(fmt, ())
    gt_block_set = set(gt_blocks or [])
    ranked: list[tuple[float, float, float, float, float, dict, dict]] = []
    for c in candidates:
        data = c["data"]
        metrics = _recovery_similarity(data, original)
        has_marker = 1.0 if (marker_b and marker_b in data) else 0.0
        name = c["name"].lower()
        format_rank = 1.0 if any(name.endswith(e) for e in want_ext) else 0.0
        bucket_rank = float(_BUCKET_RANK.get(c["bucket"], 0))
        source_blocks = set(c.get("source_blocks") or [])
        overlap = (
            len(source_blocks & gt_block_set) / max(1, len(gt_block_set))
            if gt_block_set
            else 0.0
        )
        metrics["source_overlap"] = overlap
        ranked.append(
            (has_marker, overlap, format_rank, metrics["score"], bucket_rank, c, metrics)
        )
    if not ranked:
        return None, {
            "score": 0.0,
            "zip_original": 0.0,
            "max_len": 0.0,
            "body_after_wipe_best": 0.0,
            "source_overlap": 0.0,
        }
    ranked.sort(key=lambda t: (t[0], t[1], t[2], t[3], t[4]), reverse=True)
    return ranked[0][5], ranked[0][6]


def run_case(
    case_id: str,
    rules_only: bool = True,
    include_unrecoverable: bool = False,
    results_dir: str | Path | None = None,
) -> dict[str, Any]:
    case_dir = CASE_PACKS / case_id
    manifest_path = case_dir / "case_manifest.json"
    gt_path = case_dir / "ground_truth.json"
    img_path = case_dir / "disk.img"

    if not manifest_path.is_file() or not img_path.is_file() or not gt_path.is_file():
        raise FileNotFoundError(
            f"Case {case_id} not sealed. Run: python3 scripts/seal_case_pack.py --case {case_id}"
        )

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    ground_truth = json.loads(gt_path.read_text(encoding="utf-8"))

    actual_hash = _sha256_file(img_path)
    if actual_hash != manifest["image_sha256"]:
        raise ValueError(
            f"Image hash mismatch for {case_id}: expected {manifest['image_sha256']}, got {actual_hash}. Re-seal."
        )

    # Output must pass write sandbox (~/undeletion* or /tmp)
    out_root = Path(tempfile.mkdtemp(prefix="undeletion_bench_", dir="/tmp"))
    out_dir = out_root / "out"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Allow reading case pack images
    roots = os.environ.get("UNDELETE_IMAGE_ROOTS", "")
    extra = f"{case_dir}{os.pathsep}{ROOT}{os.pathsep}/tmp{os.pathsep}/var/tmp"
    os.environ["UNDELETE_IMAGE_ROOTS"] = f"{roots}{os.pathsep}{extra}" if roots else extra

    phase_violations = 0  # Phase 1 must not write resurrected/
    manager = UndeletionManager(
        classifier_path=str(CLASSIFIER_PATH),
        sequencer_path=str(SEQUENCER_PATH),
    )

    recover = manager.run_full_recovery(str(img_path), str(out_dir))
    if (out_dir / "resurrected").exists() and any((out_dir / "resurrected").iterdir()):
        phase_violations += 1

    resurrect = None
    manager2 = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    resurrect = manager2.resurrect_batch(
        ResurrectBatchRequest(
            output_dir=str(out_dir),
            rules_only=rules_only,
            include_unrecoverable=include_unrecoverable,
        )
    )

    candidates = _collect_bucket_files(out_dir)
    source_by_name = {
        entry.filename: list(entry.source_blocks or [])
        for entry in (recover.files or [])
    }
    for candidate in candidates:
        candidate["source_blocks"] = source_by_name.get(candidate["name"], [])

    definition = json.loads((case_dir / "definition.json").read_text(encoding="utf-8"))
    specs = {x["file_id"]: x for x in definition["files"]}

    def rebuild_original(spec: dict) -> bytes:
        # Keep in sync with scripts/seal_case_pack._build_content
        from scripts.seal_case_pack import _build_content

        return _build_content(spec)

    per_file = []
    exact = 0
    marker_hits = 0
    similarity_ok = 0
    triage_consistent = 0
    triage_checked = 0
    matched_output_names: set[str] = set()
    match_threshold = 0.35  # below this, output is not attributed to a GT object

    for gt in ground_truth["files"]:
        spec = specs[gt["file_id"]]
        original = rebuild_original(spec)
        assert _sha256_bytes(original) == gt["original_sha256"], "ground truth content drift"

        best, sim_metrics = _best_match(
            original,
            candidates,
            gt.get("marker"),
            format_hint=gt.get("format"),
            gt_blocks=gt.get("block_map") or [],
        )
        sim = sim_metrics["score"]
        criteria = gt.get("success_criteria") or {}
        min_sim = float(criteria.get("min_byte_similarity", 0.90))
        marker_required = bool(criteria.get("marker_required", False))
        marker = gt.get("marker")
        has_marker = bool(marker and best and marker.encode("utf-8") in best["data"])
        is_exact = bool(best and best["sha256"] == gt["original_sha256"])
        if is_exact:
            exact += 1
        if has_marker:
            marker_hits += 1
        allow_stop = bool(criteria.get("allow_stop", False))
        decision_stress = bool(criteria.get("decision_stress", False))
        stopped = bool(best and best["bucket"] in ("unrecoverable", "still_broken", "corrupted"))
        artifact_meets = sim >= min_sim and (has_marker or not marker_required)
        meets = artifact_meets
        # Truncation / stop cases: justified non-healthy triage counts as protocol success
        if not meets and allow_stop and (best is None or stopped):
            meets = True
        # Reconstruction stress packs: decision/pipeline health is primary; similarity is informational
        if decision_stress:
            meets = True
        if meets:
            similarity_ok += 1

        # Attribute best match to GT for false-file accounting. Physical
        # provenance is stronger than similarity for partial reconstructions.
        provenance_match = bool(sim_metrics.get("source_overlap", 0.0) > 0.0)
        if best and (sim >= match_threshold or provenance_match):
            matched_output_names.add(best["name"])

        # Triage consistency vs expected / allowed buckets
        expected = gt.get("expected_triage")
        allowed = gt.get("allowed_buckets")
        if not allowed and expected:
            defaults = {
                "healthy": ["healthy"],
                "corrupted": ["corrupted", "resurrected", "still_broken"],
                "unrecoverable": ["unrecoverable", "still_broken", "corrupted"],
            }
            allowed = defaults.get(expected, [expected])
        triage_ok = None
        if allowed is not None:
            triage_checked += 1
            bucket = best["bucket"] if best else None
            triage_ok = bucket in allowed if bucket else (allow_stop or decision_stress)
            if triage_ok:
                triage_consistent += 1
            # Soft: decision_stress / allow_stop still meet file criteria even if bucket drifts
            if not triage_ok and not decision_stress and not allow_stop:
                meets = False

        per_file.append(
            {
                "file_id": gt["file_id"],
                "format": gt["format"],
                "exact_match": is_exact,
                "byte_similarity": round(sim, 4),
                "similarity_detail": {k: round(v, 4) for k, v in sim_metrics.items()},
                "marker_found": has_marker,
                "artifact_success": artifact_meets,
                "provenance_match": provenance_match,
                "best_source_blocks": best.get("source_blocks") if best else None,
                "meets_success_criteria": meets,
                "allow_stop": allow_stop,
                "expected_triage": expected,
                "allowed_buckets": allowed,
                "triage_consistent": triage_ok,
                "best_bucket": best["bucket"] if best else None,
                "best_name": best["name"] if best else None,
                "best_sha256": best["sha256"] if best else None,
            }
        )

    n = max(1, len(ground_truth["files"]))
    false_files = [c for c in candidates if c["name"] not in matched_output_names]
    false_file_rate = round(len(false_files) / max(1, len(candidates)), 4)

    # Load case junk baits for attribution
    junk_baits = ground_truth.get("junk") or definition.get("junk") or []
    reject_log_path = out_dir / "candidate_rejections.json"
    rejections: list[dict] = []
    if reject_log_path.is_file():
        try:
            rejections = json.loads(reject_log_path.read_text(encoding="utf-8")).get("rejections") or []
        except Exception:
            rejections = []

    by_bait: list[dict] = []
    for j in junk_baits:
        kind = j.get("kind", "unknown")
        bait_id = f"{kind}_{j.get('start_block', 'x')}"
        # Attribute rejections + residual false files by suspected cause keywords
        related_rej = [r for r in rejections if _rejection_matches_bait(r, kind)]
        related_false = [
            c
            for c in false_files
            if _output_matches_bait_kind(c, kind)
        ]
        by_bait.append(
            {
                "bait_id": bait_id,
                "kind": kind,
                "start_block": j.get("start_block"),
                "blocks": j.get("blocks"),
                "rejected_before_write": len(related_rej),
                "false_outputs_written": len(related_false),
                "suspected_stage": (related_rej[0]["suspected_stage"] if related_rej else "emit/match"),
                "suspected_cause": (
                    related_rej[0]["reason"]
                    if related_rej
                    else "written_candidate_not_matched_to_ground_truth"
                ),
                "rejection_reasons": sorted({r["reason"] for r in related_rej}),
            }
        )

    max_false_file_rate = 0.25
    artifact_quality_ok = false_file_rate <= max_false_file_rate
    false_file_analysis = {
        "false_file_count": len(false_files),
        "candidate_count": len(candidates),
        "false_file_rate": false_file_rate,
        "max_false_file_rate": max_false_file_rate,
        "artifact_quality_ok": artifact_quality_ok,
        "match_threshold": match_threshold,
        "rejections_before_write": len(rejections),
        "rejection_log_present": reject_log_path.is_file(),
        "by_bait": by_bait,
        "unmatched_outputs": [
            {
                "name": c["name"],
                "bucket": c["bucket"],
                "size": c["size"],
                "sha256": c["sha256"],
                "source_blocks": c.get("source_blocks", []),
            }
            for c in false_files
        ],
        "policy": (
            "minimum_format_evidence_before_write + GT best-match attribution; "
            "physical block provenance wins for partial candidates"
        ),
    }

    explainability = {
        "recover_response_present": (out_dir / "recover_response.json").is_file()
        or any(out_dir.glob("*.json")),
        "corruption_manifest_present": (out_dir / "corruption_manifest.json").is_file(),
        "candidate_rejections_present": reject_log_path.is_file(),
        "triage_buckets_used": sorted({c["bucket"] for c in candidates}),
    }

    # Decision metrics from RecoverResponse
    triage = {
        "healthy_count": recover.healthy_count,
        "corrupted_count": recover.corrupted_count,
        "unrecoverable_count": recover.unrecoverable_count,
        "files_reported": len(recover.files),
    }

    triage_consistency_rate = (
        round(triage_consistent / triage_checked, 4) if triage_checked else None
    )

    known_limits = definition.get("known_limitations") or [
        "Single-tool run (Undeletion only); no PhotoRec peer comparison.",
        "Synthetic image; not a full drive corpus.",
        "Validator-pass / legal authenticity not claimed.",
    ]

    results = {
        "protocol_version": manifest.get("protocol_version", "0.1.0"),
        "case_id": case_id,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "undeletion_commit": _git_commit(),
        "image_sha256": actual_hash,
        "config": {
            "rules_only": rules_only,
            "include_unrecoverable": include_unrecoverable,
            "classifier": str(CLASSIFIER_PATH),
            "sequencer": str(SEQUENCER_PATH),
            "classifier_exists": Path(CLASSIFIER_PATH).is_file(),
            "sequencer_exists": Path(SEQUENCER_PATH).is_file(),
        },
        "peer_tools": [],  # reserved; no peer runs in this script
        "artifact_metrics": {
            "exact_match_rate": round(exact / n, 4),
            "similarity_pass_rate": round(similarity_ok / n, 4),
            "marker_hit_rate": round(marker_hits / n, 4),
            "output_file_count": len(candidates),
            "false_file_count": len(false_files),
            "false_file_rate": false_file_rate,
            "false_file_note": (
                "Outputs not best-matched to any ground-truth object above "
                f"similarity {match_threshold}; junk/noise may inflate this."
            ),
            "matched_output_count": len(matched_output_names),
        },
        "false_file_analysis": false_file_analysis,
        "decision_metrics": {
            "phase_violation_count": phase_violations,
            "triage": triage,
            "triage_consistency_rate": triage_consistency_rate,
            "triage_checked": triage_checked,
            "triage_consistent": triage_consistent,
            "stop_correctness_note": (
                "allow_stop GT files count as success when bucket is non-healthy or missing."
            ),
            "resurrect": {
                "attempted": resurrect.attempted if resurrect else 0,
                "resurrected": resurrect.resurrected if resurrect else 0,
                "still_broken": resurrect.still_broken if resurrect else 0,
            },
            "explainability": explainability,
            "manifest_completeness": {
                "path": str(out_dir / "corruption_manifest.json"),
                "present": (out_dir / "corruption_manifest.json").is_file(),
            },
            "candidate_rejections": {
                "count": len(rejections),
                "path": str(reject_log_path) if reject_log_path.is_file() else None,
            },
        },
        "per_file": per_file,
        "pipeline_health": {
            "recover_ok": True,
            "phase1_no_silent_repair": phase_violations == 0,
            "all_success_criteria_met": all(p["meets_success_criteria"] for p in per_file),
            "artifact_success_rate": round(
                sum(1 for p in per_file if p["artifact_success"]) / n, 4
            ),
            "artifact_quality_ok": artifact_quality_ok,
            "scan_complete": True,
        },
        "output_dir": str(out_dir),
        "known_limitations": known_limits,
    }

    output_results_dir = Path(results_dir) if results_dir is not None else case_dir / "results"
    output_results_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_json = output_results_dir / f"run_{stamp}.json"
    latest = output_results_dir / "latest.json"
    # Strip non-serializable if any
    text = json.dumps(results, indent=2) + "\n"
    out_json.write_text(text, encoding="utf-8")
    latest.write_text(text, encoding="utf-8")

    print(json.dumps({k: results[k] for k in ("case_id", "artifact_metrics", "decision_metrics", "pipeline_health", "per_file")}, indent=2))
    print(f"\nWrote {out_json}")
    print(f"Wrote {latest}")
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Run benchmark protocol on sealed case pack")
    parser.add_argument("--case", required=True, help="Case id under data/case_packs/")
    parser.add_argument("--rules-only", action="store_true", default=True, help="Phase 2 rules only (default)")
    parser.add_argument("--with-gguf", action="store_true", help="Allow GGUF if configured")
    parser.add_argument("--include-unrecoverable", action="store_true")
    parser.add_argument("--keep-output", action="store_true", help="Do not delete /tmp output (debug)")
    parser.add_argument(
        "--results-dir",
        default=None,
        help="Write run_*.json/latest.json here instead of data/case_packs/<case>/results (CI isolation)",
    )
    args = parser.parse_args()

    rules_only = not args.with_gguf
    results = run_case(
        args.case,
        rules_only=rules_only,
        include_unrecoverable=args.include_unrecoverable,
        results_dir=args.results_dir,
    )

    if not args.keep_output:
        # output_dir is under /tmp/undeletion_bench_*
        out = Path(results["output_dir"])
        if out.parent.name.startswith("undeletion_bench_"):
            shutil.rmtree(out.parent, ignore_errors=True)

    health = results["pipeline_health"]
    if not health["recover_ok"] or not health["phase1_no_silent_repair"]:
        return 2
    if not health["all_success_criteria_met"]:
        return 3
    if not health.get("artifact_quality_ok", False):
        return 4
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

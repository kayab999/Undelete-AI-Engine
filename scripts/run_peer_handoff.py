#!/usr/bin/env python3
"""
Peer handoff under BENCHMARK_PROTOCOL — carving baseline → reconstruction.

Does NOT claim superiority over PhotoRec.
Records peer candidate metrics + Undeletion decision metrics on sealed cases.

Usage:
  python3 scripts/run_peer_handoff.py --handoff peer-handoff-v1
  python3 scripts/run_peer_handoff.py --handoff peer-handoff-v1 --photorec /path/to/photorec_static
  python3 scripts/run_peer_handoff.py --handoff peer-handoff-v1 --skip-peer   # Undeletion only
  python3 scripts/run_peer_handoff.py --handoff peer-handoff-v1 --skip-undeletion  # peer only

Outputs:
  data/peer_handoff/<id>/results/handoff_latest.json
  data/peer_handoff/<id>/peer_manifest.json
  reports/peer_handoff_report.md
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

CASE_PACKS = ROOT / "data" / "case_packs"
HANDOFF_ROOT = ROOT / "data" / "peer_handoff"
REPORTS = ROOT / "reports"

# Default local static binary (not a CI dependency)
_DEFAULT_PHOTOREC_CANDIDATES = [
    ROOT / ".tools" / "testdisk-7.2" / "photorec_static",
    ROOT / ".tools" / "photorec",
    Path("/usr/bin/photorec"),
    Path("/usr/sbin/photorec"),
]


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
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, stderr=subprocess.DEVNULL, text=True
        ).strip()
        dirty = subprocess.call(
            ["git", "diff", "--quiet"], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        return f"{out}{'-dirty' if dirty else ''}"
    except Exception:
        return "unknown"


def _env_snapshot() -> dict[str, Any]:
    lock = ROOT / "requirements.lock"
    return {
        "date_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": _git_commit(),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
        "requirements_lock_sha256": _sha256_file(lock) if lock.is_file() else None,
        "env_knobs": {
            k: os.environ.get(k)
            for k in sorted(os.environ)
            if k.startswith("UNDELETE_") or k in ("LOG_LEVEL", "PYTHONPATH")
        },
    }


def resolve_photorec(explicit: str | None) -> Path | None:
    if explicit:
        p = Path(explicit)
        return p if p.is_file() and os.access(p, os.X_OK) else None
    env = os.environ.get("UNDELETE_PHOTOREC_BIN")
    if env:
        p = Path(env)
        if p.is_file() and os.access(p, os.X_OK):
            return p
    which = shutil.which("photorec")
    if which:
        return Path(which)
    for cand in _DEFAULT_PHOTOREC_CANDIDATES:
        if cand.is_file() and os.access(cand, os.X_OK):
            return cand
    return None


def photorec_version(bin_path: Path) -> str:
    try:
        out = subprocess.check_output(
            [str(bin_path), "/version"],
            stderr=subprocess.STDOUT,
            text=True,
            timeout=30,
        )
        for line in out.splitlines():
            if "PhotoRec" in line or line.strip().startswith("7."):
                return line.strip()
        return out.strip().splitlines()[0] if out.strip() else "unknown"
    except Exception as e:
        return f"unknown ({e})"


def run_photorec(bin_path: Path, image: Path, out_dir: Path) -> dict[str, Any]:
    """
    Non-interactive PhotoRec on a whole raw image (no partition table).

    Command pattern from cgsecurity scripted-run docs:
      photorec /d <out> /cmd <image> partition_none,options,mode_ext2,fileopt,everything,enable,search
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    recup_prefix = out_dir / "recup"
    cmd = [
        str(bin_path),
        "/log",
        "/d",
        str(recup_prefix),
        "/cmd",
        str(image),
        "partition_none,options,mode_ext2,fileopt,everything,enable,search",
    ]
    t0 = datetime.now(timezone.utc)
    proc = subprocess.run(
        cmd,
        cwd=str(out_dir),
        capture_output=True,
        text=True,
        timeout=600,
    )
    t1 = datetime.now(timezone.utc)
    candidates = _collect_photorec_files(out_dir)
    return {
        "command": cmd,
        "command_str": " ".join(cmd),
        "exit_code": proc.returncode,
        "wall_time_sec": round((t1 - t0).total_seconds(), 3),
        "stdout_tail": (proc.stdout or "")[-2000:],
        "stderr_tail": (proc.stderr or "")[-1000:],
        "candidates": candidates,
        "candidates_written": len(candidates),
        "peer_run_manual": False,
    }


def _collect_photorec_files(out_dir: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in sorted(out_dir.rglob("*")):
        if not path.is_file():
            continue
        if path.name in ("report.xml", "photorec.log") or path.suffix == ".log":
            continue
        if path.name.startswith("."):
            continue
        data = path.read_bytes()
        rows.append(
            {
                "bucket": "peer_candidate",
                "path": str(path),
                "name": path.name,
                "rel": str(path.relative_to(out_dir)),
                "size": len(data),
                "sha256": _sha256_bytes(data),
                "data": data,
            }
        )
    return rows


def _aligned_recovery_ratio(recovered: bytes, original: bytes, max_scan: int = 128) -> float:
    """
    Best zip-aligned coverage of original for partial carves (offset search).

    Carvers often emit a mid-stream or post-wipe window; strict offset-0 zip
    understates recovery. Not used as a superiority claim — honest partial credit.
    """
    if not original:
        return 1.0 if not recovered else 0.0
    if not recovered:
        return 0.0
    best = 0.0
    orig_n = len(original)
    # Align recovered start into original
    for off in range(0, min(orig_n, max_scan) + 1):
        matched = sum(1 for a, b in zip(recovered, original[off:]) if a == b)
        best = max(best, matched / orig_n)
    # Align original start into recovered
    for off in range(0, min(len(recovered), max_scan) + 1):
        matched = sum(1 for a, b in zip(recovered[off:], original) if a == b)
        best = max(best, matched / orig_n)
    return best


def score_peer_against_gt(
    case_id: str,
    candidates: list[dict[str, Any]],
) -> dict[str, Any]:
    """Artifact metrics only — PhotoRec has no Undeletion decision trail."""
    from scripts.run_benchmark_protocol import _best_match, _recovery_similarity
    from scripts.seal_case_pack import _build_content

    case_dir = CASE_PACKS / case_id
    ground_truth = json.loads((case_dir / "ground_truth.json").read_text(encoding="utf-8"))
    definition = json.loads((case_dir / "definition.json").read_text(encoding="utf-8"))
    specs = {x["file_id"]: x for x in definition["files"]}
    match_threshold = 0.35

    per_file: list[dict[str, Any]] = []
    exact = 0
    marker_hits = 0
    similarity_ok = 0
    matched_names: set[str] = set()

    for gt in ground_truth["files"]:
        spec = specs[gt["file_id"]]
        original = _build_content(spec)
        if _sha256_bytes(original) != gt["original_sha256"]:
            raise ValueError(f"GT content drift for {gt['file_id']}")
        best, sim_metrics = _best_match(
            original,
            candidates,
            gt.get("marker"),
            format_hint=gt.get("format"),
        )
        # Prefer marker-bearing candidates even if offset-0 zip is weak
        marker = gt.get("marker")
        marker_b = marker.encode("utf-8") if marker else None
        if marker_b:
            marker_cands = [c for c in candidates if marker_b in c["data"]]
            if marker_cands:
                # pick highest aligned coverage among marker hits
                ranked = sorted(
                    marker_cands,
                    key=lambda c: _aligned_recovery_ratio(c["data"], original),
                    reverse=True,
                )
                best = ranked[0]
                sim_metrics = _recovery_similarity(best["data"], original)

        sim_zip = float(sim_metrics["score"])
        sim_aligned = (
            _aligned_recovery_ratio(best["data"], original) if best else 0.0
        )
        # Peer primary score: max(zip, aligned) — fair to partial carves
        sim = max(sim_zip, sim_aligned)
        criteria = gt.get("success_criteria") or {}
        min_sim = float(criteria.get("min_byte_similarity", 0.90))
        marker_required = bool(criteria.get("marker_required", False))
        has_marker = bool(marker_b and best and marker_b in best["data"])
        is_exact = bool(best and best["sha256"] == gt["original_sha256"])
        if is_exact:
            exact += 1
        if has_marker:
            marker_hits += 1
        # Peer artifact bar: min_sim on aligned score; marker alone is partial credit
        meets = sim >= min_sim and (has_marker or not marker_required)
        decision_stress = bool(criteria.get("decision_stress", False))
        if meets:
            similarity_ok += 1
        # Map to GT if meaningful similarity OR audit marker present
        if best and (sim >= match_threshold or has_marker):
            matched_names.add(best["name"])
        per_file.append(
            {
                "file_id": gt["file_id"],
                "format": gt["format"],
                "exact_match": is_exact,
                "byte_similarity": round(sim, 4),
                "byte_similarity_zip0": round(sim_zip, 4),
                "byte_recovery_ratio_aligned": round(sim_aligned, 4),
                "similarity_detail": {k: round(v, 4) for k, v in sim_metrics.items()},
                "marker_found": has_marker,
                "meets_artifact_criteria": meets,
                "decision_stress_gt": decision_stress,
                "best_name": best["name"] if best else None,
                "best_size": best["size"] if best else None,
                "carver_expectation": spec.get("carver_expectation"),
            }
        )

    n = max(1, len(ground_truth["files"]))
    false_files = [c for c in candidates if c["name"] not in matched_names]
    false_file_rate = round(len(false_files) / max(1, len(candidates)), 4)

    return {
        "tool": "photorec",
        "artifact_metrics": {
            "exact_match_rate": round(exact / n, 4),
            "similarity_pass_rate": round(similarity_ok / n, 4),
            "marker_hit_rate": round(marker_hits / n, 4),
            "candidates_written": len(candidates),
            "candidates_mapped_to_gt": len(matched_names),
            "false_file_count": len(false_files),
            "false_file_rate": false_file_rate,
            "unmapped_output_count": len(false_files),
            "match_threshold": match_threshold,
            "match_policy": "sim>=threshold OR marker present; score=max(zip0,aligned)",
            "note": (
                "File count is NOT a headline metric. "
                "PhotoRec has no phase/triage decision trail equivalent to Undeletion. "
                "Aligned recovery ratio credits partial carves after header wipe."
            ),
        },
        "per_file": per_file,
        "candidate_inventory": [
            {"name": c["name"], "size": c["size"], "sha256": c["sha256"], "rel": c.get("rel")}
            for c in candidates
        ],
        "decision_metrics": {
            "available": False,
            "reason": "Peer carver produces candidates, not Undeletion-class decision stages.",
        },
    }


def run_undeletion_case(case_id: str) -> dict[str, Any]:
    from scripts.run_benchmark_protocol import run_case

    r = run_case(case_id, rules_only=True)
    # Drop ephemeral paths / keep serializable summary
    return {
        "tool": "undeletion",
        "case_id": r["case_id"],
        "timestamp_utc": r["timestamp_utc"],
        "image_sha256": r["image_sha256"],
        "undeletion_commit": r["undeletion_commit"],
        "config": r["config"],
        "artifact_metrics": r["artifact_metrics"],
        "false_file_analysis": {
            k: r["false_file_analysis"][k]
            for k in (
                "false_file_count",
                "candidate_count",
                "false_file_rate",
                "rejections_before_write",
                "rejection_log_present",
            )
            if k in r.get("false_file_analysis", {})
        },
        "decision_metrics": {
            "phase_violation_count": r["decision_metrics"]["phase_violation_count"],
            "triage_consistency_rate": r["decision_metrics"].get("triage_consistency_rate"),
            "triage": r["decision_metrics"].get("triage"),
            "explainability": r["decision_metrics"].get("explainability"),
            "manifest_completeness": {
                "present": r["decision_metrics"]
                .get("manifest_completeness", {})
                .get("present")
            },
            "candidate_rejections_count": r["decision_metrics"]
            .get("candidate_rejections", {})
            .get("count"),
        },
        "pipeline_health": r["pipeline_health"],
        "per_file": [
            {
                "file_id": p["file_id"],
                "format": p["format"],
                "byte_similarity": p["byte_similarity"],
                "marker_found": p["marker_found"],
                "meets_success_criteria": p["meets_success_criteria"],
                "best_bucket": p.get("best_bucket"),
                "best_name": p.get("best_name"),
                "triage_consistent": p.get("triage_consistent"),
            }
            for p in r["per_file"]
        ],
        "known_limitations": r.get("known_limitations"),
    }


def write_peer_manifest(handoff_dir: Path, bin_path: Path | None, version: str, cmd_template: str) -> dict:
    manifest = {
        "peer_tool": "photorec",
        "version": version,
        "binary_path": str(bin_path) if bin_path else None,
        "binary_present": bin_path is not None,
        "command_template": cmd_template,
        "filesystem_option": "partition_none + mode_ext2 (whole raw image, no FS table)",
        "file_types": "everything,enable",
        "output_policy": "default recup.* under peer run dir",
        "ci_dependency": False,
        "peer_run_manual": False,
        "host": {
            "os": platform.platform(),
            "python": platform.python_version(),
            "cpu_count": os.cpu_count(),
            "machine": platform.machine(),
        },
        "source_note": (
            "Local optional binary. Prefer UNDELETE_PHOTOREC_BIN or "
            ".tools/testdisk-7.2/photorec_static. Not installed by CI."
        ),
    }
    path = handoff_dir / "peer_manifest.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def write_report(handoff_id: str, definition: dict, env: dict, peer_manifest: dict, cases: list[dict]) -> Path:
    REPORTS.mkdir(parents=True, exist_ok=True)
    report = REPORTS / "peer_handoff_report.md"
    lines: list[str] = []
    lines.append("# Peer Handoff Report — carving → reconstruction\n\n")
    lines.append("**Status:** Protocol evidence (not a product marketing claim)\n\n")
    lines.append("## Metadata\n\n")
    lines.append("| Field | Value |\n| --- | --- |\n")
    lines.append(f"| handoff_id | `{handoff_id}` |\n")
    lines.append(f"| protocol_version | `{definition.get('protocol_version')}` |\n")
    lines.append(f"| date_utc | {env.get('date_utc')} |\n")
    lines.append(f"| git | `{env.get('git_commit')}` |\n")
    lines.append(f"| lock SHA256 | `{env.get('requirements_lock_sha256')}` |\n")
    lines.append(f"| host | {env.get('platform')} · CPU {env.get('cpu_count')} |\n")
    lines.append("| Undeletion mode | rules-only |\n")
    lines.append(
        f"| PhotoRec | `{peer_manifest.get('version')}` · present={peer_manifest.get('binary_present')} |\n"
    )
    if peer_manifest.get("binary_path"):
        lines.append(f"| PhotoRec binary | `{peer_manifest.get('binary_path')}` |\n")
    lines.append(f"| PhotoRec command template | `{peer_manifest.get('command_template')}` |\n")
    lines.append("\n## Purpose\n\n")
    lines.append(
        "Demonstrate **handoff**, not rivalry:\n\n"
        "```text\n"
        "carving baseline (locate/extract) → reconstruction decisions (classify/cluster/reassemble/triage)\n"
        "```\n\n"
        "Aligned with `docs/philosophy/WHEN_CARVING_ENDS.md` and `docs/validation/BENCHMARK_PROTOCOL.md`.\n\n"
        "**Forbidden:** general superiority claims, file-count headline metrics, "
        "“use Undeletion instead of PhotoRec.”\n\n"
    )

    for entry in cases:
        role = entry.get("role", "")
        case_id = entry["case_id"]
        lines.append(f"## Case: `{case_id}` ({role})\n\n")
        lines.append(f"**Purpose:** {entry.get('purpose', '')}\n\n")
        lines.append(f"**Image SHA-256:** `{entry.get('image_sha256', '')}`\n\n")

        peer = entry.get("photorec")
        und = entry.get("undeletion")

        if peer and not peer.get("skipped"):
            am = peer.get("score", {}).get("artifact_metrics", {})
            lines.append("### PhotoRec (peer candidates)\n\n")
            lines.append("| Metric | Value |\n| --- | ---: |\n")
            lines.append(f"| candidates_written | {am.get('candidates_written')} |\n")
            lines.append(f"| candidates_mapped_to_gt | {am.get('candidates_mapped_to_gt')} |\n")
            lines.append(f"| exact_match_rate | {am.get('exact_match_rate')} |\n")
            lines.append(f"| similarity_pass_rate | {am.get('similarity_pass_rate')} |\n")
            lines.append(f"| marker_hit_rate | {am.get('marker_hit_rate')} |\n")
            lines.append(f"| false_file_rate | {am.get('false_file_rate')} |\n")
            lines.append(f"| unmapped_output_count | {am.get('unmapped_output_count')} |\n")
            lines.append(
                "\nDecision metrics: **N/A** (carver produces candidates, not a phase-separated trail).\n\n"
            )
            lines.append("Per GT file (peer):\n\n")
            lines.append("| file_id | format | sim | marker | meets_artifact | best |\n")
            lines.append("| --- | --- | ---: | --- | --- | --- |\n")
            for p in peer.get("score", {}).get("per_file", []):
                lines.append(
                    f"| {p['file_id']} | {p['format']} | {p['byte_similarity']} | "
                    f"{p['marker_found']} | {p['meets_artifact_criteria']} | {p.get('best_name')} |\n"
                )
            lines.append("\n")
        else:
            lines.append(
                "### PhotoRec\n\n"
                f"**Skipped / unavailable:** {peer.get('reason') if peer else 'not run'}\n\n"
            )

        if und and not und.get("skipped"):
            am = und.get("artifact_metrics", {})
            dm = und.get("decision_metrics", {})
            ph = und.get("pipeline_health", {})
            lines.append("### Undeletion (reconstruction + decision trail)\n\n")
            lines.append("| Metric | Value |\n| --- | ---: |\n")
            lines.append(f"| exact_match_rate | {am.get('exact_match_rate')} |\n")
            lines.append(f"| similarity_pass_rate | {am.get('similarity_pass_rate')} |\n")
            lines.append(f"| marker_hit_rate | {am.get('marker_hit_rate')} |\n")
            lines.append(f"| false_file_rate | {am.get('false_file_rate')} |\n")
            lines.append(f"| output_file_count | {am.get('output_file_count')} |\n")
            lines.append(f"| phase_violation_count | **{dm.get('phase_violation_count')}** |\n")
            tcr = dm.get("triage_consistency_rate")
            tcr_s = "**N/A** (no expected_triage in case GT)" if tcr is None else f"**{tcr}**"
            lines.append(f"| triage_consistency_rate | {tcr_s} |\n")
            lines.append(
                f"| explainability.manifest | {dm.get('manifest_completeness', {}).get('present')} |\n"
            )
            lines.append(
                f"| candidate_rejections | {dm.get('candidate_rejections_count')} |\n"
            )
            lines.append(f"| all_success_criteria_met | {ph.get('all_success_criteria_met')} |\n")
            lines.append(f"| recover_ok | {ph.get('recover_ok')} |\n")
            lines.append("\nPer GT file (Undeletion):\n\n")
            lines.append("| file_id | format | sim | bucket | criteria | triage_ok |\n")
            lines.append("| --- | --- | ---: | --- | --- | --- |\n")
            for p in und.get("per_file", []):
                lines.append(
                    f"| {p['file_id']} | {p['format']} | {p['byte_similarity']} | "
                    f"{p.get('best_bucket')} | {p.get('meets_success_criteria')} | "
                    f"{p.get('triage_consistent')} |\n"
                )
            lines.append("\n")
        else:
            lines.append(
                f"### Undeletion\n\n**Skipped:** {und.get('reason') if und else 'not run'}\n\n"
            )

        # Narrative per role
        if role == "contiguous_baseline":
            lines.append(
                "### Reading (contiguous baseline)\n\n"
                "Classical carving remains an appropriate **first line** when enough structure "
                "exists for locate/extract. Undeletion is not required to “beat” the carver here; "
                "it still produces a **decision trail** (triage, manifests, phase separation).\n\n"
            )
        elif role == "handoff_stress":
            lines.append(
                "### Reading (handoff stress)\n\n"
                "This case stresses fragmentation, header corruption, and junk baits. "
                "Carving may still locate some clean signatures; reconstruction decisions "
                "(triage consistency, rejections, phase_violation_count=0) are the product-critical "
                "evidence for the **handoff stage**.\n\n"
            )

    lines.append("## Allowed narrative (only)\n\n")
    for c in definition.get("allowed_claims", []):
        lines.append(f"- {c}\n")
    lines.append("\n## Forbidden claims\n\n")
    for c in definition.get("forbidden_claims", []):
        lines.append(f"- ❌ {c}\n")
    lines.append("\n## Known limitations\n\n")
    for c in definition.get("known_limitations", []):
        lines.append(f"- {c}\n")
    lines.append(
        "\n## Handoff sentence (protocol-safe)\n\n"
        "> When file carving reaches its limits, Undeletion continues with an auditable "
        "reconstruction phase (`phase_violation_count = 0`, triage/manifests present).\n\n"
        "Not: “Undeletion is better than PhotoRec.”\n\n"
    )
    lines.append("## Artifacts\n\n")
    lines.append("| Path | Role |\n| --- | --- |\n")
    lines.append(
        f"| `data/peer_handoff/{handoff_id}/definition.json` | Handoff definition |\n"
    )
    lines.append(
        f"| `data/peer_handoff/{handoff_id}/peer_manifest.json` | Peer tool identity |\n"
    )
    lines.append(
        f"| `data/peer_handoff/{handoff_id}/results/handoff_latest.json` | Machine-readable |\n"
    )
    lines.append("| `reports/peer_handoff_report.md` | This report |\n")
    lines.append(
        "\n## Reproduction\n\n"
        "```bash\n"
        "export PYTHONPATH=$(pwd)\n"
        "# optional: export UNDELETE_PHOTOREC_BIN=/path/to/photorec_static\n"
        "python3 scripts/run_peer_handoff.py --handoff peer-handoff-v1\n"
        "```\n\n"
        "PhotoRec is **not** a CI dependency. Without a binary, peer metrics are skipped; "
        "Undeletion path still produces decision evidence.\n"
    )
    report.write_text("".join(lines), encoding="utf-8")
    return report


def run_handoff(
    handoff_id: str,
    *,
    photorec_bin: str | None,
    skip_peer: bool,
    skip_undeletion: bool,
    keep_tmp: bool,
) -> dict[str, Any]:
    handoff_dir = HANDOFF_ROOT / handoff_id
    def_path = handoff_dir / "definition.json"
    if not def_path.is_file():
        raise FileNotFoundError(f"Missing {def_path}")
    definition = json.loads(def_path.read_text(encoding="utf-8"))
    env = _env_snapshot()

    bin_path = None if skip_peer else resolve_photorec(photorec_bin)
    version = photorec_version(bin_path) if bin_path else "not_available"
    cmd_template = (
        "photorec /log /d <out>/recup /cmd <image> "
        "partition_none,options,mode_ext2,fileopt,everything,enable,search"
    )
    peer_manifest = write_peer_manifest(handoff_dir, bin_path, version, cmd_template)

    case_results: list[dict[str, Any]] = []
    for case_def in definition["cases"]:
        case_id = case_def["case_id"]
        case_dir = CASE_PACKS / case_id
        img = case_dir / "disk.img"
        manifest = json.loads((case_dir / "case_manifest.json").read_text(encoding="utf-8"))
        if not img.is_file():
            raise FileNotFoundError(f"Seal case first: {case_id}")
        image_sha = _sha256_file(img)
        if image_sha != manifest["image_sha256"]:
            raise ValueError(f"Image hash mismatch for {case_id}; re-seal")

        entry: dict[str, Any] = {
            "case_id": case_id,
            "role": case_def.get("role"),
            "purpose": case_def.get("purpose"),
            "image_sha256": image_sha,
            "carver_hypothesis": case_def.get("carver_hypothesis"),
        }

        # --- PhotoRec ---
        if skip_peer or bin_path is None:
            entry["photorec"] = {
                "skipped": True,
                "reason": "skip_peer flag" if skip_peer else "photorec binary not found",
            }
        else:
            print(f"=== PhotoRec on {case_id} ===", flush=True)
            tmp = Path(tempfile.mkdtemp(prefix=f"photorec_{case_id}_", dir="/tmp"))
            try:
                run_info = run_photorec(bin_path, img, tmp)
                score = score_peer_against_gt(case_id, run_info["candidates"])
                # Persist peer summary under handoff results
                peer_case_dir = handoff_dir / "results" / "by_case" / case_id
                peer_case_dir.mkdir(parents=True, exist_ok=True)
                summary = {
                    "case_id": case_id,
                    "command": run_info["command_str"],
                    "exit_code": run_info["exit_code"],
                    "wall_time_sec": run_info["wall_time_sec"],
                    "version": version,
                    "score": score,
                }
                # Drop raw data from score before write — score already inventory without data
                (peer_case_dir / "photorec_summary.json").write_text(
                    json.dumps(summary, indent=2) + "\n", encoding="utf-8"
                )
                (peer_case_dir / "command.txt").write_text(run_info["command_str"] + "\n")
                (peer_case_dir / "version.txt").write_text(version + "\n")
                entry["photorec"] = {
                    "skipped": False,
                    "command": run_info["command_str"],
                    "exit_code": run_info["exit_code"],
                    "wall_time_sec": run_info["wall_time_sec"],
                    "score": score,
                }
                print(
                    f"  candidates={score['artifact_metrics']['candidates_written']} "
                    f"mapped={score['artifact_metrics']['candidates_mapped_to_gt']} "
                    f"false_file_rate={score['artifact_metrics']['false_file_rate']}",
                    flush=True,
                )
            finally:
                if not keep_tmp:
                    shutil.rmtree(tmp, ignore_errors=True)

        # --- Undeletion ---
        if skip_undeletion:
            entry["undeletion"] = {"skipped": True, "reason": "skip_undeletion flag"}
        else:
            print(f"=== Undeletion protocol on {case_id} ===", flush=True)
            und = run_undeletion_case(case_id)
            peer_case_dir = handoff_dir / "results" / "by_case" / case_id
            peer_case_dir.mkdir(parents=True, exist_ok=True)
            (peer_case_dir / "undeletion_summary.json").write_text(
                json.dumps(und, indent=2) + "\n", encoding="utf-8"
            )
            entry["undeletion"] = und
            print(
                f"  phase_violations={und['decision_metrics']['phase_violation_count']} "
                f"triage_consistency={und['decision_metrics']['triage_consistency_rate']} "
                f"criteria={und['pipeline_health']['all_success_criteria_met']}",
                flush=True,
            )

        case_results.append(entry)

    # Aggregate quality gates
    gates = _quality_gates(case_results)
    payload = {
        "handoff_id": handoff_id,
        "protocol_version": definition.get("protocol_version"),
        "status": "closed" if gates.get("ok") else "incomplete",
        "environment": env,
        "peer_manifest": peer_manifest,
        "cases": case_results,
        "quality_gates": gates,
        "allowed_claims": definition.get("allowed_claims"),
        "forbidden_claims": definition.get("forbidden_claims"),
        "known_limitations": definition.get("known_limitations"),
        "narrative": {
            "handoff_sentence": (
                "When file carving reaches its limits, Undeletion continues with an "
                "auditable reconstruction phase."
            ),
            "not_claimed": [
                "Undeletion is better than PhotoRec in general",
                "Undeletion recovers more files in general",
            ],
        },
    }

    results_dir = handoff_dir / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    (results_dir / f"handoff_{stamp}.json").write_text(
        json.dumps(payload, indent=2) + "\n", encoding="utf-8"
    )
    (results_dir / "handoff_latest.json").write_text(
        json.dumps(payload, indent=2) + "\n", encoding="utf-8"
    )
    report = write_report(handoff_id, definition, env, peer_manifest, case_results)
    print(f"\nWrote {report}")
    print(f"Wrote {results_dir / 'handoff_latest.json'}")
    return payload


def _quality_gates(cases: list[dict]) -> dict[str, Any]:
    und_phase = []
    und_triage = []
    und_criteria = []
    und_recover = []
    peer_ran = 0
    for c in cases:
        und = c.get("undeletion") or {}
        if und.get("skipped"):
            continue
        dm = und.get("decision_metrics") or {}
        ph = und.get("pipeline_health") or {}
        und_phase.append(dm.get("phase_violation_count", 1))
        und_triage.append(dm.get("triage_consistency_rate"))
        und_criteria.append(bool(ph.get("all_success_criteria_met")))
        und_recover.append(bool(ph.get("recover_ok")))
        peer = c.get("photorec") or {}
        if not peer.get("skipped"):
            peer_ran += 1

    phase_ok = all(p == 0 for p in und_phase) if und_phase else False
    triage_ok = all(t == 1.0 for t in und_triage if t is not None) if und_triage else False
    criteria_ok = all(und_criteria) if und_criteria else False
    recover_ok = all(und_recover) if und_recover else False
    ok = phase_ok and triage_ok and criteria_ok and recover_ok and bool(und_phase)

    return {
        "ok": ok,
        "phase_violation_count_all_zero": phase_ok,
        "triage_consistency_rate_all_1": triage_ok,
        "all_success_criteria_met": criteria_ok,
        "recover_ok": recover_ok,
        "undeletion_cases_scored": len(und_phase),
        "peer_cases_scored": peer_ran,
        "note": "Peer binary optional; gates apply to Undeletion path. Peer presence strengthens evidence but is not a CI hard dependency.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Peer handoff under BENCHMARK_PROTOCOL")
    parser.add_argument("--handoff", default="peer-handoff-v1")
    parser.add_argument("--photorec", default=None, help="Path to photorec binary")
    parser.add_argument("--skip-peer", action="store_true")
    parser.add_argument("--skip-undeletion", action="store_true")
    parser.add_argument("--keep-tmp", action="store_true")
    args = parser.parse_args()

    payload = run_handoff(
        args.handoff,
        photorec_bin=args.photorec,
        skip_peer=args.skip_peer,
        skip_undeletion=args.skip_undeletion,
        keep_tmp=args.keep_tmp,
    )
    gates = payload["quality_gates"]
    if not gates.get("ok"):
        print("Quality gates failed:", json.dumps(gates, indent=2), file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

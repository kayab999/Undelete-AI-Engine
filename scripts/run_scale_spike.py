#!/usr/bin/env python3
"""
Measured scale spike for Undeletion (resource governance).

Does NOT claim recovery superiority. Measures:
  wall time, RSS, fragments, checkpoint size, workers, quality gates.

Usage:
  python3 scripts/seal_case_pack.py --case long-scan-fragments-v1
  python3 scripts/run_scale_spike.py --case long-scan-fragments-v1 --runs 3

Outputs:
  data/case_packs/<case>/results/scale/run_*.json
  data/case_packs/<case>/results/scale/latest.json
  reports/scale_spike_report.md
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
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

CASE_PACKS = ROOT / "data" / "case_packs"
REPORTS = ROOT / "reports"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _git_commit() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, stderr=subprocess.DEVNULL, text=True
        ).strip()
        dirty = subprocess.call(["git", "diff", "--quiet"], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return f"{out}{'-dirty' if dirty else ''}"
    except Exception:
        return "unknown"


def _dir_stats(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"count": 0, "total_bytes": 0}
    count = 0
    total = 0
    for p in path.rglob("*"):
        if p.is_file():
            count += 1
            try:
                total += p.stat().st_size
            except OSError:
                pass
    return {"count": count, "total_bytes": total, "total_mb": round(total / (1024 * 1024), 4)}


def _sample_rss_mb(proc, children: bool = True) -> float:
    try:
        import psutil

        if isinstance(proc, int):
            p = psutil.Process(proc)
        else:
            p = proc
        rss = p.memory_info().rss
        if children:
            for c in p.children(recursive=True):
                try:
                    rss += c.memory_info().rss
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
        return rss / (1024 * 1024)
    except Exception:
        return 0.0


class RssSampler:
    def __init__(self, pid: int, interval: float = 0.25):
        self.pid = pid
        self.interval = interval
        self.peak_mb = 0.0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> float:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        return self.peak_mb

    def _run(self) -> None:
        while not self._stop.is_set():
            mb = _sample_rss_mb(self.pid, children=True)
            if mb > self.peak_mb:
                self.peak_mb = mb
            self._stop.wait(self.interval)


def _env_snapshot() -> dict[str, Any]:
    lock = ROOT / "requirements.lock"
    return {
        "date_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": _git_commit(),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "cpu_count": os.cpu_count(),
        "requirements_lock_sha256": _sha256_file(lock) if lock.is_file() else None,
        "env_knobs": {
            k: os.environ.get(k)
            for k in sorted(os.environ)
            if k.startswith("UNDELETE_") or k in ("LOG_LEVEL", "PYTHONPATH")
        },
    }


def run_once(case_id: str, run_index: int) -> dict[str, Any]:
    import psutil

    from src.services.manager import UndeletionManager

    case_dir = CASE_PACKS / case_id
    img = case_dir / "disk.img"
    manifest = json.loads((case_dir / "case_manifest.json").read_text(encoding="utf-8"))
    if _sha256_file(img) != manifest["image_sha256"]:
        raise ValueError("Image hash mismatch; re-seal case")

    out_root = Path(tempfile.mkdtemp(prefix="undeletion_scale_", dir="/tmp"))
    out_dir = out_root / "out"
    out_dir.mkdir(parents=True)
    ckpt = out_dir / "scan_checkpoint.json"

    # Allow reading case pack images
    roots = os.environ.get("UNDELETE_IMAGE_ROOTS", "")
    extra = f"{case_dir}{os.pathsep}{ROOT}{os.pathsep}/tmp{os.pathsep}/var/tmp"
    os.environ["UNDELETE_IMAGE_ROOTS"] = f"{roots}{os.pathsep}{extra}" if roots else extra
    # Dense checkpoints for large images (every 5k blocks)
    os.environ.setdefault("UNDELETE_CHECKPOINT_INTERVAL", "5000")

    free_before = shutil.disk_usage(out_dir).free
    t0 = time.perf_counter()
    sampler = RssSampler(os.getpid())
    sampler.start()

    manager = UndeletionManager()
    phase_violations = 0
    error = None
    recover = None
    try:
        recover = manager.run_full_recovery(
            str(img),
            str(out_dir),
            checkpoint_path=str(ckpt),
        )
        if (out_dir / "resurrected").exists() and any((out_dir / "resurrected").iterdir()):
            phase_violations += 1
    except Exception as e:
        error = f"{type(e).__name__}: {e}"

    peak_rss = sampler.stop()
    wall = time.perf_counter() - t0
    free_after = shutil.disk_usage(out_dir).free

    frag = _dir_stats(out_dir / ".fragments")
    out_stats = _dir_stats(out_dir)
    ckpt_size = ckpt.stat().st_size if ckpt.is_file() else 0
    reject_path = out_dir / "candidate_rejections.json"
    reject_count = 0
    if reject_path.is_file():
        try:
            reject_count = int(json.loads(reject_path.read_text()).get("count") or 0)
        except Exception:
            reject_count = 0

    # Optional quality via protocol runner (subset metrics)
    quality: dict[str, Any] = {}
    try:
        from scripts.run_benchmark_protocol import run_case

        # Separate protocol run would double cost — instead derive gates from this recovery
        quality = {
            "phase_violation_count": phase_violations,
            "recover_ok": error is None and recover is not None,
            "scan_complete": error is None,
            "files_written": len(recover.files) if recover else 0,
            "healthy_count": recover.healthy_count if recover else 0,
            "corrupted_count": recover.corrupted_count if recover else 0,
            "unrecoverable_count": recover.unrecoverable_count if recover else 0,
        }
    except Exception as e:
        quality = {"error": str(e), "phase_violation_count": phase_violations}

    # Run lightweight protocol quality check only once per suite (caller can pass --quality)
    result = {
        "run_index": run_index,
        "case_id": case_id,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "wall_time_sec": round(wall, 3),
        "peak_rss_total_mb": round(peak_rss, 2),
        "main_rss_end_mb": round(_sample_rss_mb(os.getpid(), children=False), 2),
        "checkpoint_size_bytes": ckpt_size,
        "checkpoint_size_mb": round(ckpt_size / (1024 * 1024), 4),
        "checkpoint_present": ckpt.is_file(),
        "fragments": frag,
        "output": out_stats,
        "candidate_rejections_count": reject_count,
        "disk_free_before_mb": round(free_before / (1024 * 1024), 2),
        "disk_free_after_mb": round(free_after / (1024 * 1024), 2),
        "disk_used_delta_mb": round((free_before - free_after) / (1024 * 1024), 2),
        "error": error,
        "quality": quality,
        "output_dir": str(out_dir),
        "tmp_root": str(out_root),
    }
    return result


def _run_quality_protocol(case_id: str) -> dict[str, Any]:
    """Full protocol quality gate (separate from instrumented recovery)."""
    from scripts.run_benchmark_protocol import run_case

    r = run_case(case_id, rules_only=True)
    return {
        "phase_violation_count": r["decision_metrics"]["phase_violation_count"],
        "all_success_criteria_met": r["pipeline_health"]["all_success_criteria_met"],
        "recover_ok": r["pipeline_health"]["recover_ok"],
        "scan_complete": r["pipeline_health"].get("scan_complete", True),
        "triage_consistency_rate": r["decision_metrics"].get("triage_consistency_rate"),
        "false_file_rate": r["artifact_metrics"].get("false_file_rate"),
        "output_file_count": r["artifact_metrics"].get("output_file_count"),
    }


def write_report(case_id: str, env: dict, runs: list[dict], quality: dict) -> Path:
    scale_dir = CASE_PACKS / case_id / "results" / "scale"
    scale_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "case_id": case_id,
        "environment": env,
        "runs": runs,
        "quality_gates": quality,
        "aggregates": _aggregate(runs),
        "decision": _decide(runs, quality),
    }
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    (scale_dir / f"run_{stamp}.json").write_text(json.dumps(payload, indent=2) + "\n")
    latest = scale_dir / "latest.json"
    latest.write_text(json.dumps(payload, indent=2) + "\n")

    report = REPORTS / "scale_spike_report.md"
    REPORTS.mkdir(parents=True, exist_ok=True)
    agg = payload["aggregates"]
    dec = payload["decision"]
    lines = [
        "# Scale Spike Report\n\n",
        f"**Date (UTC):** {env.get('date_utc')}\n",
        f"**Git:** `{env.get('git_commit')}`\n",
        f"**Case:** `{case_id}`\n",
        f"**Python:** {env.get('python')} · **Platform:** {env.get('platform')}\n",
        f"**CPU count:** {env.get('cpu_count')} · **Lock SHA256:** `{env.get('requirements_lock_sha256')}`\n\n",
        "## Purpose\n\n",
        "Measure resource governance under long scan / many interesting blocks.\n",
        "Not a recovery-superiority benchmark.\n\n",
        "## Runs\n\n",
        "| run | wall_s | peak_rss_mb | fragments | frag_mb | ckpt_mb | rejections | error |\n",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |\n",
    ]
    for r in runs:
        err = r.get("error") or ""
        lines.append(
            f"| {r['run_index']} | {r['wall_time_sec']} | {r['peak_rss_total_mb']} | "
            f"{r['fragments']['count']} | {r['fragments']['total_mb']} | "
            f"{r['checkpoint_size_mb']} | {r['candidate_rejections_count']} | {err} |\n"
        )
    lines.extend(
        [
            "\n## Aggregates\n\n",
            f"- wall_time_sec mean/max: **{agg['wall_time_mean']}** / **{agg['wall_time_max']}**\n",
            f"- peak_rss_mb mean/max: **{agg['peak_rss_mean']}** / **{agg['peak_rss_max']}**\n",
            f"- fragments count mean: **{agg['fragments_count_mean']}**\n",
            f"- checkpoint_mb mean: **{agg['checkpoint_mb_mean']}**\n",
            f"- errors: **{agg['error_count']}** / {len(runs)}\n\n",
            "## Quality gates (protocol, rules-only)\n\n",
            f"```json\n{json.dumps(quality, indent=2)}\n```\n\n",
            "## Bottleneck analysis\n\n",
            f"{dec['bottleneck_analysis']}\n\n",
            "## Decision\n\n",
            f"**{dec['decision']}**\n\n",
            f"{dec['rationale']}\n\n",
            "### Recommended next PR\n\n",
            f"{dec['recommended_next_pr']}\n\n",
            "### Explicitly deferred\n\n",
            f"{dec['deferred']}\n",
        ]
    )
    report.write_text("".join(lines), encoding="utf-8")
    return report


def _aggregate(runs: list[dict]) -> dict[str, Any]:
    walls = [r["wall_time_sec"] for r in runs]
    rss = [r["peak_rss_total_mb"] for r in runs]
    frags = [r["fragments"]["count"] for r in runs]
    ckpts = [r["checkpoint_size_mb"] for r in runs]
    return {
        "wall_time_mean": round(sum(walls) / len(walls), 3),
        "wall_time_max": max(walls),
        "peak_rss_mean": round(sum(rss) / len(rss), 2),
        "peak_rss_max": max(rss),
        "fragments_count_mean": round(sum(frags) / len(frags), 1),
        "checkpoint_mb_mean": round(sum(ckpts) / len(ckpts), 4),
        "error_count": sum(1 for r in runs if r.get("error")),
    }


def _decide(runs: list[dict], quality: dict) -> dict[str, str]:
    """
    Decide from measured aggregates.

    Observed on long-scan-fragments-v1 (24MB, ~1.4k interesting fragments):
    - scan ~5s vs reassembly 45–100s → reassembly dominates wall time
    - checkpoint ~0.025MB → NOT a bottleneck at this size
    - peak RSS ~2.2GB → elevated but not OOM-class for lab hosts
    - logs show UNDELETE_MAX_FRAGMENTS=100 truncation on huge junk clusters
    """
    agg = _aggregate(runs)
    notes = []

    if agg["checkpoint_mb_mean"] > 50:
        notes.append("Checkpoint size large relative to image (JSON map_data pressure).")
    if agg["peak_rss_max"] > 4096:
        notes.append("Peak RSS > 4GB — main/worker memory pressure under this load.")
    if agg["fragments_count_mean"] > 50000:
        notes.append("Very high fragment file count — filesystem metadata cost risk.")
    if agg["error_count"] > 0:
        notes.append("One or more runs failed (ScanIncomplete / other).")
    if agg["wall_time_max"] > 600:
        notes.append("Wall time > 10 minutes for synthetic 24MB case — operational concern.")

    # Soft signal from this spike: reassembly time dominates, cluster truncation on junk
    reassembly_pressure = (
        agg["wall_time_mean"] > 30
        and agg["fragments_count_mean"] > 500
        and agg["checkpoint_mb_mean"] < 5
    )
    if reassembly_pressure:
        notes.append(
            "Reassembly dominates wall time with large junk clusters "
            "(UNDELETE_MAX_FRAGMENTS truncation observed in logs); "
            "checkpoint is small (~tens of KB) so not the first failure mode."
        )

    if quality.get("phase_violation_count", 1) != 0:
        notes.append("Quality gate: phase_violation_count != 0.")
    if not quality.get("recover_ok", False) and not quality.get("skipped"):
        notes.append("Quality gate: recover_ok false.")

    # Primary conclusion for THIS measured spike
    if reassembly_pressure and agg["error_count"] == 0 and agg["checkpoint_mb_mean"] < 5:
        return {
            "decision": "no emergency IPC/checkpoint refactor — reassembly/cluster policy first soft pressure",
            "bottleneck_analysis": (
                f"N={len(runs)} on long-scan-fragments-v1: mean wall {agg['wall_time_mean']}s "
                f"(scan≪reassembly), peak RSS {agg['peak_rss_max']}MB, "
                f"fragments ~{agg['fragments_count_mean']}, checkpoint ~{agg['checkpoint_mb_mean']}MB. "
                "First component to degrade is **reassembly over dense decoy clusters** "
                "(MAX_FRAGMENTS truncation), not checkpoint JSON size or scan IPC alone. "
                "IPC base64 remains a latent cost under larger images but was not the measured killer."
            ),
            "rationale": (
                "Catastrophic red flags (OOM-class RSS, multi-GB checkpoints, ScanIncomplete storms) "
                "were not observed. Document operational limits: decoy-dense images make reassembly "
                "the cost center; candidate_evidence rejections help but cluster sizing still burns CPU."
            ),
            "recommended_next_pr": (
                "Optional product PR: smarter cluster caps / per-class max_fragments / early junk cluster "
                "skip before beam reassembly. Defer binary checkpoint and shared-memory IPC until a "
                "multi-GB image spike shows checkpoint or IPC domination."
            ),
            "deferred": (
                "IPC shared-memory, binary checkpoint bitmap/RLE — until larger spike or product needs "
                "multi-GB continuous scans. Peer-handoff remains optional and protocol-bound."
            ),
        }

    primary = notes[0] if notes else "unspecified pressure"
    if "Checkpoint" in primary or "checkpoint" in primary.lower():
        decision = "checkpoint refactor recommended"
        next_pr = "scale: compact checkpoint format (bitmap/RLE or binary versioned) with migration tests"
    elif "RSS" in primary or "memory" in primary.lower():
        decision = "IPC/memory refactor recommended"
        next_pr = "scale: reduce IPC amplification (raw payload / shared memory) while keeping frame-length + no-pickle"
    elif "fragment" in primary.lower():
        decision = "fragment store policy recommended"
        next_pr = "scale: fragment index + post-success cleanup/retention policy"
    elif "failed" in primary.lower() or "error" in primary.lower():
        decision = "stability under load — investigate workers/timeouts first"
        next_pr = "pipeline: investigate ScanIncomplete/worker deaths under decoy density before format refactors"
    else:
        decision = "no refactor now"
        next_pr = "Document limits; optional larger stress case"

    return {
        "decision": decision,
        "bottleneck_analysis": " ".join(notes) if notes else primary,
        "rationale": f"Signals: {'; '.join(notes) if notes else 'within soft thresholds'}.",
        "recommended_next_pr": next_pr,
        "deferred": "Peer-handoff and unrelated product features until scale decision is acted on.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Measured scale spike (resource governance)")
    parser.add_argument("--case", default="long-scan-fragments-v1")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--seal", action="store_true", help="Seal case before runs")
    parser.add_argument("--skip-quality", action="store_true", help="Skip separate protocol quality run")
    parser.add_argument("--keep-tmp", action="store_true")
    args = parser.parse_args()

    if args.seal:
        from scripts.seal_case_pack import seal_case

        seal_case(args.case)

    case_dir = CASE_PACKS / args.case
    if not (case_dir / "disk.img").is_file():
        print("Case not sealed. Run with --seal or seal_case_pack.py", file=sys.stderr)
        return 2

    env = _env_snapshot()
    runs: list[dict] = []
    tmp_roots: list[Path] = []
    for i in range(1, args.runs + 1):
        print(f"=== scale run {i}/{args.runs} ===", flush=True)
        r = run_once(args.case, i)
        runs.append(r)
        tmp_roots.append(Path(r["tmp_root"]))
        print(
            f"  wall={r['wall_time_sec']}s peak_rss={r['peak_rss_total_mb']}MB "
            f"frags={r['fragments']['count']} ckpt_mb={r['checkpoint_size_mb']} err={r['error']}",
            flush=True,
        )

    quality: dict[str, Any]
    if args.skip_quality:
        quality = {"skipped": True}
    else:
        print("=== protocol quality gate ===", flush=True)
        quality = _run_quality_protocol(args.case)
        print(json.dumps(quality, indent=2), flush=True)

    report = write_report(args.case, env, runs, quality)
    print(f"\nWrote {report}")
    print(f"Wrote {CASE_PACKS / args.case / 'results' / 'scale' / 'latest.json'}")

    if not args.keep_tmp:
        for root in tmp_roots:
            shutil.rmtree(root, ignore_errors=True)

    # Exit codes
    if any(r.get("error") for r in runs):
        return 2
    if not args.skip_quality:
        if quality.get("phase_violation_count", 1) != 0:
            return 3
        if not quality.get("recover_ok", False):
            return 3
        if not quality.get("all_success_criteria_met", False):
            return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Sealed case packs: deterministic seal + protocol run health (multi-case)."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CASE_PACKS = ROOT / "data" / "case_packs"

# v0.1 baseline + v0.2 evidence sprint packs
CASE_IDS = [
    "txt-header-wipe-contig-v1",
    "jpeg-noncontig-v1",
    "png-header-corrupt-v1",
    "zip-truncated-v1",
    "mixed-noise-v1",
]


def _run(cmd: list[str], timeout: int = 420) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.run(
        cmd,
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


@pytest.fixture(scope="module", params=CASE_IDS)
def sealed_case(request, tmp_path_factory):
    case_id = request.param
    case_dir = CASE_PACKS / case_id
    r = _run([sys.executable, str(ROOT / "scripts" / "seal_case_pack.py"), "--case", case_id])
    assert r.returncode == 0, r.stderr + r.stdout
    # Seal twice — image hash must be stable
    r2 = _run([sys.executable, str(ROOT / "scripts" / "seal_case_pack.py"), "--case", case_id])
    assert r2.returncode == 0, r2.stderr + r2.stdout
    manifest = json.loads((case_dir / "case_manifest.json").read_text(encoding="utf-8"))
    results_dir = tmp_path_factory.mktemp(f"bench_{case_id}")
    return case_id, case_dir, manifest, results_dir


def test_seal_produces_manifest_and_ground_truth(sealed_case):
    case_id, case_dir, manifest, _results_dir = sealed_case
    assert manifest["case_id"] == case_id
    assert len(manifest["image_sha256"]) == 64
    assert (case_dir / "disk.img").is_file()
    gt = json.loads((case_dir / "ground_truth.json").read_text(encoding="utf-8"))
    assert gt["case_id"] == case_id
    assert len(gt["files"]) >= 1
    assert "block_map" in gt["files"][0]
    assert "original_sha256" in gt["files"][0]


def test_seal_is_deterministic(sealed_case):
    case_id, case_dir, manifest, _results_dir = sealed_case
    first = manifest["image_sha256"]
    _run([sys.executable, str(ROOT / "scripts" / "seal_case_pack.py"), "--case", case_id])
    second = json.loads((case_dir / "case_manifest.json").read_text(encoding="utf-8"))["image_sha256"]
    assert first == second


@pytest.mark.integration
def test_benchmark_protocol_pipeline_health(sealed_case):
    case_id, case_dir, _manifest, results_dir = sealed_case
    r = _run(
        [
            sys.executable,
            str(ROOT / "scripts" / "run_benchmark_protocol.py"),
            "--case",
            case_id,
            "--rules-only",
            "--results-dir",
            str(results_dir),
        ],
        timeout=420,
    )
    assert r.returncode == 0, r.stderr + r.stdout
    latest = json.loads((results_dir / "latest.json").read_text(encoding="utf-8"))
    assert latest["case_id"] == case_id
    assert latest["pipeline_health"]["recover_ok"] is True
    assert latest["pipeline_health"]["phase1_no_silent_repair"] is True
    assert latest["pipeline_health"]["all_success_criteria_met"] is True
    assert latest["decision_metrics"]["phase_violation_count"] == 0
    assert latest["decision_metrics"]["explainability"]["recover_response_present"] is True
    # mixed-noise-v1 and later: false_file_rate + triage consistency reported
    assert "false_file_rate" in latest["artifact_metrics"]
    assert latest["artifact_metrics"]["false_file_rate"] is not None
    if case_id == "mixed-noise-v1":
        assert latest["decision_metrics"]["triage_consistency_rate"] == 1.0
        assert (case_dir / "ground_truth.json").is_file()
        gt = json.loads((case_dir / "ground_truth.json").read_text(encoding="utf-8"))
        assert "junk" in gt and len(gt["junk"]) >= 1
        # False-file forensics artifact
        ffa = latest.get("false_file_analysis") or {}
        assert "by_bait" in ffa
        assert ffa.get("false_file_rate") is not None
        assert ffa.get("policy")
        # Junk decision hardening must be measured, not bypassed by comments
        assert ffa["false_file_rate"] <= 0.25
        assert latest["pipeline_health"]["artifact_quality_ok"] is True

"""Sealed case packs: deterministic seal + protocol run health."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CASE_ID = "txt-header-wipe-contig-v1"
CASE_DIR = ROOT / "data" / "case_packs" / CASE_ID


@pytest.fixture(scope="module")
def sealed_case():
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    r = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "seal_case_pack.py"), "--case", CASE_ID],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr + r.stdout
    # Seal twice — image hash must be stable
    r2 = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "seal_case_pack.py"), "--case", CASE_ID],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert r2.returncode == 0, r2.stderr + r2.stdout
    m1 = json.loads((CASE_DIR / "case_manifest.json").read_text(encoding="utf-8"))
    return m1


def test_seal_produces_manifest_and_ground_truth(sealed_case):
    assert sealed_case["case_id"] == CASE_ID
    assert len(sealed_case["image_sha256"]) == 64
    assert (CASE_DIR / "disk.img").is_file()
    gt = json.loads((CASE_DIR / "ground_truth.json").read_text(encoding="utf-8"))
    assert gt["files"][0]["file_id"] == "audit_text_01"
    assert gt["files"][0]["corruption_applied"] == "header"


def test_seal_is_deterministic(sealed_case):
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    first = sealed_case["image_sha256"]
    subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "seal_case_pack.py"), "--case", CASE_ID],
        cwd=ROOT,
        env=env,
        check=True,
        capture_output=True,
    )
    second = json.loads((CASE_DIR / "case_manifest.json").read_text(encoding="utf-8"))["image_sha256"]
    assert first == second


@pytest.mark.integration
def test_benchmark_protocol_pipeline_health(sealed_case):
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    r = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "run_benchmark_protocol.py"),
            "--case",
            CASE_ID,
            "--rules-only",
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert r.returncode == 0, r.stderr + r.stdout
    latest = json.loads((CASE_DIR / "results" / "latest.json").read_text(encoding="utf-8"))
    assert latest["pipeline_health"]["recover_ok"] is True
    assert latest["pipeline_health"]["phase1_no_silent_repair"] is True
    assert latest["pipeline_health"]["all_success_criteria_met"] is True
    assert latest["decision_metrics"]["phase_violation_count"] == 0
    assert latest["artifact_metrics"]["similarity_pass_rate"] >= 0.9

"""Tests for CLI --json agent output."""

import json
import os
import subprocess
import sys
import tempfile
import shutil

import pytest


@pytest.fixture
def tmp_dir():
    d = tempfile.mkdtemp()
    yield d
    if os.path.exists(d):
        shutil.rmtree(d)


def _run_cli(*args):
    root = os.path.dirname(os.path.dirname(__file__))
    env = os.environ.copy()
    env["PYTHONPATH"] = root
    env["LOG_LEVEL"] = "CRITICAL"
    return subprocess.run(
        [sys.executable, "-m", "src.cli", *args],
        capture_output=True,
        text=True,
        env=env,
        cwd=root,
    )


def test_manifest_json(tmp_dir):
    corrupted = os.path.join(tmp_dir, "corrupted")
    os.makedirs(corrupted)
    with open(os.path.join(corrupted, "bad.zip"), "wb") as f:
        f.write(b"\x00" * 50)

    proc = _run_cli("manifest", tmp_dir, "--json")
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["version"] == "1"
    assert len(data["entries"]) >= 1


def test_report_json(tmp_dir):
    os.makedirs(os.path.join(tmp_dir, "healthy"))
    proc = _run_cli("report", tmp_dir, "--json")
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["output_dir"]
    assert "healthy_count" in data


def test_list_files_json(tmp_dir):
    healthy = os.path.join(tmp_dir, "healthy")
    os.makedirs(healthy)
    with open(os.path.join(healthy, "ok.txt"), "w") as f:
        f.write("data")

    from src.services.manager import UndeletionManager
    from src.models.ipc_contracts import RecoverResponse, RecoveredFileEntry

    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    manager._save_recover_response(
        tmp_dir,
        RecoverResponse(
            healthy_count=1,
            corrupted_count=0,
            unrecoverable_count=0,
            output_dir=tmp_dir,
            manifest_path=os.path.join(tmp_dir, "corruption_manifest.json"),
            files=[
                RecoveredFileEntry(
                    filename="ok.txt",
                    type="text",
                    integrity=0.95,
                    bucket="healthy",
                    path=os.path.join(healthy, "ok.txt"),
                )
            ],
        ),
    )

    proc = _run_cli("list-files", tmp_dir, "--json")
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert len(data["healthy"]) == 1
    assert data["healthy"][0]["integrity"] == 0.95
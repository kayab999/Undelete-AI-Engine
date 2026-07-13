"""Tests for MCP recovery entry-point safety."""
import os
import tempfile
import shutil
from pathlib import Path
from unittest.mock import patch

import pytest

from src.mcp_server import recover_files, _scan_cache_dir, _scan_cache
from src.services.manager import UndeletionManager


@pytest.fixture
def tmp_dir():
    d = tempfile.mkdtemp()
    yield d
    if os.path.exists(d):
        shutil.rmtree(d)
    _scan_cache.clear()


def test_mcp_recovery_uses_full_recovery_path(tmp_dir):
    """recover_files must route through run_full_recovery (lock + forensic init)."""
    img = os.path.join(tmp_dir, "disk.img")
    with open(img, "wb") as f:
        f.write(b"\x00" * 4096)

    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    manager.output_dir = tmp_dir
    manager.active_groups = {"jpeg": [0]}
    _scan_cache[img] = manager

    from src.models.ipc_contracts import RecoverResponse

    empty = RecoverResponse(
        healthy_count=0,
        corrupted_count=0,
        unrecoverable_count=0,
        output_dir=tmp_dir,
        manifest_path=os.path.join(tmp_dir, "corruption_manifest.json"),
        files=[],
    )
    with patch.object(UndeletionManager, "run_full_recovery", return_value=empty) as mock_recovery:
        result = recover_files(img, tmp_dir, format="json")

    mock_recovery.assert_called_once()
    _, kwargs = mock_recovery.call_args
    assert kwargs.get("skip_scan") is True
    import json
    parsed = json.loads(result)
    assert parsed["healthy_count"] == 0


def test_mcp_skip_scan_false_when_output_dirs_differ(tmp_dir):
    """Cached scan in a different directory forces a full rescan."""
    img = os.path.join(tmp_dir, "disk.img")
    with open(img, "wb") as f:
        f.write(b"\x00" * 4096)

    scan_dir = _scan_cache_dir(img)
    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    manager.output_dir = scan_dir
    manager.active_groups = {"jpeg": [0]}
    _scan_cache[img] = manager

    other_out = os.path.join(tmp_dir, "other_output")
    os.makedirs(other_out, exist_ok=True)

    with patch.object(UndeletionManager, "run_full_recovery", return_value=[]) as mock_recovery:
        recover_files(img, other_out)

    _, kwargs = mock_recovery.call_args
    assert kwargs.get("skip_scan") is False


def test_run_full_recovery_writes_pid_during_scan(tmp_dir):
    """run_full_recovery must write the current PID to the lock file before scanning."""
    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    img = os.path.join(tmp_dir, "disk.img")
    with open(img, "wb") as f:
        f.write(b"\x00" * 2048)

    lock_path = Path(tmp_dir) / ".undeletion.lock"
    pid_recorded = {"value": False}

    def mock_run_scan(*_args, **_kwargs):
        with open(lock_path, "r") as lf:
            pid_recorded["value"] = f"PID: {os.getpid()}" in lf.read()

    manager.run_scan = mock_run_scan
    manager.run_reassembly = lambda *_a, **_k: []

    manager.run_full_recovery(img, tmp_dir)
    assert pid_recorded["value"] is True
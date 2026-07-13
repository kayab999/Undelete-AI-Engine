"""Tests for MCP Phase 2 tools and structured responses."""

import json
import os
import tempfile
import shutil

import pytest

from src.mcp_server import (
    recover_files,
    get_corruption_manifest,
    resurrect_batch,
    list_recovered_files,
    escalate_repair,
    _scan_cache,
    _check_mcp_auth,
)
from src.models.ipc_contracts import RecoverResponse
from src.services.manager import UndeletionManager
import src.mcp_server as mcp_mod


@pytest.fixture
def tmp_dir():
    d = tempfile.mkdtemp()
    yield d
    if os.path.exists(d):
        shutil.rmtree(d)
    _scan_cache.clear()


def test_mcp_auth_allow_when_token_unset(monkeypatch):
    monkeypatch.delenv("UNDELETE_MCP_TOKEN", raising=False)
    monkeypatch.setattr(mcp_mod, "MCP_REQUIRE_TOKEN", False)
    assert _check_mcp_auth(None) is None


def test_mcp_auth_require_token_fail_closed(monkeypatch):
    monkeypatch.delenv("UNDELETE_MCP_TOKEN", raising=False)
    monkeypatch.setattr(mcp_mod, "MCP_REQUIRE_TOKEN", True)
    err = _check_mcp_auth(None)
    assert err is not None
    assert "token required" in err.lower() or "UNDELETE_MCP_TOKEN" in err


def test_mcp_auth_token_mismatch(monkeypatch):
    monkeypatch.setenv("UNDELETE_MCP_TOKEN", "secret")
    monkeypatch.setattr(mcp_mod, "MCP_REQUIRE_TOKEN", False)
    assert _check_mcp_auth("wrong") is not None
    assert _check_mcp_auth("secret") is None


def test_recover_files_returns_json(tmp_dir):
    img = os.path.join(tmp_dir, "disk.img")
    with open(img, "wb") as f:
        f.write(b"\x00" * 4096)

    response = RecoverResponse(
        healthy_count=1,
        corrupted_count=1,
        unrecoverable_count=0,
        output_dir=tmp_dir,
        manifest_path=os.path.join(tmp_dir, "corruption_manifest.json"),
        files=[],
    )
    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    _scan_cache[img] = manager

    from unittest.mock import patch
    with patch.object(UndeletionManager, "run_full_recovery", return_value=response):
        result = recover_files(img, tmp_dir, format="json")

    parsed = json.loads(result)
    assert parsed["healthy_count"] == 1
    assert parsed["corrupted_count"] == 1


def test_get_corruption_manifest_json(tmp_dir):
    corrupted = os.path.join(tmp_dir, "corrupted")
    os.makedirs(corrupted)
    with open(os.path.join(corrupted, "bad.png"), "wb") as f:
        f.write(b"\x00" * 100)

    result = get_corruption_manifest(tmp_dir)
    parsed = json.loads(result)
    assert parsed["version"] == "1"
    assert len(parsed["entries"]) >= 1


def test_resurrect_batch_rules_only(tmp_dir):
    corrupted = os.path.join(tmp_dir, "corrupted")
    os.makedirs(corrupted)
    path = os.path.join(corrupted, "bad.jpg")
    with open(path, "wb") as f:
        f.write(b"\x00" * 3 + b"\xff" * 200)

    from unittest.mock import MagicMock, patch
    mock_validator = MagicMock()
    mock_validator.validate.side_effect = [0.4, 0.5, 0.9, 0.9]
    with patch("src.services.manager.get_validator", return_value=mock_validator):
        result = resurrect_batch(tmp_dir, rules_only=True)

    parsed = json.loads(result)
    assert parsed["attempted"] == 1
    assert parsed["resurrected"] == 1


def test_list_recovered_files(tmp_dir):
    for bucket in ("healthy", "corrupted"):
        os.makedirs(os.path.join(tmp_dir, bucket))
        with open(os.path.join(tmp_dir, bucket, f"f_{bucket}.txt"), "w") as f:
            f.write("x")

    result = list_recovered_files(tmp_dir)
    parsed = json.loads(result)
    assert len(parsed["healthy"]) == 1
    assert len(parsed["corrupted"]) == 1


def test_escalate_repair_disabled_by_default(tmp_dir):
    path = os.path.join(tmp_dir, "f.jpg")
    with open(path, "wb") as f:
        f.write(b"\x00" * 50)
    result = escalate_repair(path, "jpeg", "fake-key")
    parsed = json.loads(result)
    assert parsed["success"] is False
    assert "disabled" in parsed["message"].lower()
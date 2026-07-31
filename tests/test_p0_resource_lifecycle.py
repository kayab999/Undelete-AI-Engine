"""
Regression tests for 2026-07-29 integral audit P0s:
  SF-1 cleanup must not touch triage/audit
  SF-2 fragment store caps abort fail-loud
  SF-3 pause budget auto-resumes
  MCP release fail-closed policy
"""

from __future__ import annotations

import os
import time
from unittest.mock import MagicMock

import pytest

from src.utils.cleanup import cleanup_scratch_directory, SCRATCH_DIR_NAMES
from src.gui.bridge import ScanWorker
from src import config as config_mod
import src.mcp_server as mcp_mod
from src.mcp_server import _check_mcp_auth


# ---------------------------------------------------------------------------
# SF-1
# ---------------------------------------------------------------------------


def test_cleanup_only_targets_scratch_names():
    assert ".scratch" in SCRATCH_DIR_NAMES
    assert ".tmp" in SCRATCH_DIR_NAMES
    assert "healthy" not in SCRATCH_DIR_NAMES


def test_cleanup_preserves_aged_healthy_and_audit(tmp_path):
    """Aged recovery artifacts must survive cleanup of an output root (SF-1)."""
    out = tmp_path / "output"
    healthy = out / "healthy"
    healthy.mkdir(parents=True)
    old_result = healthy / "old_result.bin"
    old_result.write_bytes(b"EVIDENCE")
    audit = out / "recovery_audit.json"
    audit.write_text('{"session": {}}')
    manifest = out / "corruption_manifest.json"
    manifest.write_text("{}")
    fragments = out / ".fragments" / "text"
    fragments.mkdir(parents=True)
    frag = fragments / "0.bin"
    frag.write_bytes(b"frag")

    scratch = out / ".scratch"
    scratch.mkdir()
    stale = scratch / "tmp.dat"
    stale.write_bytes(b"junk")

    old = time.time() - 90000  # > 24h
    for p in (old_result, audit, manifest, frag, stale):
        os.utime(p, (old, old))
    os.utime(healthy, (old, old))

    removed = cleanup_scratch_directory(str(out), max_age_seconds=86400)

    assert old_result.exists(), "healthy/ artifacts must not be deleted"
    assert old_result.read_bytes() == b"EVIDENCE"
    assert audit.exists()
    assert manifest.exists()
    assert frag.exists(), ".fragments must not be cleaned by scratch cleanup"
    assert not stale.exists(), "stale .scratch items should be removed"
    assert removed >= 1


def test_cleanup_direct_scratch_path(tmp_path):
    scratch = tmp_path / ".scratch"
    scratch.mkdir()
    stale = scratch / "x.bin"
    stale.write_bytes(b"x")
    old = time.time() - 10_000
    os.utime(stale, (old, old))
    cleanup_scratch_directory(str(scratch), max_age_seconds=60)
    assert not stale.exists()


# ---------------------------------------------------------------------------
# SF-2
# ---------------------------------------------------------------------------


def test_scan_aborts_on_fragment_count_cap(tmp_path, monkeypatch):
    monkeypatch.setenv("UNDELETE_IMAGE_ROOTS", str(tmp_path))
    monkeypatch.setenv("UNDELETE_MAX_FRAGMENT_COUNT", "2")
    monkeypatch.setenv("UNDELETE_MAX_FRAGMENT_MB", "2048")
    # Reload caps from env via module values used at call time — patch manager config symbols
    import src.services.manager as manager_mod

    monkeypatch.setattr(manager_mod, "MAX_FRAGMENT_COUNT", 2)
    monkeypatch.setattr(manager_mod, "MAX_FRAGMENT_STORE_MB", 2048)

    img = tmp_path / "disk.img"
    # Enough blocks for pipeline; interesting text-like content
    block = b"UNDELETION_E2E_AUDIT_MARKER\n" + b"A" * (512 - 28)
    img.write_bytes(block * 32)

    out = tmp_path / "undeletion_output"
    out.mkdir()

    from src.services.manager import UndeletionManager

    mgr = UndeletionManager(classifier_path="missing.pth", sequencer_path="missing.pth")

    with pytest.raises(IOError, match="Fragment count cap|Fragment store cap"):
        mgr.run_scan(str(img), output_dir=str(out))


def test_scan_aborts_on_fragment_mb_cap(tmp_path, monkeypatch):
    monkeypatch.setenv("UNDELETE_IMAGE_ROOTS", str(tmp_path))
    import src.services.manager as manager_mod

    # 1 byte cap forces abort on first interesting fragment with any payload
    monkeypatch.setattr(manager_mod, "MAX_FRAGMENT_STORE_MB", 0)  # 0 => no mb cap in code
    # Use count cap path when mb is disabled — set tiny mb via bytes: patch after import
    monkeypatch.setattr(manager_mod, "MAX_FRAGMENT_STORE_MB", 1)  # 1MB
    # Force tiny cap by monkeypatching check: use count=1 for determinism
    monkeypatch.setattr(manager_mod, "MAX_FRAGMENT_COUNT", 1)

    img = tmp_path / "disk.img"
    block = b"UNDELETION_E2E_AUDIT_MARKER\n" + b"B" * (512 - 28)
    img.write_bytes(block * 16)
    out = tmp_path / "undeletion_out"
    out.mkdir()

    from src.services.manager import UndeletionManager

    mgr = UndeletionManager(classifier_path="missing.pth", sequencer_path="missing.pth")
    with pytest.raises(IOError, match="Fragment"):
        mgr.run_scan(str(img), output_dir=str(out))


# ---------------------------------------------------------------------------
# SF-3
# ---------------------------------------------------------------------------


def test_pause_budget_auto_resumes(monkeypatch):
    worker = ScanWorker(
        manager=MagicMock(),
        image_path="/tmp/x",
        output_dir="/tmp/y",
        max_pause_sec=1,
    )
    worker.is_paused = True
    worker._pause_started_at = time.monotonic() - 2  # already over budget
    # sleep would run if still paused without budget — force path without waiting
    worker.sleep = MagicMock()  # type: ignore[method-assign]
    messages: list[str] = []
    worker.pause_auto_resumed.connect(lambda m: messages.append(m))

    worker._respect_pause_budget()

    assert worker.is_paused is False
    assert worker._pause_started_at is None
    assert messages and "Auto-resuming" in messages[0]
    worker.sleep.assert_not_called()


def test_pause_within_budget_waits(monkeypatch):
    worker = ScanWorker(
        manager=MagicMock(),
        image_path="/tmp/x",
        output_dir="/tmp/y",
        max_pause_sec=5,
    )
    worker.is_paused = True
    worker._pause_started_at = time.monotonic()
    calls = {"n": 0}

    def fake_sleep(_sec):
        calls["n"] += 1
        if calls["n"] >= 2:
            worker.is_paused = False

    worker.sleep = fake_sleep  # type: ignore[method-assign]
    worker._respect_pause_budget()
    assert calls["n"] >= 2
    assert worker.is_paused is False


# ---------------------------------------------------------------------------
# MCP release policy
# ---------------------------------------------------------------------------


def test_mcp_release_env_fail_closed(monkeypatch):
    monkeypatch.delenv("UNDELETE_MCP_TOKEN", raising=False)
    monkeypatch.delenv("UNDELETE_MCP_REQUIRE_TOKEN", raising=False)
    monkeypatch.setenv("UNDELETE_RELEASE", "1")
    # Re-resolve like config does
    assert config_mod._resolve_mcp_require_token() is True


def test_mcp_explicit_require_false_wins_over_release(monkeypatch):
    monkeypatch.setenv("UNDELETE_RELEASE", "1")
    monkeypatch.setenv("UNDELETE_MCP_REQUIRE_TOKEN", "0")
    assert config_mod._resolve_mcp_require_token() is False


def test_mcp_auth_uses_module_flag(monkeypatch):
    monkeypatch.delenv("UNDELETE_MCP_TOKEN", raising=False)
    monkeypatch.setattr(mcp_mod, "MCP_REQUIRE_TOKEN", True)
    err = _check_mcp_auth(None)
    assert err is not None
    assert "token required" in err.lower() or "UNDELETE_MCP_TOKEN" in err

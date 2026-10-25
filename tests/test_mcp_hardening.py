"""MCP auth/rate-limit and engine-owned cache-dir hardening."""

from __future__ import annotations

import tempfile

import src.mcp_server as mcp_mod
from src.mcp_server import _is_engine_owned_scan_dir


def test_valid_token_is_not_locked_out_by_bad_attempts(monkeypatch):
    monkeypatch.setenv("UNDELETE_MCP_TOKEN", "correct-token")
    monkeypatch.setattr(mcp_mod, "MCP_REQUIRE_TOKEN", True)
    mcp_mod._AUTH_FAILURES.clear()

    for _ in range(mcp_mod._AUTH_MAX_FAILURES):
        assert mcp_mod._check_mcp_auth("wrong") is not None

    assert mcp_mod._check_mcp_auth("correct-token") is None
    mcp_mod._AUTH_FAILURES.clear()


def test_foreign_or_prefix_lookalike_dirs_are_not_owned(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))

    evil_prefix = tmp_path / "undeletion_scan_not-a-digest"
    evil_prefix.mkdir()
    assert _is_engine_owned_scan_dir(str(evil_prefix)) is False

    valid = tmp_path / "undeletion_scan_0123456789abcdef"
    valid.mkdir()
    assert _is_engine_owned_scan_dir(str(valid)) is True

    target = tmp_path / "operator-data"
    target.mkdir()
    link = tmp_path / "undeletion_scan_0123456789abcdee"
    link.symlink_to(target, target_is_directory=True)
    assert _is_engine_owned_scan_dir(str(link)) is False

    nested = valid / "nested"
    nested.mkdir()
    assert _is_engine_owned_scan_dir(str(nested)) is False


def test_clear_scan_cache_never_deletes_operator_output(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.delenv("UNDELETE_MCP_TOKEN", raising=False)
    monkeypatch.setattr(mcp_mod, "MCP_REQUIRE_TOKEN", False)

    operator = tmp_path / "operator-output"
    operator.mkdir()
    keep = operator / "evidence.bin"
    keep.write_bytes(b"keep")

    key = "/tmp/not-engine-owned.img"
    mcp_mod._scan_cache[key] = object()
    mcp_mod._scan_cache_dirs[key] = str(operator)
    try:
        mcp_mod.clear_scan_cache()
    finally:
        mcp_mod._scan_cache.clear()
        mcp_mod._scan_cache_dirs.clear()

    assert keep.read_bytes() == b"keep"

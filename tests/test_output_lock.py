"""Unified output lock — concurrency, stale recovery, release on success/error."""

from __future__ import annotations

import multiprocessing as mp
import os

import pytest

from src.utils.output_lock import (
    OutputLockedError,
    acquire_output_lock,
    holding_output_lock,
    lock_path_for,
    parse_lock_metadata,
)
from src.services.manager import UndeletionManager


def test_parse_legacy_and_json_metadata():
    pid, op = parse_lock_metadata("PID: 4242\n")
    assert pid == 4242
    pid2, op2 = parse_lock_metadata('{"pid": 7, "operation": "scan"}\n')
    assert pid2 == 7 and op2 == "scan"


def test_lock_released_after_success(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    with holding_output_lock(out, "scan") as lock:
        assert lock.path.exists()
        assert lock_path_for(out).exists()
    assert not lock_path_for(out).exists()


def test_lock_released_after_exception(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(RuntimeError, match="boom"):
        with holding_output_lock(out, "scan"):
            assert lock_path_for(out).exists()
            raise RuntimeError("boom")
    assert not lock_path_for(out).exists()


def test_stale_lock_dead_pid_recovered(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    lock = lock_path_for(out)
    lock.write_text("PID: 999999\n")  # almost certainly dead
    with holding_output_lock(out, "scan"):
        meta_pid = parse_lock_metadata(lock.read_text())[0]
        assert meta_pid == os.getpid()
    assert not lock.exists()


def test_live_pid_not_stolen(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    held = acquire_output_lock(out, "full_recovery")
    try:
        with pytest.raises(OutputLockedError) as ei:
            acquire_output_lock(out, "scan")
        assert "locked" in str(ei.value).lower()
        assert str(os.getpid()) in str(ei.value) or ei.value.holder_pid == str(os.getpid())
    finally:
        held.release()
    assert not lock_path_for(out).exists()


def _child_hold_lock(path: str, ready: mp.Queue, release: mp.Queue):
    lock = acquire_output_lock(path, "scan")
    ready.put(os.getpid())
    release.get()  # wait parent
    lock.release()


def test_concurrent_second_process_blocked(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    ctx = mp.get_context("spawn")
    ready = ctx.Queue()
    release = ctx.Queue()
    child = ctx.Process(target=_child_hold_lock, args=(str(out), ready, release))
    child.start()
    holder_pid = ready.get(timeout=10)
    try:
        with pytest.raises(OutputLockedError) as ei:
            acquire_output_lock(out, "scan")
        assert str(holder_pid) in str(ei.value) or ei.value.holder_pid == str(holder_pid)
    finally:
        release.put(1)
        child.join(timeout=10)
        if child.is_alive():
            child.terminate()


def test_run_scan_acquires_and_releases_lock(tmp_path, monkeypatch):
    monkeypatch.setenv("UNDELETE_IMAGE_ROOTS", str(tmp_path))
    img = tmp_path / "disk.img"
    block = b"UNDELETION_E2E_AUDIT_MARKER\n" + b"A" * (512 - 28)
    img.write_bytes(block * 4)
    out = tmp_path / "undeletion_output"
    out.mkdir()
    mgr = UndeletionManager(classifier_path="missing.pth", sequencer_path="missing.pth")
    mgr.run_scan(str(img), output_dir=str(out))
    assert not lock_path_for(out).exists()


def test_run_scan_blocked_when_lock_held(tmp_path, monkeypatch):
    monkeypatch.setenv("UNDELETE_IMAGE_ROOTS", str(tmp_path))
    img = tmp_path / "disk.img"
    img.write_bytes(b"\x00" * 512)
    out = tmp_path / "undeletion_output"
    out.mkdir()
    held = acquire_output_lock(out, "other")
    mgr = UndeletionManager(classifier_path="missing.pth", sequencer_path="missing.pth")
    try:
        with pytest.raises(OutputLockedError):
            mgr.run_scan(str(img), output_dir=str(out))
    finally:
        held.release()

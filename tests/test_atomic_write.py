"""Atomic write helper — integrity under failure."""

from __future__ import annotations

import os
from unittest.mock import patch

import pytest

from src.utils.io_atomic import write_atomic, write_text_atomic


def test_write_atomic_creates_exact_content(tmp_path):
    dest = tmp_path / "healthy" / "file.bin"
    write_atomic(dest, b"EVIDENCE-BYTES")
    assert dest.read_bytes() == b"EVIDENCE-BYTES"
    # no leftover temps
    leftovers = list(dest.parent.glob(".file.bin.*.tmp"))
    assert leftovers == []


def test_write_text_atomic(tmp_path):
    dest = tmp_path / "recover_response.json"
    write_text_atomic(dest, '{"ok": true}')
    assert dest.read_text() == '{"ok": true}'


def test_failed_replace_preserves_prior_and_cleans_temp(tmp_path):
    dest = tmp_path / "prior.bin"
    dest.write_bytes(b"ORIGINAL")

    def boom(src, dst):
        raise OSError("simulated replace failure")

    with patch("src.utils.io_atomic.os.replace", side_effect=boom):
        with pytest.raises(OSError, match="simulated"):
            write_atomic(dest, b"NEW-DATA")

    assert dest.read_bytes() == b"ORIGINAL"
    leftovers = list(tmp_path.glob(".prior.bin.*.tmp"))
    assert leftovers == []


def test_failed_write_does_not_create_dest(tmp_path):
    dest = tmp_path / "never.bin"

    class BoomFile:
        def write(self, data):
            raise OSError("disk full")

        def flush(self):
            pass

        def fileno(self):
            return 0

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_fdopen(fd, mode="r", *a, **k):
        os.close(fd)
        return BoomFile()

    with patch("src.utils.io_atomic.os.fdopen", side_effect=fake_fdopen):
        with pytest.raises(OSError, match="disk full"):
            write_atomic(dest, b"x" * 10)

    assert not dest.exists()
    assert list(tmp_path.glob(".never.bin.*.tmp")) == []

"""
Atomic file writes for forensic artifacts.

Pattern: write temp in the same directory → fsync → os.replace so a crash
never leaves a truncated destination that looks valid.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path


def write_atomic(path: str | Path, data: bytes, *, fsync: bool = True) -> None:
    """
    Atomically replace ``path`` with ``data``.

    Side effects: creates parent dirs; may leave no destination file if replace fails
    after temp cleanup (pre-existing destination remains intact until successful replace).
    """
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)

    fd, tmp_name = tempfile.mkstemp(
        dir=str(dest.parent),
        prefix=f".{dest.name}.",
        suffix=".tmp",
    )
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            if fsync:
                os.fsync(handle.fileno())
        os.replace(tmp_name, dest)
        if fsync:
            # Persist the rename itself, not just the file contents.
            try:
                dir_fd = os.open(dest.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
            except OSError:
                dir_fd = None
            if dir_fd is not None:
                try:
                    os.fsync(dir_fd)
                finally:
                    os.close(dir_fd)
    except Exception:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass
        raise


def write_text_atomic(
    path: str | Path,
    text: str,
    *,
    encoding: str = "utf-8",
    fsync: bool = True,
) -> None:
    """Atomically write text (UTF-8 by default)."""
    write_atomic(path, text.encode(encoding), fsync=fsync)

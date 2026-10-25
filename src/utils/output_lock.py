"""
Unified advisory lock for an Undeletion output directory.

Any writer (scan, reassembly, full recovery, resurrect, MCP) must hold this
lock while mutating output_dir contents. Advisory flock/portalocker is tied
to the process FD and released on crash; the lock file path is cleaned on
normal exit. Stale lock files (dead PID) are recovered with finite retries.
"""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional

from src.utils.logger import logger
from src.version import __version__ as _SRC_VERSION

try:
    import portalocker

    HAS_PORTALOCKER = True
except ImportError:
    import fcntl

    HAS_PORTALOCKER = False

LOCK_FILENAME = ".undeletion.lock"
DEFAULT_MAX_STALE_RETRIES = 3


class OutputLockedError(RuntimeError):
    """Raised when another live process holds the output directory lock."""

    def __init__(
        self,
        output_dir: str | Path,
        *,
        pid: str | int = "unknown",
        operation: str = "unknown",
    ):
        self.output_dir = str(output_dir)
        self.holder_pid = str(pid)
        self.holder_operation = operation
        super().__init__(
            f"Output directory is locked by PID {self.holder_pid} "
            f"running '{self.holder_operation}'. "
            f"Another Undeletion operation is already writing to {self.output_dir}."
        )


@dataclass
class LockMetadata:
    pid: int
    operation: str
    started_at: str
    version: str = _SRC_VERSION

    def to_json(self) -> str:
        return json.dumps(
            {
                "pid": self.pid,
                "operation": self.operation,
                "started_at": self.started_at,
                "version": self.version,
            },
            indent=2,
        ) + "\n"

    # Legacy line also written for older readers/tests
    def to_legacy_line(self) -> str:
        return f"PID: {self.pid}\n"


def lock_path_for(output_dir: str | Path) -> Path:
    return Path(output_dir) / LOCK_FILENAME


def parse_lock_metadata(content: str) -> tuple[Optional[int], str]:
    """Parse lock file body → (pid or None, operation)."""
    text = (content or "").strip()
    if not text:
        return None, "unknown"
    # JSON preferred (may be followed by legacy "PID:" line)
    if text.startswith("{"):
        try:
            data, _end = json.JSONDecoder().raw_decode(text)
            pid = data.get("pid")
            op = str(data.get("operation") or "unknown")
            return (int(pid) if pid is not None else None), op
        except (json.JSONDecodeError, TypeError, ValueError):
            pass
    # Legacy: "PID: 12345" or multi-line with PID:
    for line in text.splitlines():
        if "PID:" in line:
            raw = line.split("PID:", 1)[1].strip().split()[0]
            try:
                return int(raw), "unknown"
            except ValueError:
                return None, "unknown"
    return None, "unknown"


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        # Exists but not owned by us — treat as alive (do not steal)
        return True
    except OSError:
        return False


def _try_advisory_lock(handle) -> bool:
    """Non-blocking exclusive lock. Returns True if acquired."""
    try:
        if HAS_PORTALOCKER:
            portalocker.lock(handle, portalocker.LOCK_EX | portalocker.LOCK_NB)
        else:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except (BlockingIOError, OSError):
        return False
    except Exception as e:
        # portalocker.LockException or equivalent
        if HAS_PORTALOCKER and isinstance(e, portalocker.exceptions.LockException):
            return False
        raise


def _advisory_unlock(handle) -> None:
    try:
        if HAS_PORTALOCKER:
            portalocker.unlock(handle)
        else:
            fcntl.flock(handle, fcntl.LOCK_UN)
    except Exception as e:
        logger.warning("output_lock: unlock failed: %s", e)


def _read_holder(lock_path: Path) -> tuple[Optional[int], str]:
    try:
        return parse_lock_metadata(lock_path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return None, "unknown"


class OutputLock:
    """Holds an acquired output lock; use via acquire_output_lock() context manager."""

    def __init__(self, path: Path, handle, metadata: LockMetadata):
        self.path = path
        self._handle = handle
        self.metadata = metadata
        self._released = False

    def release(self) -> None:
        if self._released:
            return
        self._released = True
        try:
            _advisory_unlock(self._handle)
        finally:
            try:
                self._handle.close()
            except OSError:
                pass
            # P2-22: do not unlink if another holder already replaced the file (different PID)
            try:
                if self.path.exists():
                    pid, _ = _read_holder(self.path)
                    if pid is None or pid == self.metadata.pid:
                        self.path.unlink()
                    else:
                        logger.debug(
                            "output_lock: not removing %s — holder now PID %s (we were %s)",
                            self.path,
                            pid,
                            self.metadata.pid,
                        )
            except OSError as e:
                logger.warning("output_lock: failed to remove %s: %s", self.path, e)


def acquire_output_lock(
    output_dir: str | Path,
    operation: str,
    *,
    max_stale_retries: int = DEFAULT_MAX_STALE_RETRIES,
) -> OutputLock:
    """
    Acquire exclusive lock on output_dir.

    Raises:
        OutputLockedError: live holder or unrecoverable contention.
        OSError: I/O failures creating/locking the lock file.
    """
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    lock_path = lock_path_for(out)

    attempts = 0
    while attempts <= max_stale_retries:
        attempts += 1
        flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_CLOEXEC", 0)
        flags |= getattr(os, "O_NOFOLLOW", 0)
        try:
            fd = os.open(lock_path, flags, 0o600)
        except OSError as e:
            if getattr(e, "errno", None) == getattr(os, "ELOOP", None):
                raise OutputLockedError(out, pid="unknown", operation="symlink") from e
            raise
        handle = os.fdopen(fd, "r+", encoding="utf-8")
        try:
            if not _try_advisory_lock(handle):
                try:
                    held_ino = os.fstat(handle.fileno()).st_ino
                except OSError:
                    held_ino = None
                handle.close()
                pid, op = _read_holder(lock_path)
                if pid is not None and not _pid_alive(pid):
                    logger.warning(
                        "output_lock: stale lock (PID %s op=%s) on %s — removing (attempt %s/%s)",
                        pid,
                        op,
                        lock_path,
                        attempts,
                        max_stale_retries,
                    )
                    # Only unlink the exact inode we observed; never remove a
                    # fresh lock that replaced it between close and unlink.
                    try:
                        current = os.stat(lock_path, follow_symlinks=False)
                        if held_ino is None or current.st_ino == held_ino:
                            lock_path.unlink(missing_ok=True)
                        else:
                            continue
                    except FileNotFoundError:
                        pass
                    except OSError as e:
                        logger.error("output_lock: could not remove stale lock: %s", e)
                        raise OutputLockedError(out, pid=pid or "unknown", operation=op) from e
                    continue
                raise OutputLockedError(
                    out,
                    pid=pid if pid is not None else "unknown",
                    operation=op,
                )

            meta = LockMetadata(
                pid=os.getpid(),
                operation=operation,
                started_at=datetime.now(timezone.utc).isoformat(),
            )
            handle.seek(0)
            handle.truncate()
            # JSON + legacy line for compatibility
            handle.write(meta.to_json())
            handle.write(meta.to_legacy_line())
            handle.flush()
            try:
                os.fsync(handle.fileno())
            except OSError:
                pass
            logger.debug("output_lock: acquired %s op=%s pid=%s", lock_path, operation, meta.pid)
            return OutputLock(lock_path, handle, meta)
        except OutputLockedError:
            raise
        except Exception:
            try:
                handle.close()
            except OSError:
                pass
            raise

    pid, op = _read_holder(lock_path)
    raise OutputLockedError(out, pid=pid or "unknown", operation=op)


@contextmanager
def holding_output_lock(
    output_dir: str | Path,
    operation: str,
    *,
    max_stale_retries: int = DEFAULT_MAX_STALE_RETRIES,
) -> Iterator[OutputLock]:
    """Context manager: acquire on enter, release on exit (success or error)."""
    lock = acquire_output_lock(
        output_dir,
        operation,
        max_stale_retries=max_stale_retries,
    )
    try:
        yield lock
    finally:
        lock.release()

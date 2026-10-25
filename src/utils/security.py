import os
import logging
import tempfile
from pathlib import Path

logger = logging.getLogger("undelete_ai")

USER_HOME = os.path.expanduser("~")
BASE_DIR = Path(__file__).resolve().parent.parent.parent

# OS temp roots allowed as output/image sandboxes (policy allowlist).
_SYSTEM_TEMP_ROOTS = (
    tempfile.gettempdir(),
    "/tmp",  # nosec B108
    "/var/tmp",  # nosec B108
)

WHITELISTED_ROOTS = [
    USER_HOME,
    *_SYSTEM_TEMP_ROOTS,
]

SAFE_SUBDIR_NAMES = [
    "undeletion",
    "undeletion_output",
    "recovered_files",
    "Documents",
    "Desktop",
    "Downloads",
]

BLOCKED_READ_PREFIXES = [
    "/etc",
    "/root",
    "/proc",
    "/sys",
    "/dev",
    "/run",
    "/boot",
    "/sbin",
    "/bin",
    "/usr/sbin",
    "/usr/bin",
    "/var/log",
    "/var/lib",
]

SENSITIVE_READ_SUFFIXES = (
    "/.ssh",
    "/.aws",
    "/.gnupg",
    "/.kube",
    "/.docker",
)


def _default_image_roots() -> list[str]:
    roots = [
        str((BASE_DIR / "data").resolve()),
        str(BASE_DIR.resolve()),
        *_SYSTEM_TEMP_ROOTS,
    ]
    return list(dict.fromkeys(roots))


def _image_roots() -> list[str]:
    raw = os.getenv("UNDELETE_IMAGE_ROOTS", "")
    if raw.strip():
        return [os.path.realpath(p.strip()) for p in raw.split(os.pathsep) if p.strip()]
    return _default_image_roots()


def _is_whitelisted(abs_path: str) -> bool:
    """Check if path is within a whitelisted sandbox directory."""
    for root in WHITELISTED_ROOTS:
        if abs_path.startswith(root + os.sep) or abs_path == root:
            remainder = abs_path[len(root) :].lstrip(os.sep)
            if not remainder:
                return True
            top_level = remainder.split(os.sep)[0]
            if top_level in SAFE_SUBDIR_NAMES:
                return True
            if top_level.startswith("undeletion"):
                return True
            if root in _SYSTEM_TEMP_ROOTS:
                return True
    return False


def _is_blocked_read_path(abs_path: str) -> bool:
    for prefix in BLOCKED_READ_PREFIXES:
        if abs_path == prefix or abs_path.startswith(prefix + os.sep):
            return True
    for suffix in SENSITIVE_READ_SUFFIXES:
        if suffix in abs_path:
            return True
    return False


def _is_under_image_root(abs_path: str) -> bool:
    for root in _image_roots():
        if abs_path.startswith(root + os.sep) or abs_path == root:
            return True
    return False


def validate_read_path(path: str, max_size_bytes: int | None = None) -> str:
    """
    Validate that a disk image path is safe to read.
    Resolves symlinks before checks. Blocks sensitive system paths and
    enforces UNDELETE_IMAGE_ROOTS allowlist when strict mode is enabled.
    """
    strict = os.getenv("UNDELETE_STRICT_READ_PATHS", "1") != "0"
    if max_size_bytes is None:
        max_gb = float(os.getenv("UNDELETE_MAX_IMAGE_SIZE_GB", "0"))
        max_size_bytes = int(max_gb * 1024**3) if max_gb > 0 else None

    try:
        normalized = os.path.normpath(path)
        abs_path = os.path.realpath(normalized)

        if not os.path.exists(abs_path):
            raise ValueError(f"Security: Image path does not exist: {abs_path}")

        if not os.path.isfile(abs_path):
            raise ValueError(f"Security: Image path is not a regular file: {abs_path}")

        if _is_blocked_read_path(abs_path):
            raise ValueError(f"Security: Blocked read of sensitive path: {abs_path}")

        if strict and not _is_under_image_root(abs_path):
            raise ValueError(
                f"Security: Image path not in allowed read roots: {abs_path}\n"
                f"Allowed roots: {_image_roots()}\n"
                f"Set UNDELETE_IMAGE_ROOTS or place images under data/"
            )

        if max_size_bytes is not None:
            size = os.path.getsize(abs_path)
            if size > max_size_bytes:
                raise ValueError(
                    f"Security: Image exceeds max size ({size} > {max_size_bytes} bytes). "
                    f"Adjust UNDELETE_MAX_IMAGE_SIZE_GB."
                )

        return abs_path
    except ValueError:
        raise
    except Exception as e:
        raise ValueError(f"Invalid image path: {path}. Error: {e}") from e


def validate_output_path(path: str):
    """
    Whitelist-based validation: only allow writes to approved sandbox directories.
    Blocks all system directories and arbitrary root-level paths.

    Security: Resolves symlinks FIRST (os.path.realpath) BEFORE any validation checks.
    This prevents TOCTOU symlink attacks where an attacker swaps a symlink target
    between validation and use.
    """
    try:
        normalized = os.path.normpath(path)
        resolved = os.path.realpath(normalized)
        abs_path = resolved

        if os.path.dirname(abs_path) == "/":
            raise ValueError(f"Security: Blocked write to root-level path: {abs_path}")

        if not _is_whitelisted(abs_path):
            raise ValueError(
                f"Security: Path not in allowed sandbox: {abs_path}\n"
                f"Allowed roots: {WHITELISTED_ROOTS}\n"
                f"Allowed subdirs: {SAFE_SUBDIR_NAMES}\n"
                f"Use UNDELETE_OUTPUT_DIR env var or place output under ~/undeletion/"
            )

        return abs_path
    except Exception as e:
        if isinstance(e, ValueError):
            raise
        raise ValueError(f"Invalid output path: {path}. Error: {str(e)}")


def validate_writable_file_path(path: str) -> str:
    """
    Validate that a file path (and its parent directory) is within the output sandbox.
    Use before reading or writing recovery/repair artifacts outside run_full_recovery.

    Security: Resolves symlinks FIRST (os.path.realpath) BEFORE any validation checks.
    """
    normalized = os.path.normpath(path)
    resolved = os.path.realpath(normalized)
    abs_path = resolved
    parent = os.path.dirname(abs_path)
    if not parent:
        raise ValueError(f"Security: Invalid file path: {abs_path}")
    validate_output_path(parent)
    return abs_path


def validate_checkpoint_path(path: str) -> str:
    """Validate checkpoint path without following a final symlink.

    The parent directory must be inside the output sandbox.  The checkpoint
    itself must not be a symlink: otherwise a checkpoint written inside the
    sandbox can be redirected to read an arbitrary host file on resume.
    """
    normalized = os.path.normpath(path)
    parent = os.path.realpath(os.path.dirname(normalized) or ".")
    validate_output_path(parent)

    candidate = os.path.join(parent, os.path.basename(normalized))
    if os.path.islink(candidate):
        raise ValueError(f"Security: Checkpoint path is a symlink: {candidate}")
    if os.path.exists(candidate) and not os.path.isfile(candidate):
        raise ValueError(f"Security: Checkpoint path is not a regular file: {candidate}")
    return candidate

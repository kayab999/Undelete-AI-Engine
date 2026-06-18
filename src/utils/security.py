import os
import logging

logger = logging.getLogger("undelete_ai")

USER_HOME = os.path.expanduser("~")

WHITELISTED_ROOTS = [
    USER_HOME,
    "/tmp",
    "/var/tmp",
]

SAFE_SUBDIR_NAMES = [
    "undeletion", "undeletion_output", "recovered_files",
    "Documents", "Desktop", "Downloads",
]

def _is_whitelisted(abs_path: str) -> bool:
    """Check if path is within a whitelisted sandbox directory."""
    for root in WHITELISTED_ROOTS:
        if abs_path.startswith(root + os.sep) or abs_path == root:
            remainder = abs_path[len(root):].lstrip(os.sep)
            if not remainder:
                return True
            top_level = remainder.split(os.sep)[0]
            if top_level in SAFE_SUBDIR_NAMES:
                return True
            if top_level.startswith("undeletion"):
                return True
            if root in ("/tmp", "/var/tmp"):
                return True
    return False

def validate_output_path(path: str):
    """
    Whitelist-based validation: only allow writes to approved sandbox directories.
    Blocks all system directories and arbitrary root-level paths.
    Uses os.path.realpath() to resolve symlinks before validation.
    """
    try:
        abs_path = os.path.realpath(os.path.normpath(path))
        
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
    """
    abs_path = os.path.realpath(os.path.normpath(path))
    parent = os.path.dirname(abs_path)
    if not parent:
        raise ValueError(f"Security: Invalid file path: {abs_path}")
    validate_output_path(parent)
    return abs_path

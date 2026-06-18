"""
MCP Server for the Undeletion AI Engine.

All recovery logic is delegated to UndeletionManager — this module is
a thin FastMCP wrapper that exposes the Manager's capabilities as tools.
Includes a scan cache to prevent redundant disk passes.

Scan/recover workflow:
  1. scan_disk_image() stores fragments under /tmp/undeletion_scan_<hash> by default,
     or under an explicit validated output_dir if provided.
  2. recover_files() reuses cached scan results (skip_scan) only when output_dir
     matches the directory used during scan. Otherwise a full rescan runs.
  3. To avoid a rescan, pass the same output_dir to both scan_disk_image and
     recover_files, or recover to the default cache path returned by scan.
"""
import hashlib
import os
import mcp.server.fastmcp as fastmcp
from src.config import CLASSIFIER_PATH, SEQUENCER_PATH, REPAIRER_PATH
from src.services.manager import UndeletionManager
from src.utils.security import validate_output_path

# Initialize FastMCP server
mcp = fastmcp.FastMCP("UndeletionEngine")

# Scan cache: dict[image_path, UndeletionManager]
_scan_cache: dict[str, UndeletionManager] = {}
_MAX_CACHE_SIZE = 10


def _scan_cache_dir(image_path: str) -> str:
    """Deterministic sandboxed directory for MCP scan fragment storage."""
    digest = hashlib.sha256(os.path.abspath(image_path).encode()).hexdigest()[:16]
    return validate_output_path(f"/tmp/undeletion_scan_{digest}")


def _get_manager(image_path: str = None) -> UndeletionManager:
    """Returns a manager for the given image, either from cache or new."""
    if image_path and image_path in _scan_cache:
        return _scan_cache[image_path]
    
    manager = UndeletionManager(
        classifier_path=CLASSIFIER_PATH,
        sequencer_path=SEQUENCER_PATH,
    )
    # Attempt to enable AI repair (non-fatal if model is missing)
    manager.enable_ai_repair(REPAIRER_PATH)
    
    if image_path:
        # Basic cache eviction
        if len(_scan_cache) >= _MAX_CACHE_SIZE:
            # Remove oldest (first inserted) key
            oldest_key = next(iter(_scan_cache))
            del _scan_cache[oldest_key]
        _scan_cache[image_path] = manager
    return manager


@mcp.tool()
def scan_disk_image(image_path: str, output_dir: str = None) -> str:
    """
    Parallel scan a disk image and return a visual map of identified file fragments.
    Results are cached for subsequent recovery calls.

    Fragments are written to output_dir when provided, otherwise to
    /tmp/undeletion_scan_<hash>. Pass the same output_dir to recover_files
    to reuse the scan without rescanning.
    """
    if not os.path.exists(image_path):
        return f"Error: File {image_path} not found."

    try:
        scan_dir = validate_output_path(output_dir) if output_dir else _scan_cache_dir(image_path)
    except ValueError as e:
        return str(e)

    try:
        manager = _get_manager(image_path)
        return manager.run_scan_only(image_path, output_dir=scan_dir)
    except Exception as e:
        return f"Error during scan: {e}"


@mcp.tool()
def recover_files(image_path: str, output_dir: str, use_genetic: bool = False) -> str:
    """
    Full recovery pipeline: scan, cluster, reassemble, and validate.

    Reuses a prior scan_disk_image result when output_dir matches the scan
    directory; otherwise performs a full rescan. Always acquires the output
    lock and initializes forensic reporting via run_full_recovery().

    Args:
        image_path: Disk image to scan
        output_dir: Directory to save recovered files (must match scan output_dir to skip rescan)
        use_genetic: Whether to use Evolutionary GA optimization for reassembly
    """
    if not os.path.exists(image_path):
        return f"Error: File {image_path} not found."

    try:
        validated_output = validate_output_path(output_dir)
    except ValueError as e:
        return str(e)

    try:
        manager = _get_manager(image_path)
        skip_scan = bool(any(manager.active_groups.values())) and manager.output_dir == validated_output

        results = manager.run_full_recovery(
            image_path,
            output_dir,
            use_genetic=use_genetic,
            skip_scan=skip_scan,
        )

        if not results:
            return f"No recoverable files found in {image_path}."

        lines = [f"Recovered {len(results)} file(s):"]
        for res in results:
            lines.append(
                f"  -> {res['filename']} (Type: {res['type']}, Integrity: {res['integrity']:.2f})"
            )
        return "\n".join(lines)
    except Exception as e:
        return f"Error during recovery: {e}"


@mcp.tool()
def clear_scan_cache(image_path: str = None) -> str:
    """
    Clears the scan cache for a specific image or all images.
    """
    global _scan_cache
    if image_path:
        if image_path in _scan_cache:
            del _scan_cache[image_path]
            return f"Cache cleared for {image_path}."
        else:
            return f"No cache found for {image_path}."
    else:
        _scan_cache = {}
        return "All scan caches cleared."


@mcp.tool()
def repair_header(file_path: str, file_type: str) -> str:
    """
    Uses the local Dolphin-Phi-2 model to hallucinate a missing header for a file.
    Args:
        file_path: Path to the partially recovered file
        file_type: jpeg, png, text, zip, docx, mp4
    """
    if not os.path.exists(file_path):
        return f"Error: File {file_path} not found."

    try:
        manager = _get_manager()
        return manager.repair_header_for_file(file_path, file_type)
    except Exception as e:
        return f"Error during header repair: {e}"
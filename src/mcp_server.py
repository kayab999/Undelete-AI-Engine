"""
MCP Server for the Undeletion AI Engine.

All recovery logic is delegated to UndeletionManager — this module is
a thin FastMCP wrapper that exposes the Manager's capabilities as tools.
"""
import hashlib
import hmac
import json
import os
import re
import shutil
import time
from pathlib import Path
import mcp.server.fastmcp as fastmcp
from src.config import (
    CLASSIFIER_PATH,
    SEQUENCER_PATH,
    REPAIRER_PATH,
    API_BOOST_ENABLED,
    MCP_REQUIRE_TOKEN,
)
from src.services.manager import UndeletionManager
from src.models.ipc_contracts import (
    ScanRequest,
    RepairRequest,
    RepairResponse,
    RecoverResponse,
    ResurrectBatchRequest,
)
from src.utils.security import validate_output_path, validate_read_path

# P2 rate limiting for MCP auth (UND-S03) — in-memory token bucket
_AUTH_FAILURES: list[float] = []
_AUTH_MAX_FAILURES = 5
_AUTH_WINDOW_SEC = 60

mcp = fastmcp.FastMCP(
    "UndeletionEngine",
    host=os.getenv("UNDELETE_MCP_HOST", "127.0.0.1"),
    port=int(os.getenv("UNDELETE_MCP_PORT", "8000")),
)

_scan_cache: dict[str, UndeletionManager] = {}
_scan_cache_dirs: dict[str, str] = {}
_MAX_CACHE_SIZE = 10


def _canonical_image_key(image_path: str) -> str:
    return os.path.realpath(os.path.abspath(image_path))


def _check_mcp_auth(auth_token: str | None) -> str | None:
    """
    Auth gate for MCP tools.

    - If UNDELETE_MCP_TOKEN is set: require matching auth_token.
    - If MCP_REQUIRE_TOKEN (env / release / frozen): refuse tools when token unset.
    - Pure dev (require=false, token unset): soft-open localhost — not for release.
    - Rate limiting (UND-S03): exponential backoff after N failures per window.
    """
    required = os.getenv("UNDELETE_MCP_TOKEN", "").strip()
    if not required:
        if MCP_REQUIRE_TOKEN:
            return (
                "Error: MCP token required but UNDELETE_MCP_TOKEN is unset. "
                "Set UNDELETE_MCP_TOKEN or disable UNDELETE_MCP_REQUIRE_TOKEN "
                "(dev only; release/frozen builds fail closed by default)."
            )
        return None

    # Validate first so a failed-attempt lockout can never deny a legitimate
    # caller holding the correct token (global lockout is a DoS otherwise).
    if auth_token and hmac.compare_digest(auth_token, required):
        _AUTH_FAILURES.clear()
        return None

    now = time.monotonic()
    while _AUTH_FAILURES and _AUTH_FAILURES[0] < now - _AUTH_WINDOW_SEC:
        _AUTH_FAILURES.pop(0)
    if len(_AUTH_FAILURES) >= _AUTH_MAX_FAILURES:
        retry_after = int(_AUTH_FAILURES[0] + _AUTH_WINDOW_SEC - now) + 1
        return f"Error: too many failed auth attempts, retry after {retry_after}s"

    _AUTH_FAILURES.append(now)
    return "Error: Unauthorized. Provide valid auth_token."


def _warn_if_mcp_soft_open() -> None:
    """Log a loud warning when MCP is running without token enforcement."""
    from src.utils.logger import logger

    token_set = bool(os.getenv("UNDELETE_MCP_TOKEN", "").strip())
    if not token_set and not MCP_REQUIRE_TOKEN:
        logger.warning(
            "MCP auth is SOFT-OPEN (no UNDELETE_MCP_TOKEN, require_token=false). "
            "Do not expose this process. For release set UNDELETE_RELEASE=1 or "
            "UNDELETE_MCP_REQUIRE_TOKEN=1 and UNDELETE_MCP_TOKEN."
        )


def _scan_cache_dir(image_path: str) -> str:
    import tempfile

    digest = hashlib.sha256(_canonical_image_key(image_path).encode()).hexdigest()[:16]
    # Use platform temp dir (not a hardcoded /tmp string) for MCP scan cache
    return validate_output_path(os.path.join(tempfile.gettempdir(), f"undeletion_scan_{digest}"))


_ENGINE_SCAN_DIR_RE = re.compile(r"^undeletion_scan_[0-9a-f]{16}$")


def _is_engine_owned_scan_dir(path: str) -> bool:
    """True only for this engine's temp scan dirs — never operator output."""
    import tempfile

    try:
        real = os.path.realpath(path)
        tmp = os.path.realpath(tempfile.gettempdir())
        if os.path.dirname(real) != tmp:
            return False
        if not _ENGINE_SCAN_DIR_RE.fullmatch(os.path.basename(real)):
            return False
        # Reject symlinks and foreign-owned entries before any recursive delete.
        st = os.lstat(real)
        if not os.path.isdir(real) or os.path.islink(real):
            return False
        return st.st_uid == os.getuid()
    except Exception:
        return False


def _evict_cache_entry(key: str):
    scan_dir = _scan_cache_dirs.pop(key, None)
    _scan_cache.pop(key, None)
    if scan_dir and os.path.isdir(scan_dir) and _is_engine_owned_scan_dir(scan_dir):
        shutil.rmtree(scan_dir, ignore_errors=True)


def _get_manager(image_path: str | None = None, enable_repair: bool = True) -> UndeletionManager:
    cache_key = _canonical_image_key(image_path) if image_path else None
    if cache_key and cache_key in _scan_cache:
        return _scan_cache[cache_key]

    manager = UndeletionManager(classifier_path=CLASSIFIER_PATH, sequencer_path=SEQUENCER_PATH)
    if enable_repair:
        manager.enable_ai_repair(REPAIRER_PATH)

    if cache_key:
        if len(_scan_cache) >= _MAX_CACHE_SIZE:
            oldest_key = next(iter(_scan_cache))
            _evict_cache_entry(oldest_key)
        _scan_cache[cache_key] = manager
    return manager


def _format_response(data, format: str = "json") -> str:
    if format == "human" and isinstance(data, RecoverResponse):
        lines = [
            f"Recovered {len(data.files)} file(s): "
            f"healthy={data.healthy_count}, corrupted={data.corrupted_count}, "
            f"unrecoverable={data.unrecoverable_count}"
        ]
        for f in data.files:
            lines.append(f"  -> [{f.bucket}] {f.filename} (Type: {f.type}, Integrity: {f.integrity:.2f})")
        return "\n".join(lines)
    if hasattr(data, "model_dump_json"):
        return data.model_dump_json()
    return str(data)


@mcp.tool()
def scan_disk_image(
    image_path: str,
    output_dir: str | None = None,
    auth_token: str | None = None,
    format: str = "json",
) -> str:
    """Parallel scan a disk image and return a visual map. Results cached for recovery."""
    if err := _check_mcp_auth(auth_token):
        return err

    try:
        req = ScanRequest(image_path=image_path, output_dir=output_dir or _scan_cache_dir(image_path))
        safe_image = validate_read_path(req.image_path)
        scan_dir = validate_output_path(req.output_dir)
    except ValueError as e:
        return str(e)

    cache_key = _canonical_image_key(safe_image)

    try:
        manager = _get_manager(safe_image, enable_repair=False)
        map_str = manager.run_scan_only(safe_image, output_dir=scan_dir)
        # Register cache dirs only after success, and only for engine-owned temp dirs (P0-3)
        if _is_engine_owned_scan_dir(scan_dir):
            # Enforce FIFO cap before inserting
            if cache_key not in _scan_cache_dirs and len(_scan_cache_dirs) >= _MAX_CACHE_SIZE:
                # _get_manager already evicts _scan_cache but we need to keep dirs in sync
                # Evict oldest dir entry that is engine-owned
                oldest = next(iter(_scan_cache_dirs))
                _evict_cache_entry(oldest)
            _scan_cache_dirs[cache_key] = scan_dir
        if format == "human":
            return map_str
        return json_response({"status": "scan_complete", "output_dir": scan_dir, "map_preview": map_str[:500]})
    except Exception as e:
        return f"Error during scan: {e}"


def json_response(obj: dict) -> str:
    return json.dumps(obj)


@mcp.tool()
def recover_files(
    image_path: str,
    output_dir: str,
    use_genetic: bool = False,
    auth_token: str | None = None,
    format: str = "json",
) -> str:
    """Full recovery: scan, cluster, reassemble, triage. Returns RecoverResponse JSON."""
    if err := _check_mcp_auth(auth_token):
        return err

    try:
        req = ScanRequest(image_path=image_path, output_dir=output_dir, use_genetic=use_genetic)
        safe_image = validate_read_path(req.image_path)
        validated_output = validate_output_path(req.output_dir)
    except ValueError as e:
        return str(e)

    try:
        manager = _get_manager(safe_image)
        skip_scan = bool(any(manager.active_groups.values())) and manager.output_dir == validated_output

        response = manager.run_full_recovery(
            safe_image,
            validated_output,
            use_genetic=req.use_genetic,
            skip_scan=skip_scan,
        )

        if (
            not response.files
            and response.healthy_count == 0
            and response.corrupted_count == 0
            and response.unrecoverable_count == 0
        ):
            if format == "human":
                return f"No recoverable files found in {safe_image}."
            return RecoverResponse(
                healthy_count=0,
                corrupted_count=0,
                unrecoverable_count=0,
                output_dir=validated_output,
                manifest_path=str(manager._manifest_path(validated_output)),
                files=[],
            ).model_dump_json()

        return _format_response(response, format)
    except Exception as e:
        return f"Error during recovery: {e}"


@mcp.tool()
def get_corruption_manifest(output_dir: str, auth_token: str | None = None) -> str:
    """Read or build corruption_manifest.json for Phase 2."""
    if err := _check_mcp_auth(auth_token):
        return err
    try:
        safe_output = validate_output_path(output_dir)
        manager = _get_manager(enable_repair=False)
        manifest = manager.get_corruption_manifest(safe_output)
        return manifest.model_dump_json()
    except Exception as e:
        return f"Error: {e}"


@mcp.tool()
def resurrect_batch(
    output_dir: str,
    integrity_threshold: float = 0.85,
    rules_only: bool = False,
    include_unrecoverable: bool = False,
    file_paths: list[str] | None = None,
    auth_token: str | None = None,
) -> str:
    """Phase 2: resurrect corrupted files via rules + optional GGUF."""
    if err := _check_mcp_auth(auth_token):
        return err
    try:
        safe_output = validate_output_path(output_dir)
        manager = _get_manager(enable_repair=not rules_only)
        req = ResurrectBatchRequest(
            output_dir=safe_output,
            integrity_threshold=integrity_threshold,
            rules_only=rules_only,
            include_unrecoverable=include_unrecoverable,
            file_paths=file_paths,
        )
        response = manager.resurrect_batch(req)
        return response.model_dump_json()
    except Exception as e:
        return f"Error: {e}"


@mcp.tool()
def resurrect_file(
    file_path: str,
    file_type: str,
    output_dir: str,
    rules_only: bool = False,
    integrity_threshold: float = 0.85,
    auth_token: str | None = None,
) -> str:
    """Resurrect a single corrupted file."""
    if err := _check_mcp_auth(auth_token):
        return err
    try:
        safe_output = validate_output_path(output_dir)
        manager = _get_manager(enable_repair=not rules_only)
        result = manager.resurrect_file(file_path, file_type, safe_output, rules_only=rules_only, integrity_threshold=integrity_threshold)
        return result.model_dump_json()
    except Exception as e:
        return f"Error: {e}"


@mcp.tool()
def get_recovery_report(output_dir: str, auth_token: str | None = None) -> str:
    """Forensic audit summary as RecoveryReport JSON."""
    if err := _check_mcp_auth(auth_token):
        return err
    try:
        safe_output = validate_output_path(output_dir)
        manager = _get_manager(enable_repair=False)
        report = manager.get_recovery_report(safe_output)
        return report.model_dump_json()
    except Exception as e:
        return f"Error: {e}"


@mcp.tool()
def list_recovered_files(output_dir: str, auth_token: str | None = None) -> str:
    """List files in all triage and resurrection buckets."""
    if err := _check_mcp_auth(auth_token):
        return err
    try:
        safe_output = validate_output_path(output_dir)
        manager = _get_manager(enable_repair=False)
        listing = manager.list_recovered_files(safe_output)
        return listing.model_dump_json()
    except Exception as e:
        return f"Error: {e}"


@mcp.tool()
def escalate_repair(
    file_path: str,
    file_type: str,
    api_key: str,
    auth_token: str | None = None,
) -> str:
    """Phase 3 cloud escalation — only when UNDELETE_API_BOOST=1."""
    if err := _check_mcp_auth(auth_token):
        return err
    if not API_BOOST_ENABLED:
        return RepairResponse(
            success=False,
            message="API boost disabled. Set UNDELETE_API_BOOST=1 to enable.",
        ).model_dump_json()
    try:
        manager = _get_manager(enable_repair=False)
        result = manager.escalate_repair(file_path, file_type, api_key)
        return result.model_dump_json()
    except Exception as e:
        return f"Error: {e}"


@mcp.tool()
def clear_scan_cache(image_path: str | None = None, auth_token: str | None = None) -> str:
    """Clears the scan cache for a specific image or all images."""
    if err := _check_mcp_auth(auth_token):
        return err

    if image_path:
        key = _canonical_image_key(image_path)
        if key in _scan_cache:
            _evict_cache_entry(key)
            return f"Cache cleared for {image_path}."
        return f"No cache found for {image_path}."

    # Mutate in place: callers/tests import these dicts by reference.
    for key in list(_scan_cache.keys()):
        _evict_cache_entry(key)
    _scan_cache.clear()
    _scan_cache_dirs.clear()
    return "All scan caches cleared."


@mcp.tool()
def repair_header(file_path: str, file_type: str, auth_token: str | None = None) -> str:
    """Legacy header repair — delegates to resurrect_file with rules+GGUF."""
    if err := _check_mcp_auth(auth_token):
        return err

    try:
        req = RepairRequest(file_path=file_path, file_type=file_type)
    except ValueError as e:
        return RepairResponse(success=False, message=f"Invalid repair request: {e}").model_dump_json()

    if not os.path.exists(req.file_path):
        return RepairResponse(success=False, message=f"File {req.file_path} not found.").model_dump_json()

    try:
        output_dir = str(Path(req.file_path).parent)
        manager = _get_manager()
        result = manager.resurrect_file(req.file_path, req.file_type, output_dir)
        return result.model_dump_json()
    except Exception as e:
        return RepairResponse(success=False, message=f"Error during header repair: {e}").model_dump_json()


if __name__ == "__main__":
    # Share CLI refuse-to-start policy (P1-6): fail-closed when UNDELETE_RELEASE=1
    import sys

    _warn_if_mcp_soft_open()
    if MCP_REQUIRE_TOKEN and not os.getenv("UNDELETE_MCP_TOKEN", "").strip():
        print(
            "MCP refuse-to-start: token required but UNDELETE_MCP_TOKEN is unset. "
            "Set UNDELETE_MCP_TOKEN or for release set UNDELETE_MCP_REQUIRE_TOKEN=0 (dev only).",
            file=sys.stderr,
        )
        sys.exit(1)
    mcp.run(transport="sse")
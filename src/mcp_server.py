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
import threading
import time
from collections import deque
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

# Legacy tool-argument auth helper (kept for one deprecation release and tests).
# HTTP auth lives in BearerAuthMiddleware; stdio is unauthenticated by design.
_AUTH_FAILURES: list[float] = []
_AUTH_MAX_FAILURES = 5
_AUTH_WINDOW_SEC = 60
_AUTH_LOCK = threading.Lock()

mcp = fastmcp.FastMCP(
    "UndeletionEngine",
    host=os.getenv("UNDELETE_MCP_HOST", "127.0.0.1"),
    port=int(os.getenv("UNDELETE_MCP_PORT", "8000")),
)

_scan_cache: dict[str, UndeletionManager] = {}
_scan_cache_dirs: dict[str, str] = {}
_scan_cache_times: dict[str, float] = {}
_MAX_CACHE_SIZE = 10
_SCAN_CACHE_TTL_SEC = int(os.getenv("UNDELETE_MCP_CACHE_TTL_SEC", "3600"))
_CACHE_LOCK = threading.RLock()


def _canonical_image_key(image_path: str) -> str:
    return os.path.realpath(os.path.abspath(image_path))


_AUTH_DEPRECATION_WARNED = False


def _warn_deprecated_auth_token(auth_token: str | None) -> None:
    """Warn once when a caller still uses the deprecated tool argument."""
    global _AUTH_DEPRECATION_WARNED
    if not auth_token:
        return
    with _AUTH_LOCK:
        if _AUTH_DEPRECATION_WARNED:
            return
        _AUTH_DEPRECATION_WARNED = True
    from src.utils.logger import logger

    logger.warning(
        "MCP auth_token tool argument is deprecated and ignored. "
        "Use stdio without a token, or HTTP with 'Authorization: Bearer <token>'."
    )


def _sanitize_text(value: str, *, max_len: int = 4096, keep_newlines: bool = False) -> str:
    """Escape control characters and cap length before returning MCP output."""
    if not isinstance(value, str):
        return value
    out: list[str] = []
    for ch in value:
        code = ord(ch)
        if keep_newlines and ch in "\n\t":
            out.append(ch)
        elif code < 32 or 127 <= code < 160:
            out.append(f"\\x{code:02x}")
        else:
            out.append(ch)
    return "".join(out)[:max_len]


def _sanitize_filename(value: str) -> str:
    """Filenames are display data, never paths: escape controls and separators."""
    without_separators = value.replace("/", "_").replace("\\", "_")
    return _sanitize_text(without_separators, max_len=255, keep_newlines=False)


def _sanitize_payload(value):
    """Recursively sanitize strings in a JSON-ready model payload."""
    if isinstance(value, dict):
        return {
            key: _sanitize_filename(item)
            if key in {"filename", "name"} and isinstance(item, str)
            else _sanitize_payload(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_sanitize_payload(item) for item in value]
    if isinstance(value, str):
        return _sanitize_text(value)
    return value


def _dump_sanitized(data) -> str:
    if hasattr(data, "model_dump"):
        payload = data.model_dump(mode="json")
    elif isinstance(data, (dict, list)):
        payload = data
    else:
        return _sanitize_text(str(data))
    return json.dumps(_sanitize_payload(payload))


def _safe_error(context: str, exc: Exception) -> str:
    """Log the full exception locally; return a path-free message to the caller."""
    from src.utils.logger import logger

    logger.exception("MCP %s failed", context)
    return f"Error during {context}: {type(exc).__name__}"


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
        with _AUTH_LOCK:
            _AUTH_FAILURES.clear()
        return None

    with _AUTH_LOCK:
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
    """Evict one entry. Caller must hold ``_CACHE_LOCK``."""
    scan_dir = _scan_cache_dirs.pop(key, None)
    _scan_cache.pop(key, None)
    _scan_cache_times.pop(key, None)
    if scan_dir and os.path.isdir(scan_dir) and _is_engine_owned_scan_dir(scan_dir):
        shutil.rmtree(scan_dir, ignore_errors=True)


def _prune_expired_cache(now: float | None = None) -> None:
    """Drop managers older than the TTL. Caller must hold ``_CACHE_LOCK``."""
    if _SCAN_CACHE_TTL_SEC <= 0:
        return
    current = time.monotonic() if now is None else now
    for key, created_at in list(_scan_cache_times.items()):
        if current - created_at > _SCAN_CACHE_TTL_SEC:
            _evict_cache_entry(key)


def _get_manager(image_path: str | None = None, enable_repair: bool = True) -> UndeletionManager:
    cache_key = _canonical_image_key(image_path) if image_path else None
    with _CACHE_LOCK:
        _prune_expired_cache()
        if cache_key and cache_key in _scan_cache:
            _scan_cache_times[cache_key] = time.monotonic()
            return _scan_cache[cache_key]

        manager = UndeletionManager(classifier_path=CLASSIFIER_PATH, sequencer_path=SEQUENCER_PATH)
        if enable_repair:
            manager.enable_ai_repair(REPAIRER_PATH)

        if cache_key:
            while len(_scan_cache) >= _MAX_CACHE_SIZE:
                _evict_cache_entry(next(iter(_scan_cache)))
            _scan_cache[cache_key] = manager
            _scan_cache_times[cache_key] = time.monotonic()
        return manager


def _format_response(data, format: str = "json") -> str:
    if format == "human" and isinstance(data, RecoverResponse):
        lines = [
            f"Recovered {len(data.files)} file(s): "
            f"healthy={data.healthy_count}, corrupted={data.corrupted_count}, "
            f"unrecoverable={data.unrecoverable_count}"
        ]
        for f in data.files:
            lines.append(
                f"  -> [{_sanitize_text(f.bucket, max_len=32)}] "
                f"{_sanitize_filename(f.filename)} "
                f"(Type: {_sanitize_text(f.type, max_len=64)}, Integrity: {f.integrity:.2f})"
            )
        return "\n".join(lines)
    return _dump_sanitized(data)


@mcp.tool()
def scan_disk_image(
    image_path: str,
    output_dir: str | None = None,
    auth_token: str | None = None,
    format: str = "json",
) -> str:
    """Parallel scan a disk image and return a visual map. Results cached for recovery."""
    _warn_deprecated_auth_token(auth_token)

    try:
        req = ScanRequest(image_path=image_path, output_dir=output_dir or _scan_cache_dir(image_path))
        safe_image = validate_read_path(req.image_path)
        scan_dir = validate_output_path(req.output_dir)
    except ValueError as e:
        return _safe_error("request validation", e)

    cache_key = _canonical_image_key(safe_image)

    try:
        manager = _get_manager(safe_image, enable_repair=False)
        map_str = manager.run_scan_only(safe_image, output_dir=scan_dir)
        # Register cache dirs only after success, and only for engine-owned temp dirs (P0-3)
        with _CACHE_LOCK:
            _prune_expired_cache()
            if _is_engine_owned_scan_dir(scan_dir):
                # Enforce FIFO cap before inserting
                if cache_key not in _scan_cache_dirs and len(_scan_cache_dirs) >= _MAX_CACHE_SIZE:
                    # _get_manager already evicts _scan_cache but we need to keep dirs in sync
                    oldest = next(iter(_scan_cache_dirs))
                    _evict_cache_entry(oldest)
                _scan_cache_dirs[cache_key] = scan_dir
        if format == "human":
            return _sanitize_text(map_str, max_len=65536, keep_newlines=True)
        return json_response({"status": "scan_complete", "output_dir": scan_dir, "map_preview": map_str[:500]})
    except Exception as e:
        return _safe_error("scan", e)


def json_response(obj: dict) -> str:
    return _dump_sanitized(obj)


@mcp.tool()
def recover_files(
    image_path: str,
    output_dir: str,
    use_genetic: bool = False,
    auth_token: str | None = None,
    format: str = "json",
) -> str:
    """Full recovery: scan, cluster, reassemble, triage. Returns RecoverResponse JSON."""
    _warn_deprecated_auth_token(auth_token)

    try:
        req = ScanRequest(image_path=image_path, output_dir=output_dir, use_genetic=use_genetic)
        safe_image = validate_read_path(req.image_path)
        validated_output = validate_output_path(req.output_dir)
    except ValueError as e:
        return _safe_error("request validation", e)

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
                return "No recoverable files found."
            return _dump_sanitized(
                RecoverResponse(
                    healthy_count=0,
                    corrupted_count=0,
                    unrecoverable_count=0,
                    output_dir=validated_output,
                    manifest_path=str(manager._manifest_path(validated_output)),
                    files=[],
                )
            )

        return _format_response(response, format)
    except Exception as e:
        return _safe_error("recovery", e)


@mcp.tool()
def get_corruption_manifest(output_dir: str, auth_token: str | None = None) -> str:
    """Read or build corruption_manifest.json for Phase 2."""
    _warn_deprecated_auth_token(auth_token)
    try:
        safe_output = validate_output_path(output_dir)
        manager = _get_manager(enable_repair=False)
        manifest = manager.get_corruption_manifest(safe_output)
        return _dump_sanitized(manifest)
    except Exception as e:
        return _safe_error("tool call", e)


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
    _warn_deprecated_auth_token(auth_token)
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
        return _dump_sanitized(response)
    except Exception as e:
        return _safe_error("tool call", e)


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
    _warn_deprecated_auth_token(auth_token)
    try:
        safe_output = validate_output_path(output_dir)
        manager = _get_manager(enable_repair=not rules_only)
        result = manager.resurrect_file(file_path, file_type, safe_output, rules_only=rules_only, integrity_threshold=integrity_threshold)
        return _dump_sanitized(result)
    except Exception as e:
        return _safe_error("tool call", e)


@mcp.tool()
def get_recovery_report(output_dir: str, auth_token: str | None = None) -> str:
    """Forensic audit summary as RecoveryReport JSON."""
    _warn_deprecated_auth_token(auth_token)
    try:
        safe_output = validate_output_path(output_dir)
        manager = _get_manager(enable_repair=False)
        report = manager.get_recovery_report(safe_output)
        return _dump_sanitized(report)
    except Exception as e:
        return _safe_error("tool call", e)


@mcp.tool()
def list_recovered_files(output_dir: str, auth_token: str | None = None) -> str:
    """List files in all triage and resurrection buckets."""
    _warn_deprecated_auth_token(auth_token)
    try:
        safe_output = validate_output_path(output_dir)
        manager = _get_manager(enable_repair=False)
        listing = manager.list_recovered_files(safe_output)
        return _dump_sanitized(listing)
    except Exception as e:
        return _safe_error("tool call", e)


@mcp.tool()
def escalate_repair(
    file_path: str,
    file_type: str,
    api_key: str,
    auth_token: str | None = None,
) -> str:
    """Phase 3 cloud escalation — only when UNDELETE_API_BOOST=1."""
    _warn_deprecated_auth_token(auth_token)
    if not API_BOOST_ENABLED:
        return _dump_sanitized(
            RepairResponse(
                success=False,
                message="API boost disabled. Set UNDELETE_API_BOOST=1 to enable.",
            )
        )
    try:
        manager = _get_manager(enable_repair=False)
        result = manager.escalate_repair(file_path, file_type, api_key)
        return _dump_sanitized(result)
    except Exception as e:
        return _safe_error("tool call", e)


@mcp.tool()
def clear_scan_cache(image_path: str | None = None, auth_token: str | None = None) -> str:
    """Clears the scan cache for a specific image or all images."""
    _warn_deprecated_auth_token(auth_token)

    if image_path:
        key = _canonical_image_key(image_path)
        with _CACHE_LOCK:
            _prune_expired_cache()
            if key in _scan_cache:
                _evict_cache_entry(key)
                return f"Cache cleared for {_sanitize_text(image_path, max_len=1024)}."
            return f"No cache found for {_sanitize_text(image_path, max_len=1024)}."

    # Mutate in place: callers/tests import these dicts by reference.
    with _CACHE_LOCK:
        for key in list(_scan_cache.keys()):
            _evict_cache_entry(key)
        _scan_cache.clear()
        _scan_cache_dirs.clear()
        _scan_cache_times.clear()
    return "All scan caches cleared."


@mcp.tool()
def repair_header(file_path: str, file_type: str, auth_token: str | None = None) -> str:
    """Legacy header repair — delegates to resurrect_file with rules+GGUF."""
    _warn_deprecated_auth_token(auth_token)

    try:
        req = RepairRequest(file_path=file_path, file_type=file_type)
    except ValueError as e:
        return _dump_sanitized(
            RepairResponse(success=False, message=_safe_error("repair validation", e))
        )

    if not os.path.exists(req.file_path):
        return _dump_sanitized(
            RepairResponse(success=False, message="File not found.")
        )

    try:
        output_dir = str(Path(req.file_path).parent)
        manager = _get_manager()
        result = manager.resurrect_file(req.file_path, req.file_type, output_dir)
        return _dump_sanitized(result)
    except Exception as e:
        return _dump_sanitized(
            RepairResponse(success=False, message=_safe_error("header repair", e))
        )


class BearerAuthMiddleware:
    """ASGI bearer gate with a per-client, lock-protected failure window.

    Only HTTP requests reach this middleware. stdio never passes through it and
    therefore needs no token. The token is compared in constant time and is
    never echoed in a response.
    """

    def __init__(
        self,
        app,
        token: str,
        *,
        max_failures: int = _AUTH_MAX_FAILURES,
        window_sec: int = _AUTH_WINDOW_SEC,
    ) -> None:
        self.app = app
        self._expected = f"Bearer {token}".encode("latin-1")
        self._max_failures = max_failures
        self._window_sec = window_sec
        self._failures: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    @staticmethod
    async def _send_json(send, status: int, message: str, headers: dict[str, str] | None = None) -> None:
        body = json.dumps({"error": message}).encode("utf-8")
        raw_headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode("ascii")),
        ]
        for key, value in (headers or {}).items():
            raw_headers.append((key.lower().encode("latin-1"), str(value).encode("latin-1")))
        await send({"type": "http.response.start", "status": status, "headers": raw_headers})
        await send({"type": "http.response.body", "body": body})

    def _client_key(self, scope) -> str:
        client = scope.get("client")
        return str(client[0]) if client else "unknown"

    def _clear_client(self, client: str) -> None:
        with self._lock:
            self._failures.pop(client, None)

    def _register_failure(self, client: str) -> int | None:
        """Return retry-after seconds when the client is locked out, else None."""
        now = time.monotonic()
        with self._lock:
            attempts = self._failures.setdefault(client, deque())
            while attempts and attempts[0] < now - self._window_sec:
                attempts.popleft()
            if len(attempts) >= self._max_failures:
                return int(attempts[0] + self._window_sec - now) + 1
            attempts.append(now)
            # Bound memory if many clients misbehave.
            if len(self._failures) > 1024:
                self._failures.pop(next(iter(self._failures)))
            return None

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        authorization = b""
        for key, value in scope.get("headers") or []:
            if key.lower() == b"authorization":
                authorization = value
                break

        if hmac.compare_digest(authorization, self._expected):
            self._clear_client(self._client_key(scope))
            await self.app(scope, receive, send)
            return

        client = self._client_key(scope)
        retry_after = self._register_failure(client)
        if retry_after is not None:
            await self._send_json(
                send,
                429,
                "too many failed authentication attempts",
                {"Retry-After": str(retry_after)},
            )
            return
        await self._send_json(
            send,
            401,
            "unauthorized",
            {"WWW-Authenticate": "Bearer"},
        )


def run_server(transport: str = "stdio", host: str | None = None, port: int | None = None) -> None:
    """Run MCP over stdio (default, no token) or HTTP (explicit, Bearer auth)."""
    if transport == "stdio":
        mcp.run(transport="stdio")
        return
    if transport not in {"http", "streamable-http"}:
        raise ValueError(f"Unsupported MCP transport: {transport}")

    token = os.getenv("UNDELETE_MCP_TOKEN", "").strip()
    if not token:
        raise SystemExit("HTTP MCP requires UNDELETE_MCP_TOKEN.")

    bind_host = host or os.getenv("UNDELETE_MCP_HOST", "127.0.0.1")
    bind_port = int(port if port is not None else os.getenv("UNDELETE_MCP_PORT", "8000"))
    release = os.getenv("UNDELETE_RELEASE", "").strip() == "1"
    if release and bind_host not in {"127.0.0.1", "localhost", "::1"}:
        raise SystemExit("Release HTTP MCP must bind to loopback.")

    mcp.settings.host = bind_host
    mcp.settings.port = bind_port
    if bind_host not in {"127.0.0.1", "localhost", "::1"}:
        # DNS-rebinding protection is built for localhost. This is an explicit
        # dev-only bind (release mode is blocked above), so disable the host
        # allowlist rather than guessing which interface address clients use.
        from mcp.server.transport_security import TransportSecuritySettings
        from src.utils.logger import logger

        logger.warning(
            "HTTP MCP bound to non-loopback %s: DNS-rebinding protection disabled. "
            "Do not expose this port beyond a trusted network.",
            bind_host,
        )
        mcp.settings.transport_security = TransportSecuritySettings(
            enable_dns_rebinding_protection=False
        )

    import uvicorn

    app = BearerAuthMiddleware(mcp.streamable_http_app(), token)
    uvicorn.run(
        app,
        host=bind_host,
        port=bind_port,
        log_level=os.getenv("LOG_LEVEL", "info").lower(),
    )


if __name__ == "__main__":
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="Undeletion MCP server")
    parser.add_argument("--http", action="store_true", help="Serve HTTP with Bearer auth instead of stdio")
    parser.add_argument("--host", default=None, help="HTTP bind host (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="HTTP bind port (default 8000)")
    args = parser.parse_args()
    try:
        run_server("http" if args.http else "stdio", host=args.host, port=args.port)
    except SystemExit as exc:
        print(exc, file=sys.stderr)
        raise
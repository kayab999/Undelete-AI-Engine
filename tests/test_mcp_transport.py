"""MCP transport policy: stdio by default, HTTP with Bearer auth only."""

from __future__ import annotations

import asyncio
import json
import logging
import time

import httpx
import pytest

import src.mcp_server as mcp_mod
from src.mcp_server import (
    BearerAuthMiddleware,
    _dump_sanitized,
    _format_response,
    _prune_expired_cache,
    _safe_error,
    _sanitize_filename,
    _sanitize_text,
    _warn_deprecated_auth_token,
    run_server,
)
from src.models.ipc_contracts import RecoveredFileEntry, RecoverResponse


async def _ok_app(scope, receive, send):
    body = b"ok"
    await send(
        {
            "type": "http.response.start",
            "status": 200,
            "headers": [(b"content-length", str(len(body)).encode())],
        }
    )
    await send({"type": "http.response.body", "body": body})


async def _request(app, headers: dict[str, str] | None = None):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        return await client.get("/", headers=headers)


def _call(app, headers=None):
    return asyncio.run(_request(app, headers))


def _response(filename: str) -> RecoverResponse:
    return RecoverResponse(
        healthy_count=1,
        corrupted_count=0,
        unrecoverable_count=0,
        output_dir="/tmp/out",
        manifest_path="/tmp/out/corruption_manifest.json",
        files=[
            RecoveredFileEntry(
                filename=filename,
                type="jpeg",
                integrity=0.9,
                bucket="healthy",
                path=f"/tmp/out/healthy/{filename}",
            )
        ],
    )


def test_bearer_auth_accepts_only_the_configured_token():
    app = BearerAuthMiddleware(_ok_app, "s3cret")

    assert _call(app, {"Authorization": "Bearer s3cret"}).status_code == 200

    missing = _call(app)
    assert missing.status_code == 401
    assert missing.headers["www-authenticate"] == "Bearer"
    assert "s3cret" not in missing.text

    wrong = _call(app, {"Authorization": "Bearer nope"})
    assert wrong.status_code == 401
    assert "nope" not in wrong.text


def test_bearer_auth_rate_limits_per_client_and_still_allows_the_real_token():
    app = BearerAuthMiddleware(_ok_app, "s3cret", max_failures=2, window_sec=60)

    assert _call(app, {"Authorization": "Bearer nope"}).status_code == 401
    assert _call(app, {"Authorization": "Bearer nope"}).status_code == 401
    limited = _call(app, {"Authorization": "Bearer nope"})
    assert limited.status_code == 429
    assert "retry-after" in limited.headers

    # A correct credential is checked before the failure window, so a lockout
    # cannot be used to deny the legitimate caller.
    assert _call(app, {"Authorization": "Bearer s3cret"}).status_code == 200


def test_stdio_never_requires_a_token(monkeypatch):
    monkeypatch.delenv("UNDELETE_MCP_TOKEN", raising=False)
    monkeypatch.setattr(mcp_mod, "MCP_REQUIRE_TOKEN", True)
    seen: dict[str, str] = {}
    monkeypatch.setattr(
        mcp_mod.mcp, "run", lambda transport: seen.setdefault("transport", transport)
    )

    run_server("stdio")

    assert seen == {"transport": "stdio"}


def test_http_refuses_to_start_without_a_token(monkeypatch):
    monkeypatch.delenv("UNDELETE_MCP_TOKEN", raising=False)
    with pytest.raises(SystemExit):
        run_server("http")


def test_release_http_refuses_non_loopback_bind(monkeypatch):
    monkeypatch.setenv("UNDELETE_MCP_TOKEN", "s3cret")
    monkeypatch.setenv("UNDELETE_RELEASE", "1")
    with pytest.raises(SystemExit):
        run_server("http", host="0.0.0.0")


def test_dev_non_loopback_http_starts_without_dns_rebinding_allowlist(monkeypatch):
    import uvicorn

    monkeypatch.setenv("UNDELETE_MCP_TOKEN", "s3cret")
    monkeypatch.delenv("UNDELETE_RELEASE", raising=False)
    monkeypatch.setattr(mcp_mod.mcp, "streamable_http_app", lambda: _ok_app)
    seen: dict = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, **kwargs: seen.update(kwargs))
    original = mcp_mod.mcp.settings.transport_security
    try:
        run_server("http", host="0.0.0.0", port=9999)
    finally:
        mcp_mod.mcp.settings.transport_security = original

    assert seen["host"] == "0.0.0.0"
    assert seen["port"] == 9999


def test_unknown_transport_is_rejected():
    with pytest.raises(ValueError):
        run_server("sse")


def test_sanitize_filename_escapes_controls_and_separators():
    assert _sanitize_filename("evil\nname/../x") == "evil\\x0aname_.._x"
    assert len(_sanitize_filename("a" * 400)) == 255


def test_sanitize_text_caps_length():
    assert _sanitize_text("a" * 5000, max_len=10) == "a" * 10


def test_safe_error_hides_exception_text():
    message = _safe_error("scan", ValueError("/home/carlos/secret allowed roots"))
    assert "ValueError" in message
    assert "/home/carlos" not in message


def test_human_output_escapes_recovered_filenames():
    text = _format_response(_response("evil\nInjected"), "human")
    assert "\nInjected" not in text
    assert "evil\\x0aInjected" in text


def test_json_output_escapes_recovered_filenames():
    payload = json.loads(_dump_sanitized(_response("evil\rInjected")))
    assert payload["files"][0]["filename"] == "evil\\x0dInjected"


def test_deprecated_auth_token_warns_once(monkeypatch, caplog):
    mcp_mod._AUTH_DEPRECATION_WARNED = False
    with caplog.at_level(logging.WARNING, logger="undelete_ai"):
        _warn_deprecated_auth_token("legacy")
        _warn_deprecated_auth_token("legacy")

    messages = [record.message for record in caplog.records]
    assert sum("deprecated" in message for message in messages) == 1


def test_scan_cache_ttl_prunes_expired_entries(monkeypatch):
    monkeypatch.setattr(mcp_mod, "_SCAN_CACHE_TTL_SEC", 1)
    key = "/tmp/expired.img"
    with mcp_mod._CACHE_LOCK:
        mcp_mod._scan_cache[key] = object()
        mcp_mod._scan_cache_times[key] = time.monotonic() - 10
        mcp_mod._scan_cache_dirs.pop(key, None)
    try:
        with mcp_mod._CACHE_LOCK:
            _prune_expired_cache()
        assert key not in mcp_mod._scan_cache
        assert key not in mcp_mod._scan_cache_times
    finally:
        with mcp_mod._CACHE_LOCK:
            mcp_mod._scan_cache.pop(key, None)
            mcp_mod._scan_cache_times.pop(key, None)

# ADR-010 — MCP transport: stdio by default, HTTP opt-in

**Status:** Accepted and implemented (plan task 1.3)

**Date:** 2026-12-05

**Supersedes:** none

**Related:** `docs/security/THREAT_MODEL.md`, `src/mcp_server.py`, `src/cli.py`

## Context

The MCP server is built on the MCP SDK's `mcp.server.fastmcp.FastMCP`. Three facts
matter and one common assumption is wrong:

1. **The SDK already defaults to stdio.** `FastMCP.run(transport="stdio")` is the
   default, and the shipped `undeletion-ai mcp` command therefore did **not** open a
   network port even before this ADR.
2. **The old code still imposed token auth on stdio.** In release/frozen builds,
   `MCP_REQUIRE_TOKEN` was true, and `_check_mcp_auth()` rejected every tool call unless
   `UNDELETE_MCP_TOKEN` was set and passed as the `auth_token` argument of each tool.
   The CLI also refused to start when the token was unset. That was unnecessary for a
   local pipe and pushed a secret into agent tool arguments and transcripts.
3. **The module entry point was the exception.** `python -m src.mcp_server` called
   `mcp.run(transport="sse")`, so a direct invocation did open a network listener.
   That path is now stdio unless `--http` is passed explicitly.
4. **HTTP was not exposed by the CLI.** `mcp` was constructed with host/port, but
   `mcp_instance.run()` was called without a transport, so HTTP was unreachable from
   the shipped command.

The audit’s “HTTP by default” premise is inaccurate for the CLI; the real problems were
**token handling on a stdio transport**, the SSE `__main__` default, and the lack of an
explicit, safe HTTP opt-in.

## Decision

1. **stdio is the default and requires no token.**
   `undeletion-ai mcp` speaks MCP over stdin/stdout, binds no port, and does not read
   or require `UNDELETE_MCP_TOKEN`. The `auth_token` tool argument remains in the
   schema for one deprecation release but is ignored.
2. **HTTP is explicit and authenticated.**
   `undeletion-ai mcp --http [--host 127.0.0.1] [--port 8000]` requires
   `UNDELETE_MCP_TOKEN` and authenticates every request with
   `Authorization: Bearer <token>` at the ASGI layer. The token never appears in a
   tool argument or tool result.
3. **Deprecation, not a flag day.**
   For one release, `auth_token` remains accepted and triggers a one-time warning; it
   has no effect. HTTP callers must use the header. It is removed in v1.2.
4. **HTTP defaults to loopback.**
   Binding to a non-loopback address requires an explicit `--host` plus a token; in
   release mode a non-loopback bind is a startup error. A dev-only non-loopback bind
   logs a warning and disables the localhost DNS-rebinding allowlist, because the
   reachable interface address is not known in advance.

## Transport matrix

| Command | Transport | Network listener | Auth | Token env |
|---|---|---|---|---|
| `undeletion-ai mcp` | stdio | none | none (OS pipe) | ignored |
| `undeletion-ai mcp --http` | HTTP | `127.0.0.1:8000` | `Authorization: Bearer` | required |
| `undeletion-ai mcp --http --host 0.0.0.0` | HTTP | explicit | Bearer + release warning | required |
| tests / dev | stdio | none | none | ignored |

## Consequences

- Default installs have no listening socket and no MCP secret to manage.
- Existing HTTP deployments must add `--http` and send a Bearer header.
- Existing agents that pass `auth_token` keep working for one release with a warning.
- The legacy `_AUTH_FAILURES` list remains only for the deprecated helper; HTTP auth
  uses `BearerAuthMiddleware` with a per-client failure window under a lock.
- **Dependency caveat:** stdio does **not** remove `authlib`, `PyJWT`, or
  `cryptography`. `mcp==1.29.0` requires `pyjwt[crypto]` unconditionally, and
  `fastmcp==3.4.5` pulls `fastmcp-slim[client,server]`, whose `client`/`server` extras
  include `authlib`. Removing those packages requires upstream extras or replacing the
  SDK; do not claim that 1.3 eliminates those advisories.

## Implementation

`src/mcp_server.py`:

```python
def run_server(transport="stdio", host=None, port=None) -> None:
    if transport == "stdio":
        mcp.run(transport="stdio")          # no token, no socket
        return
    token = os.getenv("UNDELETE_MCP_TOKEN", "").strip()
    if not token:
        raise SystemExit("HTTP MCP requires UNDELETE_MCP_TOKEN.")
    if os.getenv("UNDELETE_RELEASE") == "1" and host not in LOOPBACK:
        raise SystemExit("Release HTTP MCP must bind to loopback.")
    app = BearerAuthMiddleware(mcp.streamable_http_app(), token)
    uvicorn.run(app, host=host or "127.0.0.1", port=port or 8000)
```

`BearerAuthMiddleware` checks `Authorization: Bearer <token>` in constant time,
returns 401 without echoing the credential, and applies a per-client 429 window.
`src/cli.py` exposes `--http`, `--host`, `--port`; the default is stdio and never
requires `UNDELETE_MCP_TOKEN`. `python -m src.mcp_server` follows the same default.

Tool signatures keep `auth_token` for one release. Providing it logs a one-time
deprecation warning and has no effect. Errors are sanitised: no `str(e)` with allowed
roots, no raw exception text, no raw filenames. Schema validation errors return only
the exception class. Filenames are length-capped and control characters escaped.

## Acceptance tests

Implemented in `tests/test_mcp_transport.py`:

1. stdio with no token starts and does not require `MCP_REQUIRE_TOKEN`.
2. HTTP without `UNDELETE_MCP_TOKEN` exits non-zero.
3. A wrong/missing Bearer header returns 401 and never echoes the credential.
4. The correct Bearer header reaches the ASGI app.
5. Repeated bad auth returns 429, and the correct token still works.
6. `UNDELETE_RELEASE=1` + non-loopback bind fails closed.
7. Unknown transports are rejected.
8. `auth_token` produces one warning and no effect.
9. Error responses contain only the exception class, never paths.
10. Returned filenames escape `\n`, `\r`, separators, and are capped at 255.
11. Cache TTL pruning runs under the cache lock.

## Rollout

1. **Done:** transport plumbing, tests, README, `USER_MANUAL.md`, deploy checklist.
2. One release with the `auth_token` deprecation warning.
3. Remove `auth_token` and the legacy helper in v1.2.

## Rejected alternatives

- **Header-only auth on the current default.** It fixes transcript leakage but keeps
  a token requirement on a local pipe and does not reduce the default attack surface.
- **Drop FastMCP for a minimal JSON-RPC stdio server.** It would remove transitive
  auth dependencies, but it is a large rewrite and risks tool-schema compatibility.
  Revisit only if 1.3 shows the dependency cluster cannot be fixed upstream.

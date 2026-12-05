# ADR-010 — MCP transport: stdio by default, HTTP opt-in

**Status:** Proposed (plan task 1.3)  
**Date:** 2026-12-05  
**Supersedes:** none  
**Related:** `docs/security/THREAT_MODEL.md`, `src/mcp_server.py`, `src/cli.py`

## Context

The MCP server is built on FastMCP. Two facts matter and one common assumption is wrong:

1. **FastMCP already defaults to stdio.** `FastMCP.run()` uses
   `fastmcp.settings.transport`, whose default is `"stdio"`. The current
   `undeletion-ai mcp` command therefore does **not** open a network port by default.
2. **The current code still imposes token auth on stdio.** In release/frozen builds,
   `MCP_REQUIRE_TOKEN` is true, and `_check_mcp_auth()` rejects every tool call unless
   `UNDELETE_MCP_TOKEN` is set and passed as the `auth_token` argument of each tool.
   The CLI also refuses to start when the token is unset. That is unnecessary for a
   local pipe and pushes a secret into agent tool arguments and transcripts.
3. **HTTP is not exposed by the CLI.** `mcp` is constructed with host/port, but
   `mcp_instance.run()` is called without a transport, so HTTP is not reachable from
   the shipped command.

The audit’s “HTTP by default” premise is incorrect; the real problem is **token
handling on a stdio transport** and the lack of an explicit, safe HTTP opt-in.

## Decision

1. **stdio is the default and requires no token.**
   `undeletion-ai mcp` speaks MCP over stdin/stdout, binds no port, and does not read
   or require `UNDELETE_MCP_TOKEN`. The `auth_token` tool argument is removed from
   stdio tool schemas.
2. **HTTP is explicit and authenticated.**
   `undeletion-ai mcp --http [--host 127.0.0.1] [--port 8000]` requires
   `UNDELETE_MCP_TOKEN` and authenticates every request with
   `Authorization: Bearer <token>` at the ASGI layer. The token never appears in a
   tool argument or tool result.
3. **Deprecation, not a flag day.**
   For one release, `auth_token` remains accepted but ignored in stdio and rejected in
   HTTP with a warning telling the caller to use the header. It is removed in v1.2.
4. **HTTP defaults to loopback.**
   Binding to a non-loopback address requires an explicit `--host` plus a token; in
   release mode a non-loopback bind without a token is a startup error.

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
- `_AUTH_FAILURES` becomes HTTP-only and must be protected by a lock (per-client key,
  not a single global list).
- **Dependency caveat:** stdio does **not** remove `authlib`, `PyJWT`, or
  `cryptography`. `mcp==1.29.0` requires `pyjwt[crypto]` unconditionally, and
  `fastmcp==3.4.5` pulls `fastmcp-slim[client,server]`, whose `client`/`server` extras
  include `authlib`. Removing those packages requires upstream extras or replacing the
  SDK; do not claim that 1.3 eliminates those advisories.

## Implementation sketch

`src/mcp_server.py`:

```python
def check_http_auth(authorization: str | None) -> str | None:
    """Validate a Bearer header. Only used for the HTTP transport."""
    ...

def build_app():
    """Return the FastMCP ASGI app with Bearer middleware."""
    ...

def run(transport: str = "stdio", host: str = "127.0.0.1", port: int = 8000) -> None:
    if transport == "stdio":
        mcp.run(transport="stdio", show_banner=False)
        return
    if not os.getenv("UNDELETE_MCP_TOKEN", "").strip():
        raise SystemExit("HTTP MCP requires UNDELETE_MCP_TOKEN")
    mcp.run(transport="http", host=host, port=port)
```

Tool signatures drop `auth_token` (or keep it `deprecated=True` for one release).
`src/cli.py` exposes `--http/--stdio`, `--host`, `--port`; the default is stdio and it
must not require `UNDELETE_MCP_TOKEN`.

Errors are sanitised before returning: no `str(e)` with allowed roots, no raw
exception text, no raw filenames. Filenames are length-capped and control characters
escaped.

## Acceptance tests

Create `tests/test_mcp_transport.py`:

1. `undeletion-ai mcp` with no token starts in stdio mode and does not bind a socket.
2. In stdio mode, a tool call succeeds with no `auth_token` argument.
3. `--http` without `UNDELETE_MCP_TOKEN` exits non-zero (release and dev).
4. `--http` with a wrong/missing Bearer header returns 401 and does not execute the tool.
5. `--http` with the correct Bearer header executes the tool.
6. A deprecated `auth_token` argument is accepted in stdio with a warning and ignored.
7. Error responses never contain `Allowed roots`, absolute paths, or exception reprs.
8. Concurrent bad-auth requests are rate-limited under a lock (no lost increments).
9. Returned filenames containing `\n`, `\r`, and control characters are escaped.
10. `--http --host 0.0.0.0` without a token fails closed.

## Rollout

1. Land transport plumbing + tests behind the existing command.
2. Update `USER_MANUAL.md`, `README.md`, and `HANDOFF` with stdio/HTTP examples.
3. One release with `auth_token` deprecation warning.
4. Remove `auth_token` and the stdio token path.

## Rejected alternatives

- **Header-only auth on the current default.** It fixes transcript leakage but keeps
  a token requirement on a local pipe and does not reduce the default attack surface.
- **Drop FastMCP for a minimal JSON-RPC stdio server.** It would remove transitive
  auth dependencies, but it is a large rewrite and risks tool-schema compatibility.
  Revisit only if 1.3 shows the dependency cluster cannot be fixed upstream.

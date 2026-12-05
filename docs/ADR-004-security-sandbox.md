# ADR-004: Security Sandbox for File I/O and IPC

**Status:** Accepted (Updated 2026-06-25)  
**Date:** 2026-06-18  
**Deciders:** Systems Engineering  
**Technical Story:** Prevent path traversal, symlink TOCTOU, IPC injection, and worker resource exhaustion.

## Context

The Undeletion AI Engine processes untrusted disk images and writes recovered files to user-specified output directories. Multiple attack vectors exist:

1. **Symlink TOCTOU**: Attacker creates symlink to sensitive location, passes validation, then swaps target before write
2. **Path traversal**: User specifies `../../../etc/passwd` as output directory
3. **IPC RCE**: `pickle.loads()` in worker↔main communication allows arbitrary code execution if queue poisoned
4. **Worker DoS**: Malformed disk image causes worker to consume unlimited RAM/CPU, starving host
5. **Arbitrary file read**: Unvalidated disk image paths can exfiltrate `/etc/shadow`, SSH keys, etc.
6. **Checkpoint escape**: Checkpoint paths bypass output sandbox if not validated

## Decision

### 1. Symlink Resolution Order (Path Validation)

**Rule:** `os.path.realpath()` resolves symlinks **BEFORE** any whitelist validation.

### 2. Whitelist-Based Output Sandbox

Only these roots are writable:
- `$HOME` (with safe subdirs: `undeletion*`, `Documents`, `Desktop`, `Downloads`, `recovered_files`)
- `/tmp` (any subdir)
- `/var/tmp` (any subdir)

Checkpoint files must have parent directories within this sandbox (`validate_checkpoint_path`).

### 3. Read Sandbox for Disk Images

`validate_read_path()` enforces:
- Regular file only (no directories/devices)
- Blocked prefixes: `/etc`, `/root`, `/proc`, `/sys`, `/dev`, etc.
- Allowlist via `UNDELETE_IMAGE_ROOTS` (default: `data/`, project root, `/tmp`, `/var/tmp`)
- Optional max size via `UNDELETE_MAX_IMAGE_SIZE_GB`
- Strict mode toggle: `UNDELETE_STRICT_READ_PATHS` (default: enabled)

### 4. IPC Serialization: orjson on ALL channels

**All** IPC channels (input, output, status, heartbeat) use `orjson` + frame-length prefixing via `SafeSender`/`SafeReceiver`. Input work batches use the `InputBatch` Pydantic contract with base64-encoded block data.

### 5. Worker Resource Limits (RLIMIT)

Configurable via environment:
- `UNDELETE_WORKER_MEM_LIMIT_MB` (default: 8192)
- `UNDELETE_WORKER_CPU_SEC` (default: 1800)
- `UNDELETE_WORKER_NOFILE` (default: 256)
- `UNDELETE_WORKER_NPROC` (default: 4096)
- `RLIMIT_CORE` is fixed at 0.

Image and archive validators add decompression caps:
- `UNDELETE_MAX_IMAGE_PIXELS` (default: 64000000)
- `UNDELETE_MAX_ZIP_UNCOMPRESSED_MB` (default: 4096)
- `UNDELETE_MAX_ZIP_RATIO` (default: 200)
- `UNDELETE_MAX_ZIP_ENTRIES` (default: 100000)
- `UNDELETE_MAGIC_PROBE_BYTES` (default: 1048576)

### 6. MCP Authentication

Superseded by [ADR-010](ADR-010-mcp-transport.md): stdio is the default with no token;
HTTP is opt-in and requires `Authorization: Bearer` backed by `UNDELETE_MCP_TOKEN`.

### 7. Forensic Integrity

Pipeline raises `ScanIncompleteError` if worker death or batch count mismatch occurs during scan. Invalid `BatchResult` payloads fail the scan rather than being silently dropped.

## Consequences

### Positive
- Output path traversal and symlink attacks blocked at validation layer
- IPC injection impossible (orjson + Pydantic on all channels)
- Worker DoS contained by kernel RLIMITs
- Disk image reads restricted to approved roots
- MCP network exposure requires explicit token

### Negative
- Base64 encoding adds ~33% overhead on block data in IPC
- Strict read paths require configuring `UNDELETE_IMAGE_ROOTS` for non-standard image locations
- Worker death fails scan (no silent partial recovery)

### Migration
- `InputBatch` contract added for worker input channel
- `validate_read_path` and `validate_checkpoint_path` added
- MCP tools accept optional `auth_token` parameter

## Testing

`tests/test_security.py` covers:
- Symlink resolution order (5 tests)
- Path whitelist validation (5 tests)
- Read sandbox and checkpoint validation
- Input IPC orjson verification
- Worker RLIMIT env configuration
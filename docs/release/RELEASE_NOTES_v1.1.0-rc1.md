# Release Notes — Undeletion `v1.1.0-rc1`

**Status:** Release candidate (not GA)
**Date:** 2026-10-24
**Prior release:** `v1.0.0` (2026-08-29, tag `8919862`)

`v1.1.0-rc1` is a hardening candidate over `v1.0.0`. It focuses on checkpoint
integrity, MCP authentication/ownership checks, recovery provenance, pipeline
liveness, GUI state correctness, and reproducible release metadata. It does not
change the public CLI/GUI/MCP workflow.

> **GA status:** this candidate is not GA-ready until the changes are committed,
> the working tree is clean, and a full `audit_ga_readiness.py` run emits
> `GA_READY=true` for `v1.1.0-rc1`. Earlier dirty-tree probes are not citable
> release evidence.

---

## Validation snapshot

- **217 tests** collected: **213 core** + **4 destructive**.
- `verify_release.py --skip-tests`: **18/18** checks.
- Full gate probes G1–G8 green on the working tree.
- `ruff` clean; `bandit -ll` reports 0 medium+ findings.
- Clean-tree GA evidence remains pending the release commit.

---

## What changed since v1.0.0

### Checkpoint and resume integrity

- Checkpoint schema advanced to version 2 with `next_block`, image identity, and
  fragment-store validation.
- A checkpoint claiming completion is trusted only after its block count,
  fragment paths, caps, and evidence state are validated; otherwise it refuses
  to resume.
- Image/SHA layout acquisition is fail-closed instead of degrading to a
  synthesized identity.
- Large reporter maps are compacted with zlib/base64 in checkpoints
  (`INLINE_MAP_LIMIT_BLOCKS = 100_000`); legacy `seen_blocks` checkpoints remain
  readable for their frontier.
- Fragment loads fail closed on missing/empty files; fragment paths reject
  traversal, invalid classes, and bad indices.

### Recovery evidence and resource limits

- Recovered entries now carry `source_blocks` provenance.
- PNG label-only candidates require real chunk structure; noise cannot pass on a
  bare label.
- Recovery writes enforce the per-run cap before and during joins, and fragment
  truncation is recorded rather than silently applied.
- `UNDELETE_MAX_RECOVERY_MB` is read at call time so GUI setting changes take
  effect without a restart.

### Pipeline and IPC

- Block results are released in strict ascending order; gaps raise
  `ScanIncompleteError`.
- Arena-reset workers are respawned correctly even while the input queue is
  full; bounded sends keep liveness checks active and prevent shutdown hangs.
- The destructive suite now exercises a real spawned worker arena reset and real
  frame-length rejection for truncated/oversized IPC payloads.

### MCP security

- **MCP now defaults to stdio with no token and no network listener.** HTTP is
  explicit (`mcp --http`) and authenticates every request with
  `Authorization: Bearer` backed by `UNDELETE_MCP_TOKEN`; release builds refuse a
  non-loopback bind. The `auth_token` tool argument is deprecated and ignored.
- A valid token is accepted before failure-lockout accounting, so unrelated bad
  attempts cannot deny a legitimate caller.
- Engine-owned cache cleanup accepts only exact
  `undeletion_scan_[0-9a-f]{16}` directories: direct temp children, real
  directories, non-symlinks, same uid.
- `clear_scan_cache()` no longer replaces module dictionaries, preserving
  consumers' references and test isolation.

### GUI correctness

- GPU enablement is honored through `UNDELETE_ENABLE_GPU`; device selection
  falls back to CPU when CUDA is unavailable.
- The results page handles `FileListingResponse` and refreshes the file list
  after resurrection instead of rendering a stale `RecoverResponse`.
- New scans preflight the output path and parent writability before enabling
  Start.

### Architecture and maintainability

- Retired `src/services/bridge.py` and Manager cap re-exports; canonical repair
  backends live in `src/repair/backends.py`.
- Services now use public cross-service accessors; the layering probe detects
  private access through chains such as `self.m.service._private()`.
- Scoped audit runs (`--gate`, `--cadence`) can no longer emit or print a full
  `GA_READY=true` verdict; dirty trees also block GA readiness.

### Release and supply chain

- Release version, label, notes path, SBOM product version, and lock metadata
  derive from `src/version.py`.
- PyInstaller is pinned (`6.20.0` by default) and Pillow is pinned from
  `requirements.lock`; builds emit SHA-256 checksums and support optional GPG
  signing via `UNDELETE_SIGNING_KEY`.
- SBOM generation adds best-effort license metadata (103 components; 93 with
  license data locally).
- CI adds release verification, SBOM component-set reproducibility, the G8
  claim gate, CodeQL, Dependabot, read-only default permissions, and
  concurrency cancellation.

---

## Allowed claims (v1.1.0-rc1)

- Decision pipeline `classify → cluster → reassemble → triage → [resurrect]`
  with phase separation.
- Phase 1 does not silently auto-repair.
- Checkpoint resume/refusal is explicit; incomplete scans fail loud.
- Recovered outputs carry block provenance and reject candidates without minimum
  format evidence.
- GGUF repair remains optional; rules-only degradation is logged with actionable
  guidance.

## Forbidden claims (v1.1.0-rc1)

Same as `v1.0.0`: no general superiority claims, no file-count headline, no
guaranteed bit-exact reconstruction, no universal-format promise, and no claim
that validator success proves content authenticity.

---

## Known limitations and active leases

| Item | Detail |
| --- | --- |
| **GA-007** (lease, 2026-12-31) | No git remote configured. Operator must add/push. |
| **GA-010** (lease, 2026-12-31) | Remaining destructive targets: SIGKILL mid-reassembly and checkpoint corruption under load. |
| **GA-011** (scheduled) | Services still hold the full Manager (`self.m`); cross-service private calls are now blocked by the layer probe. |
| **LICENSE** | Deferred by operator; the repository has no root LICENSE or `pyproject.toml` license metadata. |

Full detail: [`KNOWN_LIMITATIONS.md`](KNOWN_LIMITATIONS.md),
[`GA_READINESS_AUDIT.md`](../validation/GA_READINESS_AUDIT.md).

---

## Upgrade from v1.0.0

- Public CLI and GUI entry points are unchanged. The MCP command keeps stdio as its
  default and adds `--http/--host/--port`; stdio no longer requires a token.
- Internal importers of `src.services.bridge` must import from
  `src.repair.backends` instead; the compatibility shim is retired.
- Checkpoints are written as schema version 2; version 1 checkpoints remain
  readable.

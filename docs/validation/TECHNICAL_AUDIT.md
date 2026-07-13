# Technical Audit — Undeletion RC1

**Date:** 2026-07-13  
**Scope:** Static review + full pytest + critical path inspection  
**Tag baseline:** `v0.1.0-rc1` (+ post-audit fixes on `main` if committed after)

---

## Executive summary

| Signal | Result |
|--------|--------|
| **pytest** | **122+** (full suite green at audit start; post-fix suite re-run after patches) |
| **ruff** | Unused imports only (F401) — no logic errors reported |
| **Critical bugs found** | 3 high + several medium (see findings) |
| **Critical bugs fixed** | Singleton drop, filename collision, arena respawn, tensor copy, MCP require-token, IPC frame logging, max_fragments, disk free floor, escalate path, GGUF patch length |

**Overall health:** Core design is sound (sandbox, orjson IPC, phase separation). The scan→reassemble path works for multi-block cases. Audit uncovered **silent data loss** for single-block files and **ADR-002 incomplete** (arena exit without respawn). Those are fixed in code; remaining issues are documented below.

---

## Severity legend

| Level | Meaning |
|-------|---------|
| **P0** | Data loss / integrity false confidence / security hole |
| **P1** | Incorrect behavior under realistic load |
| **P2** | Edge case, maintainability, hygiene |
| **P3** | Style / unused imports / docs drift |

---

## Findings

### P0 — FIXED: Single-block fragments discarded

**Where:** `manager.run_reassembly` skipped DBSCAN `cid == -1` (noise).  
**Cause:** `FragmentClusterer` uses `min_samples=2` → isolated blocks are noise.  
**Impact:** Files that fit in one 512-byte block never written to healthy/corrupted/unrecoverable.  
**Fix:** Emit each noise index as a singleton reassembly candidate.

### P0 — FIXED: Recovered filename collisions

**Where:** `fname = f"recovered_{cid}.{effective_type}"`  
**Impact:** Same cluster id across class groups or type inference → overwrite.  
**Fix:** Monotonic `recovered_{seq:04d}_{class}_{tag}.{type}`.

### P1 — FIXED: Arena reset kills scan (ADR-002 incomplete)

**Where:** `ProcessingPipeline.run` treated any dead worker as `ScanIncompleteError`.  
**Impact:** After 10_000 iterations, clean worker exit aborted forensic scans.  
**Fix:** `exitcode == 0` → respawn worker + re-register heartbeat; non-zero still fails loud.

### P1 — FIXED: PyTorch non-writable tensor warning

**Where:** `np.frombuffer` → `torch.from_numpy` without `.copy()`.  
**Impact:** Undefined behavior risk under torch; noisy logs.  
**Fix:** `.copy()` in pipeline, reassembler, clusterer.

### P1 — FIXED: MCP auth optional when token unset

**Where:** `_check_mcp_auth`  
**Fix:** `UNDELETE_MCP_REQUIRE_TOKEN=1` fails closed if token unset. Token match still required when `UNDELETE_MCP_TOKEN` is set. Default remains dev-friendly (open if token unset and require=0).

### P1 — FIXED: IPC invalid frames swallowed as empty

**Where:** `SafeReceiver.recv_timeout` / `recv_nowait`  
**Fix:** Distinguish `queue.Empty` from frame `ValueError`; log invalid frames at ERROR; `recv()` still raises for explicit callers.

### P2 — ACCEPTED: Heartbeat PID after respawn

Monitor removes old PID and registers new; dead-set filters live PIDs. Residual late-heartbeat race is low; no further change.

### P2 — FIXED: `max_fragments` truncates large files silently

**Fix:** `UNDELETE_MAX_FRAGMENTS` (default 100) + warning log when truncating.

### P2 — FIXED: Disk full check too aggressive

**Fix:** Require `max(MIN_FREE_DISK_MB, planned_fragment_estimate/4)` free — not the full recovery cap. Cap still enforced incrementally while writing.

### P2 — FIXED: Cloud escalate writes beside source file

**Fix:** Write under sibling `resurrected/` bucket when source lives in triage dirs; always sandbox-validated.

### P2 — FIXED: GGUF `apply_patch` length mismatch

**Fix:** Clamp/pad patches to exact `patch_len` (preserve layout); validator gate unchanged.

### P3 — FIXED (hygiene this pass)

- Ruff F401/F841/E402 cleaned in touched files.  
- Models `*.pth` still gitignored (by design).

---

## Security posture (re-check)

| Control | Status |
|---------|--------|
| Output sandbox (symlink-first realpath) | OK |
| Read sandbox + blocked prefixes | OK |
| No pickle IPC | OK |
| Frame-length prefix | OK |
| Worker RLIMIT | OK |
| Scan fail-loud on worker death (non-zero) | OK |
| MCP token | Soft by default; fail-closed with `UNDELETE_MCP_REQUIRE_TOKEN=1` |
| Phase 1 no silent GGUF | OK |

---

## Test evidence

```bash
export PYTHONPATH=$(pwd)
source .venv/bin/activate
pytest tests/ -q
# Expect: all passed
pytest tests/test_audit_fixes.py::test_singleton_noise_fragments_are_emitted -q
```

---

## Residual risk score (subjective)

| Area | Before audit fixes | After |
|------|-------------------|--------|
| Correctness (small files) | Weak | Improved |
| Long scan stability | Weak (arena) | Improved |
| Security | Strong | Strong (MCP soft auth remains) |
| Maintainability | Good | Good |

**Ship readiness:** RC1 remains usable for lab/agent workflows. Do **not** treat as validated against PhotoRec. Prefer re-tag after these fixes land on git.

---

## Recommended next hardening (ordered)

1. Expand case packs (single-block, multi-type collision, long-scan arena).  
2. Optional peer tool slot under BENCHMARK_PROTOCOL.  
3. Production deploy checklist: set `UNDELETE_MCP_TOKEN` + `UNDELETE_MCP_REQUIRE_TOKEN=1`.  

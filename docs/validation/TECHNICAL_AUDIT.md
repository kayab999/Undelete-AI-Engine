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
| **Critical bugs found** | 3 high, several medium/low |
| **Critical bugs fixed in this pass** | Singleton drop, filename collision, arena non-respawn, non-writable tensor |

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

### P1 — OPEN: MCP auth optional when token unset

**Where:** `_check_mcp_auth` — empty `UNDELETE_MCP_TOKEN` allows all tools.  
**Impact:** Accidental open MCP if host binds beyond localhost.  
**Mitigation:** Docs + default `UNDELETE_MCP_HOST=127.0.0.1`.  
**Recommendation:** Fail closed in production mode (`UNDELETE_MCP_REQUIRE_TOKEN=1`) — not implemented this pass.

### P1 — OPEN: IPC invalid frames swallowed as empty

**Where:** `SafeReceiver.recv_timeout` / `recv_nowait` catch all exceptions → `None`.  
**Impact:** Poisoned frame looks like empty queue; may delay detection until batch count mismatch.  
**Status:** Eventually fails with `ScanIncompleteError` — acceptable but noisy. Prefer logging on `ValueError` from frame parse.

### P2 — OPEN: Heartbeat PID vs process object after respawn

**Status:** Monitor removes old PID and registers new; dead-set filters live PIDs.  
**Residual risk:** Race if heartbeat from dying process arrives late — low.

### P2 — OPEN: `max_fragments=100` truncates large files

**Where:** `Reassembler.reassemble_file`  
**Impact:** Heavily fragmented files may lose tail blocks.  
**Recommendation:** Config env `UNDELETE_MAX_FRAGMENTS` + log when truncating.

### P2 — OPEN: Disk full check uses max recovery size, not free-relative plan

**Where:** Requires `free >= MAX_RECOVERY_SIZE_MB` even for tiny jobs.  
**Impact:** False refusal on small disks with small images.  
**Recommendation:** Scale check to image size or remaining work.

### P2 — OPEN: Cloud escalate writes beside source file

**Where:** `escalate_repair` → `path.with_suffix(".escalated...")`  
**Impact:** OK if source is under sandbox; surprising for operators. Prefer `still_broken/` or explicit out dir.

### P2 — OPEN: GGUF `apply_patch` length mismatch

**Where:** Patch byte length may not equal `patch_len`.  
**Impact:** File size drift; usually gated by validator. Keep validator gate mandatory.

### P3 — Hygiene

- Ruff F401 unused imports (partially cleaned).  
- Broad `except Exception: pass` in cleanup paths — intentional resilience, but hides bugs.  
- Models `*.pth` gitignored — environment must supply weights.  
- Commercial claims vs evidence still constrained by protocol.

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
| MCP token | Soft (optional) — see P1 |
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

1. Commit + retag post-audit fixes (`v0.1.0-rc1.1` or amend policy).  
2. MCP require-token flag.  
3. Log IPC frame validation failures.  
4. Configurable max fragments.  
5. Expand case packs (single-block, multi-type collision scenarios).  

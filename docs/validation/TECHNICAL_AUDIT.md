# Technical Audit — Undeletion RC1

**Date:** 2026-07-13 (updated: all findings closed)  
**Scope:** Static review + full pytest + critical path inspection + residual hardening  
**Baseline:** `v0.1.0-rc1` + follow-up fix commits on `main`

---

## Executive summary

| Signal | Result |
|--------|--------|
| **pytest** | **128 passed** (post full fix pass) |
| **ruff** | Clean (`ruff check src/ tests/`) |
| **Audit findings** | **All P0–P2 closed** (P2 heartbeat residual accepted as low risk) |

**Overall health:** Production-lab ready for local-first reconstruction workflows. Not a PhotoRec replacement; evidence packs still limited.

---

## Findings (closed)

| Sev | Issue | Status |
|-----|-------|--------|
| P0 | Single-block / DBSCAN noise dropped | **FIXED** — contiguous noise runs + singletons |
| P0 | Filename collisions `recovered_{cid}` | **FIXED** — unique seq names |
| P1 | Arena reset abort (no respawn) | **FIXED** — exitcode 0 respawn |
| P1 | Non-writable torch tensors | **FIXED** — `.copy()` (incl. genetic) |
| P1 | MCP open without token | **FIXED** — `UNDELETE_MCP_REQUIRE_TOKEN` |
| P1 | IPC poison silent | **FIXED** — log + empty vs invalid |
| P2 | max_fragments silent | **FIXED** — env + log (beam + genetic) |
| P2 | Disk free required = full cap | **FIXED** — min floor + estimate |
| P2 | Escalate beside source | **FIXED** — `resurrected/` sandbox |
| P2 | GGUF patch length drift | **FIXED** — clamp/pad to `patch_len` |
| P2 | Worker WARNING aborts scan | **FIXED** — only FATAL aborts |
| P2 | Empty disk image mmap crash | **FIXED** — explicit ValueError |
| P2 | Missing fragment silent empty | **FIXED** — warning log |
| P2 | Heartbeat after respawn | **ACCEPTED** — low residual risk |
| P3 | Ruff / CLI naming | **FIXED** |

---

## Security posture

| Control | Status |
|---------|--------|
| Output sandbox (symlink-first) | OK |
| Read sandbox + blocked prefixes | OK |
| No pickle IPC | OK |
| Frame-length prefix + invalid log | OK |
| Worker RLIMIT | OK |
| Scan fail-loud (non-zero exit / FATAL) | OK |
| MCP token | Soft default; fail-closed with `UNDELETE_MCP_REQUIRE_TOKEN=1` |
| Phase 1 no silent GGUF | OK |

---

## Env knobs (ops)

| Variable | Default | Role |
|----------|---------|------|
| `UNDELETE_MCP_REQUIRE_TOKEN` | `0` | Fail closed if token unset |
| `UNDELETE_MCP_TOKEN` | unset | Shared secret |
| `UNDELETE_MAX_FRAGMENTS` | `100` | Beam/genetic fragment cap |
| `UNDELETE_MIN_FREE_DISK_MB` | `64` | Free-space floor |
| `UNDELETE_MAX_RECOVERY_MB` | `500` | Incremental write cap |

---

## Verify

```bash
export PYTHONPATH=$(pwd)
source .venv/bin/activate
ruff check src/ tests/
pytest tests/ -q
```

---

## Remaining product work (not bugs)

1. More sealed case packs (single-block, multi-type, long scan).  
2. Optional PhotoRec peer under BENCHMARK_PROTOCOL.  
3. Deploy checklist: token + require-token + localhost bind.  

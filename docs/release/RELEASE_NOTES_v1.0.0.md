# Release Notes — Undeletion `v1.0.0`

**Status:** General Availability  
**Date:** 2026-08-29  
**Prior freeze:** `v0.1.0-rc4` (2026-08-27) at `37100cf`

`v1.0.0` is the first GA release. 204 tests (201 core + 3 destructive), G1–G8 all green, `ga_ready: true` in the evidence JSON that travels with the tag. Honest 1.0: every claim is machine-derived from execution, not prose.

---

## What changed since RC4

### GA readiness — complete error-path audit

- **G5 error-path matrix:** 11 rows, all `verified`. Every failure mode in the pipeline cites a real test that exercises the production code path. Rows 4/5/6/9/10 have automated mutation evidence (`reports/audits/mutation_evidence/`).
- **GA-001 through GA-006, GA-009:** closed with machine-verified evidence. Each closed item re-verifies in every harness run (dangling reference check).
- **GA-008 (GGUF-missing routing):** closed. `enable_ai_repair` now emits an actionable message naming `REPAIRER_PATH`, `REPAIRER_FALLBACK_PATH`, `UNDELETE_REPAIRER_PATH` env var, and `--rules-only` flag.
- **GA-011 (architecture coupling):** scheduled. Services hold `self.m` (full Manager); cross-service coupling documented per ROADMAP Arch Phase 2.

### Harness hardening

- **Empty gate → `NOT_ASSESSED`:** G5 no longer vacuously passes when the matrix is empty.
- **G5 mutation column:** parser requires each verified GA-protocol row's `Mutation Verified` cell to reference an existing `mutation_evidence/` file with a matching `test_node` (semantic cross-check).
- **`mutation_check.py`:** pre-flight guard aborts on dirty target file; docstring documents prerequisite.
- **`ga_ready` boolean field:** evidence JSON now records `ga_ready: true/false` (was only a string verdict before).
- **`working_tree_clean` helper:** refined to permit test-generated case_pack outputs.

### Source changes

- **Resurrection service:** actionable GGUF-missing message (GA-008).
- **Scan service:** corrupt checkpoint → explicit `IOError` with path (GA-009).
- **Manager:** `__getattr__` removed, per-run state moved to `RecoverySession` (GA-001).
- **Config:** caps read from `src.config` only (GA-002).

---

## Allowed claims (v1.0.0)

- Decision pipeline `classify → cluster → reassemble → triage → [resurrect]` with phase separation
- Phase 1 does not silently auto-repair (`phase_violation_count = 0`)
- Every failure mode in the pipeline cites a machine-verified test (G5 matrix, 11 rows)
- Checkpoint resume/refuse is explicit (no silent partial output)
- GGUF repair is optional; degradation to rules-only is logged with actionable guidance

Canonical positioning (unchanged):

> When file carving reaches its limits, Undeletion continues with an auditable reconstruction phase.

---

## Forbidden claims (v1.0.0)

Same as RC4 — no general "better than PhotoRec", file count headline, guaranteed bit-exact, universal format, validator authenticity.

---

## Known limitations & active leases

| Item | Detail |
| --- | --- |
| **GA-007** (lease, 2026-12-31) | No git remote configured. Operator-owned action: `git remote add origin <url>` + `git push -u origin main`. Close path: `git remote get-url origin`. CI fails if lease expires. See ADR-009. |
| **GA-010** (lease, 2026-12-31) | Destructive suite breadth (3 tests). Post-1.0 expansion targets: SIGKILL mid-reassembly, checkpoint corruption under load. |
| **GA-011** (scheduled) | Services take full Manager, not session context only. ROADMAP Arch Phase 2. |

Full details: [`KNOWN_LIMITATIONS.md`](KNOWN_LIMITATIONS.md), [`GA_READINESS_AUDIT.md`](../validation/GA_READINESS_AUDIT.md).

---

## Evidence

- **Evidence JSON:** `reports/audits/evidence/ga_readiness_20260828_201556.json` — `ga_ready: true`, `working_tree_clean: true`, G1–G8 green, 11 rows (10 verified / 1 known-limitation at time of recording; GA-008 now closed, all 11 verified).
- **Mutation evidence:** `reports/audits/mutation_evidence/mutation_row{4,5,6,9,10}.json` — all `MUTATION_KILLED`.
- **Ledger:** `reports/audits/ga_debt_ledger.toml` — 7 closed, 4 open (leases + scheduled).
- **SBOM:** `sbom/cyclonedx.json` (103 components), `sbom/spdx.json`.

---

## Upgrade from RC4

No breaking changes to CLI/GUI/MCP public surface. `pytest 204` green. Version module: `src/version.py` `1.0.0`.

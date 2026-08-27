# Architecture Technical Audit — Undeletion RC2

**Date:** 2026-07-30  
**Scope:** Structural architecture of `src/` (layers, coupling, cycles, dead code, god modules)  
**Authority for product/security release-readiness:** still RC2 gates in [`docs/validation/TECHNICAL_AUDIT.md`](../../docs/validation/TECHNICAL_AUDIT.md)  
**Related:** ADR-006 (positioning), ADR-007 (manager/services), scale spike, peer-handoff

This audit is **architecture maintainability**, not a re-litigation of closed P0 resource bugs.

---

## 1. Method

| Method | Result |
| --- | --- |
| Module inventory | **63** Python files under `src/` |
| Static import graph (`src.*` only) | **151** directed edges |
| Strongly connected components | **2** cycles (below) |
| Layer rules | **1** hard violation (`repair` → `services`) |
| LOC hotspots | `pipeline.py` ~431, `cli.py` ~441, `reassembly_service.py` ~347, `manager.py` ~284 |
| Fan-in hubs | `logger`, `config`, `ipc_contracts`, `manager`, `security`, `validators` |
| Static checks | `ruff check src/` clean at audit time |
| Import smoke | `UndeletionManager` + validator registry load successfully |

Severity key:

| Sev | Meaning |
| --- | --- |
| **A0** | Structural correctness risk (latent failure modes) |
| **A1** | Coupling debt / bug magnet |
| **A2** | Hygiene, naming, dead/latent modules |
| **A3** | Documentation drift |

---

## 2. Target architecture (as designed)

```text
Entrypoints:  cli / gui / mcp
      │
      ▼
UndeletionManager (facade)          ← ADR-007
      │
      ├── ScanService
      ├── ReassemblyService
      ├── ResurrectionService
      └── AuditService
      │
      ▼
utils  (pipeline, IPC, security, validators, …)
models (classifier, sequencer, ipc_contracts)
repair (rules Layer 0, resurrection_bridge Layer 1)
```

**Product law (ADR-006):** Pipeline > Model; Phase 1 no silent repair; Phase 2 explicit.

### What is healthy (do not “fix”)

- Entrypoints depend on **Manager only** (CLI / GUI / MCP) — correct boundary  
- Shared DTOs in `src/models/ipc_contracts.py`  
- Path sandbox concentrated in `src/utils/security.py`  
- Phase separation enforced in protocol quality gates  
- ADR-006 / ADR-007 exist and match intent  
- RC2 `verify_release` / ruff / bandit gates exist  

---

## 3. Findings

### A1-1 — Session bag + Manager ↔ phase-services cycle

**Severity:** A1  

**Evidence — import SCC:**

```text
src.services.manager
  ↔ scan_service
  ↔ reassembly_service
  ↔ resurrection_service
  ↔ audit_service
```

Import of Manager from services is under `TYPE_CHECKING` only; **runtime** coupling is `self.m` holding the full facade.

**Cross-service private calls (via `self.m`):**

| Caller | Target |
| --- | --- |
| `reassembly` | `audit._recover_response_path`, `audit.build_corruption_manifest`, `scan._load_fragment` |
| `audit` | `reassembly._get_recover_response` |
| `resurrection` | `audit._manifest_path`, `build/get_corruption_manifest` |

**Risk:** Services are not unit-testable without Manager; private methods become the integration API; every extract reintroduces shims.

**Note:** Intentional under ADR-007 (behavior-preserving split). Still a **first-class remediation target**, not finished architecture.

---

### A1-2 — Compatibility shims / monkeypatch surface

**Severity:** A1  

**Evidence:**

- `manager.py` re-exports caps + `get_validator` for historical test patches  
- `scan_service` resolves fragment caps via `src.services.manager.*` so tests can monkeypatch the facade module  
- `resurrection_service.get_validator` indirection → `manager.get_validator`  

**Risk:** Dual import paths; patches miss production path; tests encode facade structure instead of contracts.

---

### A1-3 — Import cycle: `validators` ↔ `validator_registry`

**Severity:** A1  

**Evidence:**

- `validator_registry` imports `FileValidator` from `validators`  
- `validators.get_validator()` lazy-imports `registry` from `validator_registry`  
- Module-level `registry = ValidatorRegistry()` → **import-time side effects** (plugin load, `sys.path.append`, optional `mkdir`)

**Risk:** Import-order fragility; global singleton hard to reset; plugins load as a side effect of first validation.

---

### A1-4 — Layer violation: `repair` → `services`

**Severity:** A1  

**Evidence:** `src/repair/resurrection_bridge.py` imports `src.services.bridge` (`ModelBackend`, `RepairBridge`).

**Risk:** Domain package `repair` depends on orchestration package `services`; wrong dependency direction for a pure repair library.

**Direction fix:** Move backends to e.g. `src/repair/backends.py` (or `src/models/backends.py`); both `services` and `resurrection_bridge` depend on that.

---

### A1-5 — God modules (review risk)

**Severity:** A1  

| Module | LOC (approx) | Issue |
| --- | ---: | --- |
| `src/utils/pipeline.py` | 431 | Workers + IPC + heartbeat + fragment path — high blast radius |
| `src/cli.py` | 441 | Commands + orchestration + UI entry |
| `src/services/reassembly_service.py` | 347 | Score, write, triage, evidence, audit side-effects |
| `src/services/manager.py` | 284 | Facade + session state + shims |

---

### A1-6 — Inconsistent I/O atomicity

**Severity:** A1 (integrity consistency)  

**Evidence:**

- Recovered candidates: `write_atomic` in reassembly  
- Fragment store: `path.write_bytes` in `scan_service._save_fragment`  

**Risk:** Crash mid-scan can leave partial fragment files; weaker than the P2 integrity story for recovered outputs.

---

### A2-1 — Naming collision: dual “bridge” and dual “triage”

**Severity:** A2  

| Name | Path | Role |
| --- | --- | --- |
| GUI bridge | `src/gui/bridge.py` | Qt worker threads |
| Services bridge | `src/services/bridge.py` | LLM backends |
| Resurrection bridge | `src/repair/resurrection_bridge.py` | Phase 2 GGUF wrapper |
| TriageFilter | `src/utils/triage.py` | Entropy prefilter (scan) |
| TriageRouter | `src/services/triage_router.py` | Integrity → bucket |

**Risk:** Onboarding confusion; ambiguous “triage” in docs and reviews.

---

### A2-2 — Dynamic / script-only / latent modules

**Severity:** A2  

| Module | Status |
| --- | --- |
| `src.validators.pdf_validator` | Dynamic plugin (0 static fan-in) — OK if documented |
| `src.data.corruptor` | Seal/e2e tooling — OK |
| `src.data.dataset_generator` | Training script tooling — OK if marked |
| `metadata_scraper.MFTScraper` | Heuristic FILE scan; not deep in recover evidence graph — **latent / experimental** |

---

### A2-3 — Global plugin registry side effects

**Severity:** A2  

`ValidatorRegistry()` at import mutates `sys.path`, may create plugin directory, logs loads. Acceptable for app process; poor for pure unit isolation.

---

### Architecture-adjacent residuals (not reopening closed P0s)

| Topic | Status |
| --- | --- |
| Cluster truncation (`MAX_FRAGMENTS`) | Log-only; no structured `cluster_truncations` audit artifact |
| IPC base64 | Latent scale debt (deferred by scale spike) |
| Checkpoint JSON list | Deferred; small on measured spike |
| MFT scraper | Not integrated as reconstruction evidence feed |

---

## 4. Import-graph notes

### Cycles

1. **Manager/services SCC** — architectural (session bag); services use `TYPE_CHECKING` for Manager type; runtime is `self.m`.  
2. **validators ↔ validator_registry** — fixable without product change.

### Recommended dependency direction (to enforce)

```text
entrypoints → services.manager → phase services → utils | models | repair
repair  ↛ services
utils   ↛ services | gui | entrypoints
models  ↛ services | gui
config  ↛ services
```

---

## 5. Remediation plan

### Phase 0 — Document (this report) — **no behavior change**

- [x] Publish this audit  
- [x] Link from TECHNICAL_AUDIT, ADR-007 follow-ups, ROADMAP, KNOWN_LIMITATIONS, DEVELOPMENT_GUIDE  

### Phase 1 — Dependency hygiene (low risk)

| Work | Acceptance |
| --- | --- |
| Move LLM backends to `src/repair/backends.py` | `repair` does not import `services.bridge` |
| `services/bridge.py` re-exports only | Backward-compatible import path |
| `validator_base` + lazy registry; no `sys.path.append` | No module-top cycle; `reset_registry_for_tests` |
| Architecture import checks | `tests/test_architecture_hygiene.py` |

**Status:** implemented on branch `arch/phase1-hygiene` (post `v0.1.0-rc2` tag).

Post-hygiene functional audit (checkpoint resume, MCP cache, Docker, GUI): [`RC3_AUDIT_AND_OPENCODE_HANDOVER.md`](RC3_AUDIT_AND_OPENCODE_HANDOVER.md). Architecture Phase 2 (`RecoverySession`) stays **after** `v0.1.0-rc3` correctness.

**Residual after Phase 1 (A1-2):**

```text
A1-2 residual: test-only Manager shims remain
  (get_validator / caps re-export for historical monkeypatches).
Production layer edges A1-3 / A1-4 / A2-3 addressed.
Full shim removal planned with RecoverySession in Phase 2.
```

### Phase 2 — `RecoverySession` / context object (medium, behavior-preserving)

- Session holds paths, `active_groups`, reporters, models, triage_router, diagnostics  
- Services take Session, not full Manager  
- Ports: `FragmentStore`, `ArtifactStore` (recover_response / manifest)  
- Retire monkeypatch re-exports gradually  

**Acceptance:** No services→manager import need; public CLI/GUI/MCP API unchanged; protocol packs green.

### Phase 3 — Integrity + observability

- Atomic `.fragments` writes  
- Structured cluster truncation audit artifact  
- Caps only via `config` (tests patch config)  

### Phase 4 — Optional modularization

- Split `pipeline.py` / thin `cli.py`  
- Plugin ADR for validators/format rules  
- MFT: integrate as evidence or mark experimental  

---

## 6. Suggested PR sequence

| PR | Title | Risk |
| --- | --- | --- |
| PR-A | `docs: architecture audit RC2 + remediation backlog` | None |
| PR-B | `arch: backends out of services; validator registry cycle` | Low |
| PR-C | `arch: RecoverySession; reduce service cross-calls` | Medium |
| PR-D | `integrity: atomic fragments + truncation audit` | Medium |
| PR-E | `refactor: split pipeline/cli hotspots` | Medium–High |

Do not combine PR-C with product features.

---

## 7. Verification gates (every remediation PR)

```bash
export PYTHONPATH=$(pwd)
export QT_QPA_PLATFORM=offscreen
ruff check src/ tests/
bandit -c bandit.yaml -r src/ -ll
python3 -m pytest tests/ --ignore=tests/destructive -q
```

If scan/reassembly touched:

```bash
python3 scripts/run_benchmark_protocol.py --case txt-header-wipe-contig-v1 --rules-only
python3 scripts/run_benchmark_protocol.py --case mixed-noise-v1 --rules-only
```

---

## 8. Explicit non-goals

- Binary checkpoint / shared-memory IPC (scale spike deferred)  
- Emergency cluster-policy product PR  
- PhotoRec as dependency or CI peer  
- Marketing / superiority claims  

---

## 9. Summary

Undeletion’s **entrypoints and product laws are sound**. The main architecture debt is the **Manager session bag** (A1-1/A1-2), plus **layer and registry hygiene** (A1-3/A1-4), **god modules** (A1-5), and **fragment atomicity** (A1-6).  

Remediation should stay **measure → document → small hygiene → session extract**, preserving RC2 claim discipline and protocol greenness.

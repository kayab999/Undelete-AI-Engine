# ADR-007 — Manager as facade; phase services

**Status:** Accepted (2026-07-30)  
**Context:** `UndeletionManager` had grown to ~1000 LOC (scan, reassembly, lock, resurrect, audit). Hardening and evidence sprints made further growth risky for reviews and contributions.

## Decision

Keep **`UndeletionManager` as the public orchestrator** (CLI/GUI/MCP stable API) and move phase logic into:

| Service | Responsibility |
|---------|----------------|
| `ScanService` | Scan pipeline, fragments, checkpoints, map, image metadata |
| `ReassemblyService` | Cluster/reassemble/triage write, recover_response |
| `ResurrectionService` | Phase 2 rules/GGUF, batch, escalate |
| `AuditService` | Manifests, listings, recovery report |
| `phase_common` | Lock nesting helper, class map, artifact filenames |

Session state (paths, models, `active_groups`, reporters) remains on the Manager instance; services hold `self.m`.

## Non-goals

- No intentional product behavior change
- No API renames for external callers
- No plugin boundary yet (future ADR)

## Consequences

- Smaller review units; clearer phase ownership
- Compatibility shims for private helpers used by tests (`_save_state`, module-level patch targets)
- Further splits (IPC scale, plugins) can hang off services without growing the facade
- **Runtime session bag:** each phase service holds `self.m` (full Manager). Import of Manager is `TYPE_CHECKING`-only, but **cross-service private calls** (`reassembly` → `audit` / `scan`, etc.) form a maintainability cycle documented in [`reports/audits/ARCHITECTURE_AUDIT_RC2.md`](../reports/audits/ARCHITECTURE_AUDIT_RC2.md) (finding **A1-1**).

## Follow-ups (architecture remediation)

Ordered; behavior-preserving unless stated:

1. **Dependency hygiene (Phase 1):** move LLM backends out of `services/bridge.py` so `repair` does not import `services` (A1-4); break `validators` ↔ `validator_registry` cycle (A1-3); lazy registry without `sys.path` mutation (A2-3).
2. **RecoverySession / context (Phase 2):** extract session state from Manager into an explicit context object; services take Session, not full Manager; replace private cross-service calls with `FragmentStore` / `ArtifactStore` ports; retire monkeypatch re-exports on Manager (A1-2).
3. **Integrity consistency (Phase 3):** atomic `.fragments` writes (A1-6); structured cluster-truncation audit artifact.
4. **Optional (Phase 4):** split `pipeline.py` / thin `cli.py`; plugin ADR; decide MFT scraper (integrate vs experimental).

**Dependency direction rule:**

```text
entrypoints → manager → phase services → utils | models | repair
repair ↛ services
utils  ↛ services | gui | entrypoints
```

Do not grow the facade with new product features; hang them on services or Session ports after Phase 2.

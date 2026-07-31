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

# ADR-008: RecoverySession — Context Object for Recovery

**Status:** Accepted  
**Date:** 2026-08-27  
**Deciders:** Product + Systems Engineering  
**Context:** Architecture audit RC2 A1-1/A1-2 session bag + manager/services cycle.

## Context

`UndeletionManager` accumulated per-run state (`active_groups`, `output_dir`, `reporter`, `forensic_reporter`, models, routers) as a “session bag”. Phase services (`ScanService`, `ReassemblyService`, etc.) accessed it via `self.m` holding the full facade:

```
UndeletionManager ↔ ScanService ↔ ReassemblyService ↔ AuditService
```

- Import cycle via `TYPE_CHECKING` only, but runtime coupling via `self.m` containing the whole manager.
- Cross-service private calls via `self.m` (`reassembly → audit._recover_response_path`, `audit → reassembly._get_recover_response`).
- Tests monkeypatched `src.services.manager.MAX_FRAGMENT_COUNT` etc. instead of `src.config`.

This made services untestable without a full manager and turned private methods into the integration API.

ADR-007 introduced the behavior-preserving service split; ADR-008 completes it with a context object.

## Decision

### 1. RecoverySession

New `src/services/session.py:RecoverySession` dataclass holds per-recovery context:

- Paths / models: `classifier_path`, `sequencer_path`, `output_dir`, `degraded_mode`
- Classification / reassembly state: `class_map`, `active_groups`, `reporter`, `forensic_reporter`
- Models / routers: `clusterer`, `reassembler`, `triage_router`, `diagnostics`, `repair_bridge`, `resurrection_bridge`
- Ephemeral: `_gui_cancel_token`, `_last_recover_response`

`Manager` owns a `session: RecoverySession` and delegates `active_groups`, `output_dir`, `reporter`, etc. via properties + `__getattr__` so `manager.active_groups` still works (backward compat). Public API (`run_scan`, `run_full_recovery`, etc.) unchanged for CLI/GUI/MCP.

### 2. Ports

`src/services/ports.py`:

- `FragmentStore` (`FilesystemFragmentStore`) — `.fragments/<class>/<block>.bin` atomic via `write_atomic`
- `ArtifactStore` (`FilesystemArtifactStore`) — `recover_response.json`, `corruption_manifest.json`

Session exposes `fragment_store()` / `artifact_store()` so services can depend on `Session` + ports, not on `Manager`.

Services now store `self.session = getattr(manager, "session", manager)` and may use `self.session` directly. Existing `self.m.*` accesses still work via Manager delegation, so no test break.

### 3. Compatibility shims

- `src/services/manager.py` still re-exports `MAX_FRAGMENT_*`, `get_validator` for historical `monkeypatch` paths. New code should patch `src.config` or `src.services.session`.
- `ScanService._save_fragment` now `write_atomic` via `FilesystemFragmentStore` (P2-1 already).
- No change to CLI/GUI/MCP public surface.

### 4. Future

- Gradually retire `manager.*` re-exports; tests will patch `config` or inject a `Session` without `Manager`.
- Split `pipeline.py` god module and `cli.py` hotspot (A1-5) in later PRs — out of this ADR.

## Consequences

- **Positive:** Services testable with a lightweight `RecoverySession` (no full manager), reduced import cycle, explicit per-run state, ports ready for `FragmentStore`/`ArtifactStore` evolution.
- **Negative:** Temporary dual path (`manager.*` + `session.*`) until shims removed; one more indirection.
- **Verification:** `pytest 192 passed`, `benchmark txt-header-wipe-contig-v1 + mixed-noise-v1` green, `ruff` clean. No change to `phase_violation_count` or triage.

## Related

- ADR-007 (manager/services split)
- ARCHITECTURE_AUDIT_RC2.md A1-1/A1-2
- `reports/audits/RC3_AUDIT_AND_OPENCODE_HANDOVER.md` Phase 5

## Alternatives considered

- **Pass Manager everywhere:** Rejected — keeps A1-1 cycle and test coupling.
- **Full DI container:** Rejected — overkill for current size; Session + ports is minimal.
- **Immediate deletion of shims:** Rejected — would break existing `monkeypatch` tests; phased retirement.

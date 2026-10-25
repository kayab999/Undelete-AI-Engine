## Summary

Phase 1 architecture hygiene.

Low-risk structural cleanup. No intended product behavior change.

## Architecture audit findings addressed

- A1-3: validators ↔ validator_registry import cycle
- A1-4: repair → services.bridge layer violation
- A2-3: global registry with sys.path side effects

## Changes

- Add canonical backend layer in `src/repair/backends.py`
  - ModelBackend
  - Local backend
  - Cloud backend
  - RepairBridge
- Retire `src/services/bridge.py`; import backends from `src/repair/backends.py`
- Remove repair dependency on services.bridge
- Introduce validator_base and lazy validator registry
- Remove sys.path mutation from registry path
- Add architecture hygiene tests

## Not changed

- CLI public behavior
- GUI public behavior
- MCP public behavior
- output buckets
- manifests
- phase separation
- RecoverySession
- FragmentStore / ArtifactStore ports
- atomic fragments
- cluster truncation audit
- IPC
- checkpoint

## Residual

- Manager test shims remain for now.
- Tracked as residual A1-2.
- Full removal planned in Phase 2 with RecoverySession.

## Verification

- pytest: 189 passed (non-destructive suite)
- ruff: clean on touched modules
- architecture import checks: pass

## Risk

Low.

No intended behavior change.
No public API change.

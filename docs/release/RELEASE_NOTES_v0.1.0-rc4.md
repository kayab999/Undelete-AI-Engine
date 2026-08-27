# Release Notes — Undeletion `v0.1.0-rc4`

**Status:** Release Candidate 4 (lab / specialist + architecture RC)  
**Date:** 2026-08-27  
**Prior freeze:** `v0.1.0-rc3` (2026-08-27) at `f51c37e`

RC4 is **architecture + correctness** RC: `RecoverySession` context object (A1-1) on top of RC3's checkpoint/pipeline/Docker/GUI/integrity fixes. Still lab / specialist, not consumer GA.

### Release-readiness supersession

| Snapshot | Tests / gate | Use for ship? |
| --- | ---: | --- |
| RC3 `verify_release.py` | **192 passed** · **19/19 PASS** | Historical — RC3 correctness |
| **RC4 `verify_release.py`** | **192 passed** · **19/19 PASS** | **Yes** — this RC |

Also verified at RC4 close: ruff clean · bandit medium+ clean · SBOM regenerated · MCP fail-closed · protocol `txt-header-wipe-contig-v1` + `mixed-noise-v1` `all_success_criteria_met true` · `test_architecture_hygiene` 6/6.

---

## What changed since RC3

### Phase 5 — RecoverySession (A1-1/A1-2, behavior-preserving)

- **New `src/services/session.py:1` `RecoverySession`** dataclass — per-recovery context (`output_dir`, `active_groups`, `class_map`, `reporter`, `forensic_reporter`, `clusterer`, `reassembler`, `triage_router`, `diagnostics`, `repair_bridge`, `resurrection_bridge`, `_gui_cancel_token`)
- **New `src/services/ports.py:1`** `FragmentStore`/`ArtifactStore` (`FilesystemFragmentStore` `write_atomic`, `FilesystemArtifactStore`) — ports for `Session`
- **`src/services/manager.py:62`** now `self.session = RecoverySession(...)` + properties `active_groups/output_dir/reporter/forensic_reporter/class_map/repair_bridge` → `session` + `__getattr__` delegation (backward compat `manager.active_groups` still works)
- **Services** `scan_service.py:40`, `reassembly_service.py:41`, `resurrection_service.py:52`, `audit_service.py:34` store `self.session = getattr(manager,"session",manager)` and may use `self.session` directly; `self.m.*` still works via Manager delegation (no public API change)
- **Fix P1-7 cancel token `None` handling:** `reassembly_service.py:299` `callable(_cancel) and _cancel()` (was `getattr(... lambda:False)()` → `TypeError` when `None`)
- **New `docs/ADR-008-recovery-session.md:1`** ADR-008 documents decision, ports, shims, verification

**Behavior:** No change to CLI/GUI/MCP public surface. `pytest 192` + `benchmark` green.

---

## Allowed claims (RC4 — unchanged from RC3)

- Decision pipeline `classify → cluster → reassemble → triage → [resurrect]` with phase separation
- Phase 1 does not silently auto-repair (`phase_violation_count = 0`)
- Canonical positioning:

  > When file carving reaches its limits, Undeletion continues with an auditable reconstruction phase.

- Classical carving remains appropriate first line.

## Forbidden claims (RC4)

Same as RC3 — no general “better than PhotoRec”, file count headline, guaranteed bit-exact, universal format, validator authenticity.

---

## Install (reproducible)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -U pip
pip install -r requirements.lock
pip install -r requirements-dev.lock
export PYTHONPATH=$(pwd)
python3 -c "from src.version import __version__; print(__version__)"
```

GGUF models not bundled; PhotoRec not bundled.

---

## Verification

```bash
export PYTHONPATH=$(pwd) QT_QPA_PLATFORM=offscreen
python3 scripts/verify_release.py
# step-by-step:
ruff check src/ tests/
bandit -c bandit.yaml -r src/ -ll
python3 -m pytest tests/ --ignore=tests/destructive -q
python3 scripts/run_benchmark_protocol.py --case txt-header-wipe-contig-v1 --rules-only
python3 scripts/run_benchmark_protocol.py --case mixed-noise-v1 --rules-only
```

---

## Known limitations

See `docs/release/KNOWN_LIMITATIONS.md`. RC4 still lab / specialist; `RecoverySession` shims (`manager.MAX_FRAGMENT_*` re-exports) remain for historical monkeypatch tests — will be retired to `config` in later PR.

---

## Deploy

Follow `docs/release/DEPLOY_CHECKLIST.md`.

Minimum release env:

```bash
export UNDELETE_RELEASE=1
export UNDELETE_MCP_REQUIRE_TOKEN=1
export UNDELETE_MCP_TOKEN='…'
export UNDELETE_MCP_HOST=127.0.0.1
```

---

## Tag (manual)

1. Clean host 2. `python3 scripts/verify_release.py` (19/19) 3. `git tag -a v0.1.0-rc4 -F docs/release/TAG_MESSAGE_v0.1.0-rc4.txt` 4. Push `main` + tag after review

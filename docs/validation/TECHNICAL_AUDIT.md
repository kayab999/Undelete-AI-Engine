# Technical Audit — Undeletion RC2

> **Release-readiness authority (tagged RC2):** **RC2 consolidation** (`v0.1.0-rc2`) supersedes both the 2026-07-13 RC1 audit snapshot and the 2026-07-29 integral audit **for the tagged lab distribution**.  
> **Next-work authority (post-RC2 tree):** [`reports/audits/RC3_AUDIT_AND_OPENCODE_HANDOVER.md`](../../reports/audits/RC3_AUDIT_AND_OPENCODE_HANDOVER.md) — 2026-08-27 enterprise audit + OpenCode phases toward `v0.1.0-rc3`. Do not treat RC2 as “no remaining bugs.”  
> Full non-happy-path narrative (still valid as history): [`reports/audits/UNDELETION_AUDIT_RESULTS.md`](../../reports/audits/UNDELETION_AUDIT_RESULTS.md)  
> RC2 release package: [`docs/release/RELEASE_NOTES_v0.1.0-rc2.md`](../release/RELEASE_NOTES_v0.1.0-rc2.md)

**Release verification baseline (RC2):** `scripts/verify_release.py` → **19/19 PASS** · **183 tests** · ruff clean · bandit medium+ · SBOM · MCP fail-closed  
**RC1 technical audit snapshot (historical):** **128 passed** (do not use for RC2 ship decisions)  
**Integral baseline commit (pre-RC2 work):** `997267b` (`v0.1.0-rc1-4-g997267b`)  
**Prior freeze tag:** `v0.1.0-rc1`

```text
RC1 technical audit baseline: 128 passed.
RC2 release verification: 183 tests passing, verify_release 19/19 PASS.
This RC2 consolidation supersedes the RC1 audit snapshot for release-readiness.
```

---

## Revision history

| Version | Date | Summary |
| --- | --- | --- |
| RC1 | 2026-07-13 | Static review + pytest + critical path; P0–P2 of that scope closed; production-lab for local-first reconstruction |
| RC1-integral | 2026-07-29 | Full non-happy-path audit; resource-lifecycle P0s identified (**128 tests** in that snapshot era) |
| RC1-p0-pack | 2026-07-29 | SF-1/SF-2/SF-3/MCP-REL/tray close fixed + regression tests |
| RC1-p2-integrity | 2026-07-29 | Unified output lock + atomic recovered/manifest/audit writes |
| RC1-release-engineering | 2026-07-30 | `requirements.lock` + Bandit medium+ CI gate (no `\|\| true`) |
| RC1-evidence-v0.2 | 2026-07-30 | Benchmark Evidence Sprint v0.2 — 3 new sealed case packs + multi-case tests |
| RC1-architecture-split | 2026-07-30 | Manager facade + Scan/Reassembly/Resurrection/Audit services (behavior-preserving) |
| RC1-gui-lifecycle | 2026-07-30 | pytest-qt lifecycle suite (close/tray/pause/cancel); `QT_QPA_PLATFORM=offscreen` |
| RC1-mixed-noise | 2026-07-30 | `mixed-noise-v1` sealed case: triage consistency + false_file_rate |
| RC1-junk-decision | 2026-07-30 | Min-evidence gates + `false_file_analysis` / `candidate_rejections.json` |
| RC1-scale-spike | 2026-07-30 | Measured scale spike on `long-scan-fragments-v1` (N=3); IPC/checkpoint refactor deferred; scale closed with evidence |
| RC1-peer-handoff | 2026-07-30 | `peer-handoff-v1`: PhotoRec optional peer + Undeletion decision trail; no superiority claims; CI sovereign |
| RC2-consolidation | 2026-07-30 | `v0.1.0-rc2`: release notes, deploy checklist, known limitations, SBOM, pip-audit, verify_release; **183 tests / 19/19 gate** |
| RC2-arch-audit | 2026-07-30 | Architecture audit: Manager session bag, import cycles, layer violation repair→services, god modules; remediation phases 0–4 |

**Supersession note:** Hardening, evidence, scale, and peer-handoff closed. **RC2 is the release-readiness authority** (`docs/release/`, `sbom/`, `scripts/verify_release.py`). Do not treat the RC1 “128 passed” snapshot as current ship criteria. Architecture debt is tracked in [`reports/audits/ARCHITECTURE_AUDIT_RC2.md`](../../reports/audits/ARCHITECTURE_AUDIT_RC2.md) (not a ship blocker for RC2 tag; remediation is phased). Remaining optional: cluster-policy product PR (on trigger), multi-GB scale trigger, broader peer cases by corruption class only.

### Scale spike decision (formal closure)

**Evidence:** [`reports/scale_spike_report.md`](../../reports/scale_spike_report.md) · `data/case_packs/long-scan-fragments-v1/results/scale/latest.json`

| Component | Spike outcome | Action |
| --- | --- | --- |
| Checkpoint JSON | ~25 KB; not under pressure | **Deferred** — do **not** open `large-checkpoint-v1` without a new trigger |
| IPC base64 | Latent cost; not measured killer | **Deferred** until multi-GB spike shows IPC domination |
| Worker deaths / ScanIncomplete | 0/3 errors | No action |
| Reassembly / dense junk clusters | Soft pressure; `UNDELETE_MAX_FRAGMENTS=100` truncation observed | Optional small **cluster policy** PR only (auditability + recall tests); not emergency refactor |

```text
Scale spike on long-scan-fragments-v1 shows no emergency IPC/checkpoint refactor.
Checkpoint remains small (~25 KB). Reassembly/cluster policy is the only soft pressure point.
Cluster truncation at UNDELETE_MAX_FRAGMENTS=100 is observed and should be made auditable
if cluster policy work proceeds. large-checkpoint-v1 is discarded until checkpoint size or
load time becomes material.
```

**Quality gates held:** `phase_violation_count=0`, `triage_consistency_rate=1.0`, `false_file_rate=0.0`, `all_success_criteria_met=true`, `recover_ok=true`, `scan_complete=true`.

**Strategic order after scale (not release blockers):**

1. Leave scale documented (this closure) — **done**  
2. **Peer-handoff** under `BENCHMARK_PROTOCOL` — **done** (`peer-handoff-v1`, PhotoRec optional, no superiority claims)  
3. Optional **cluster policy spike** (governed caps + truncation audit + recall tests)  
4. `large-checkpoint-v1` / binary checkpoint / shared-memory IPC — only if a measured trigger appears  

### Peer-handoff decision (formal)

**Evidence:** [`reports/peer_handoff_report.md`](../../reports/peer_handoff_report.md) · `data/peer_handoff/peer-handoff-v1/`

```text
PhotoRec = locate/extract candidate baseline (optional local binary; not CI)
Undeletion = reconstruct/triage decision trail on same sealed images
phase_violation_count = 0
No general superiority claims
File count is not a headline metric
```

| Case | Role | Peer note | Undeletion note |
| --- | --- | --- | --- |
| `txt-header-wipe-contig-v1` | Contiguous baseline | Carving remains appropriate first line | Decision trail + criteria met |
| `mixed-noise-v1` | Handoff stress | Partial candidate map; false candidates possible | `triage_consistency_rate=1.0`, phase separation |

---

## Executive summary (current — RC2)

| Signal | Result |
|--------|--------|
| **pytest (RC2)** | **183 passed** |
| **pytest (RC1 audit snapshot)** | **128 passed** — historical only |
| **verify_release.py** | **19/19 PASS** |
| **ruff** | Clean (`ruff check src/ tests/`) |
| **bandit** | **Gate enforced** — `bandit -c bandit.yaml -r src/ -ll` (medium+ fails) |
| **dependencies** | **Pinned** — `requirements.lock` (CPU torch) + `requirements-dev.lock` |
| **SBOM** | **Generated** — `sbom/cyclonedx.json` + `sbom/spdx.json` |
| **MCP release mode** | **Fail-closed** when `UNDELETE_RELEASE=1` / require-token / frozen |
| **P0 / P2 integrity / DEPS** | **FIXED** |
| **Scale spike** | **CLOSED** — measure-only; no emergency refactor |
| **Peer-handoff** | **CLOSED** — `peer-handoff-v1` under protocol; PhotoRec optional |
| **RC2 consolidation** | **LANDED** — deploy checklist, known limitations, pip-audit schedule, release docs |
| **Architecture debt** | **Documented** — session bag, registry cycle, repair→services layer, god modules ([ARCHITECTURE_AUDIT_RC2](../../reports/audits/ARCHITECTURE_AUDIT_RC2.md)) |

**Overall health:**

- **Lab / specialist RC2** (`v0.1.0-rc2`) with reproducible install, SAST gate, sealed evidence, peer-handoff narrative, and release/deploy documentation.
- **Hardening + evidence + scale + handoff closed.** Distributable with explicit claims discipline.
- **Release-readiness is measured by RC2 gates (183 / 19/19), not the RC1 128-test audit photo.**
- **Architecture:** entrypoints and product laws are sound; primary debt is Manager session bag + dependency hygiene (phased remediation, not emergency).
- **Next (optional):** arch Phase 1 hygiene; cluster-policy only on measured trigger. **Not next:** emergency IPC/checkpoint.

---

## 2026-07-29 findings — resource lifecycle + integrity + release eng

| Sev | ID | Issue | Status |
|-----|-----|-------|--------|
| **P0** | SF-1 | Cleanup deleted triage/audit under output | **FIXED** — only `.scratch`/`.tmp` |
| **P0** | SF-2 | Uncapped `.fragments/` during scan | **FIXED** — caps + free-space precheck |
| **P0/P1** | SF-3 | GUI long pause / unbounded queues | **FIXED** |
| **P1** | MCP-REL | MCP fail-open for release | **FIXED** |
| **P1** | GUI-GHOST | Silent tray ghost | **FIXED** |
| **P2** | LOCK-SCAN | Incomplete locking on `run_scan` | **FIXED** — `src/utils/output_lock.py` |
| **P2** | WRITE-ATOMIC | Non-atomic recovered writes | **FIXED** — `src/utils/io_atomic.py` |
| **P2** | DEPS | Unpinned deps; Bandit non-blocking | **FIXED** — lockfiles + tribunal Bandit gate |

### Acceptance criteria (P0 pack)

| ID | Criterion | Met |
|----|-----------|-----|
| SF-1 | Aged `healthy/old_result.bin` survives cleanup | **Yes** (unit) |
| SF-2 | Cap abort fail-loud | **Yes** (unit) |
| SF-3 | Pause over budget auto-resumes | **Yes** (unit); long pause limited by default ~15s |
| MCP-REL | Release/frozen require token | **Yes** (unit + packaging env) |

---

## Findings closed (2026-07-13 scope — still valid)

| Sev | Issue | Status |
|-----|-------|--------|
| P0 | Single-block / DBSCAN noise dropped | **FIXED** — contiguous noise runs + singletons |
| P0 | Filename collisions `recovered_{cid}` | **FIXED** — unique seq names |
| P1 | Arena reset abort (no respawn) | **FIXED** — exitcode 0 respawn |
| P1 | Non-writable torch tensors | **FIXED** — `.copy()` (incl. genetic) |
| P1 | MCP open without token *as unconfigurable* | **FIXED** — `UNDELETE_MCP_REQUIRE_TOKEN` exists (default still soft for dev) |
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
| MCP token | Dev soft-open if unset; **fail-closed** for `UNDELETE_RELEASE=1` / frozen / explicit require |
| Phase 1 no silent GGUF | OK |
| Fragment store / disk during scan | **OK** — caps + free-space precheck (SF-2) |
| Output cleanup hygiene | **OK** — scratch-only (SF-1) |

---

## Env knobs (ops)

| Variable | Default | Role |
|----------|---------|------|
| `UNDELETE_MCP_REQUIRE_TOKEN` | unset → policy | Explicit override; if unset, fail-closed when release/frozen |
| `UNDELETE_RELEASE` | unset | `1` → MCP fail-closed (packaging sets this) |
| `UNDELETE_MCP_TOKEN` | unset | Shared secret |
| `UNDELETE_MAX_FRAGMENTS` | `100` | Beam/genetic fragment *count* cap (reassembly path) |
| `UNDELETE_MIN_FREE_DISK_MB` | `64` | Free-space floor (scan + reassembly) |
| `UNDELETE_MAX_RECOVERY_MB` | `500` | Incremental recovered-file write cap |
| `UNDELETE_MAX_FRAGMENT_MB` | `2048` | Cap `.fragments/` total bytes during scan |
| `UNDELETE_MAX_FRAGMENT_COUNT` | `0` (off) | Cap fragment file count during scan (0 = unlimited) |
| `UNDELETE_MAX_PAUSE_SEC` | `WORKER_IDLE/2` | GUI pause budget before auto-resume |

---

## Verify

```bash
export PYTHONPATH=$(pwd)
python -m venv .venv && source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.lock
pip install -r requirements-dev.lock
# optional: system package libmagic1 (python-magic)
ruff check src/ tests/
export QT_QPA_PLATFORM=offscreen   # GUI lifecycle tests
pytest tests/ -q
bandit -c bandit.yaml -r src/ -ll
```

Regenerate locks (maintainers):

```bash
pip-compile --extra-index-url https://download.pytorch.org/whl/cpu \
  --output-file=requirements.lock requirements.in
pip-compile --output-file=requirements-dev.lock requirements-dev.in
```

Audit artifacts:

```text
reports/audits/UNDELETION_AUDIT_RESULTS.md   # integral non-happy-path (historical + still valid narrative)
reports/audits/ARCHITECTURE_AUDIT_RC2.md    # layers, cycles, coupling, remediation phases
```

---

## Remaining product work

### Closed packs

1. P0 resource lifecycle (SF-1…SF-3, MCP-REL, GUI-GHOST)  
2. P2 data integrity — unified `output_lock` + `write_atomic`  
3. Release engineering — pinned deps + Bandit CI gate  
4. **Benchmark Evidence Sprint v0.2** — see `docs/validation/BENCHMARK_EVIDENCE_SPRINT_V0.2.md`  
5. **Architecture split** — Manager facade + phase services (ADR-007)  
6. **GUI lifecycle suite** — `tests/test_gui_lifecycle.py` (pytest-qt, 10 tests)  
7. **mixed-noise-v1** — multi-type + junk; decision metrics  
8. **Junk decision forensics** — `src/utils/candidate_evidence.py` (min evidence before write); protocol `false_file_analysis.by_bait`; `candidate_rejections.json`  
9. **Scale spike (measured, closed)** — `long-scan-fragments-v1` N=3; `scripts/run_scale_spike.py`; `reports/scale_spike_report.md`  
   - Decision: **no emergency IPC/checkpoint refactor**; `large-checkpoint-v1` not opened  
   - First soft pressure: **reassembly over dense decoy clusters** (`MAX_FRAGMENTS` truncation); checkpoint ~0.025 MB  
   - Quality gates held: `phase_violation_count=0`, `triage_consistency_rate=1.0`, `false_file_rate=0.0`, `all_success_criteria_met=true`  
10. **Peer-handoff-v1 (closed)** — `scripts/run_peer_handoff.py`; PhotoRec optional local peer; `reports/peer_handoff_report.md`  
   - Cases: `txt-header-wipe-contig-v1` (baseline) + `mixed-noise-v1` (stress)  
   - **No superiority claims**; CI does not depend on PhotoRec  
11. **RC2 release consolidation** — `docs/release/*`, `sbom/`, `.github/workflows/pip-audit.yml`, `scripts/verify_release.py`, `scripts/generate_sbom.py`  
   - Version: **`v0.1.0-rc2`** (`src/version.py`)  
   - Deploy checklist + known limitations + allowed/forbidden claims in release notes  
12. **Architecture audit (docs)** — [`reports/audits/ARCHITECTURE_AUDIT_RC2.md`](../../reports/audits/ARCHITECTURE_AUDIT_RC2.md); ADR-007 follow-ups; remediation phases 1–4 backlog  

### Before third-party distribution (optional)

12. Tag `v0.1.0-rc2` on green `verify_release` + site-signed deploy checklist  
13. Additional peer cases under protocol **only for new corruption classes** (not format-count wars)  
14. Larger multi-GB stress case **only if** product requires continuous multi-GB scans or checkpoint/IPC cost becomes material  

### Roadmap (not release blockers)

15. Cluster policy spike — auditable truncations + early junk skip + recall tests (on trigger only)  
16. IPC without base64 / shared memory (only if multi-GB spike shows IPC domination)  
17. Compact checkpoints (only if multi-GB spike shows JSON map_data cost)  
18. Dashboard rehydrate from disk  
19. Plugin boundary by format

---

## Philosophical alignment (why these bugs are product defects)

| Finding | Product principle violated |
|---------|----------------------------|
| SF-1 destructive cleanup | Audit trail / evidence preservation |
| SF-2 uncapped fragments | Local-first resource governance |
| SF-3 unsafe pause | Explicit decisions / honest operator contracts |
| MCP fail-open release | Secure local-first defaults |
| Ghost tray | Operator visibility |
| Incomplete scan lock | Deterministic output state |

---

*Document maintained as the index of technical audit status. Full narrative and evidence: `reports/audits/UNDELETION_AUDIT_RESULTS.md` (2026-07-29).*

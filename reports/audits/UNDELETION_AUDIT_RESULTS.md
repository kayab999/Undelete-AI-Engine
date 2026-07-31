# Undeletion Engine — Technical Audit Results

> **Governing audit for release-readiness (2026-07-29).**  
> Indexed from [`docs/validation/TECHNICAL_AUDIT.md`](../../docs/validation/TECHNICAL_AUDIT.md) (revision history + open blockers).  
> Supersedes 2026-07-13 RC1 audit for distribution decisions; closed 2026-07-13 findings remain valid.

## 1. Metadata

| Field | Value |
|-------|--------|
| **Date** | 2026-07-29 |
| **Auditor** | Senior/Principal SE + Systems Technical Auditor (automated session) |
| **Repository path** | `/home/carlos/undeletion` |
| **Git branch** | `main` |
| **Git commit** | `997267b067b3881660f7e3abb2f56a0a524abb2f` |
| **Git tip (oneline)** | `997267b fix: residual audit hardening (status, genetic, empty image, IPC)` |
| **Project version / tag** | `v0.1.0-rc1-4-g997267b` (4 commits past freeze tag `v0.1.0-rc1`) |
| **Python version** | 3.13.3 |
| **OS** | Linux 6.14.0-37-generic (Ubuntu, x86_64) — host `Kayab999` |
| **Audit scope** | `src/`, `tests/`, `scripts/`, `data/case_packs/`, `docs/`, `schemas/`, packaging/CI; static review + live ruff/pytest; operational non-happy-path focus |
| **Working tree** | Clean (`git status --short` empty) |

---

## 2. Repository snapshot

### Commands

```bash
git rev-parse HEAD
# 997267b067b3881660f7e3abb2f56a0a524abb2f

git rev-parse --abbrev-ref HEAD
# main

git log -1 --oneline
# 997267b fix: residual audit hardening (status, genetic, empty image, IPC)

git describe --tags --always
# v0.1.0-rc1-4-g997267b

git status --short
# (empty)
```

### Clean export SHA-256

Not generated (working tree already clean; no separate tarball). Image under case pack:

| Artifact | SHA-256 prefix (16 hex) |
|----------|-------------------------|
| `data/case_packs/txt-header-wipe-contig-v1/disk.img` | `0fe4f494a31d94dc` (full matches `case_manifest.json`) |

### Directory summary (file counts, excluding `__pycache__`)

| Path | Files | Role |
|------|------:|------|
| `src/` | 62 | CLI, GUI, MCP, manager, pipeline, repair, security |
| `tests/` | 23 | Unit/integration/destructive/security/sovereign |
| `scripts/` | 9 | Seal/benchmark/train/export/stress |
| `data/case_packs/` | 22 | One sealed pack + historical result JSON |
| `docs/` | 11 | ADRs, philosophy, validation |
| `schemas/` | 18 | Exported Pydantic JSON + TS types |
| `packaging/` | 2 | Release build notes |

**Notable absences from product tree:** CNN weights live under `models/` (present locally, typically gitignored). GGUF not shipped.

---

## 3. Static checks

### ruff

```bash
ruff check src/ tests/
```

| Metric | Result |
|--------|--------|
| **Status** | **PASS** |
| **Exit code** | 0 |
| **Issues** | 0 |
| **Critical issues** | None |
| **Log** | `reports/audits/logs/ruff.log` |

### mypy

| Metric | Result |
|--------|--------|
| **Status** | **N/A** |
| **Notes** | `mypy` not productively available in the audit environment (no typed project config run). Not a release gate in CI (`tribunal.yml` uses ruff + pytest only). |
| **Log** | `reports/audits/logs/mypy.log` |

---

## 4. Test suite

```bash
export PYTHONPATH=$(pwd)
source .venv/bin/activate
python -m pytest tests/ -q --tb=line
```

| Metric | Result |
|--------|--------|
| **Status** | **PASS** |
| **Passed** | **129** |
| **Failed** | 0 |
| **Skipped** | 0 |
| **Errors** | 0 |
| **Duration** | ~99.95 s |
| **Exit code** | 0 |
| **Failed test names** | — |
| **Log** | `reports/audits/logs/pytest.log` |

### Suite composition (observed)

- Core: manager, pipeline resilience, security, IPC/sovereign, lock, diagnostics, reporters
- Phase 2: rule repair, MCP resurrect/recover
- E2E text recovery + benchmark protocol tests
- Destructive: arena reset, IPC poisoning, blast radius (SIGKILL)

**Root-cause summary:** N/A (all green). Prior P0–P2 items from `docs/validation/TECHNICAL_AUDIT.md` appear closed in this tree.

---

## 5. Security posture

| Control | Status | Evidence / Notes |
|---------|--------|------------------|
| Output sandbox symlink-first | **OK** | `validate_output_path` / `validate_writable_file_path` use `os.path.realpath` before whitelist (`src/utils/security.py`) |
| Read sandbox + blocked prefixes | **OK** | `BLOCKED_READ_PREFIXES`, sensitive suffixes, `UNDELETE_IMAGE_ROOTS`, strict default |
| No pickle IPC | **OK** | `src/utils/ipc.py` documents orjson only; no `import pickle` in `src/` |
| Frame-length prefix + invalid log | **OK** | `SafeSender`/`SafeReceiver`; invalid frames logged; pipeline raises `ScanIncompleteError` on poison paths |
| Worker RLIMIT | **OK** | `resource.setrlimit` RLIMIT_AS + RLIMIT_CPU in `worker_process` (`pipeline.py` ~L57–58); env tunable |
| Scan fail-loud | **OK** | `ScanIncompleteError` on dead workers, batch shortfall, invalid IPC; FATAL worker status aborts |
| MCP token enforcement | **SOFT** | Default allows unauthenticated use unless `UNDELETE_MCP_TOKEN` set or `UNDELETE_MCP_REQUIRE_TOKEN=1` (`mcp_server.py`, `config.py`) |
| Phase 1 no silent GGUF repair | **OK** | `run_reassembly` docstring + body: triage only; GGUF only in `resurrect_*` after explicit enable |
| Path traversal protection | **OK** | realpath + whitelist/block lists; tests in `test_security.py` / error handling |
| Symlink escape protection | **OK** | realpath-first documented in security module |
| Resource exhaustion protection | **SOFT** | Recovered-byte cap (`UNDELETE_MAX_RECOVERY_MB`) + free-disk floor in reassembly; **no fragment-store cap during scan**; `output_queue` unbounded |

### Hardening recommendations (SOFT → OK)

1. Release/default: `UNDELETE_MCP_REQUIRE_TOKEN=1` when packaging MCP.
2. Cap `.fragments` total bytes and check free space at scan start.
3. Bound `output_queue` maxsize (backpressure).
4. Pin dependency versions; make Bandit a failing CI gate (today `bandit ... \|\| true` in `tribunal.yml`).

---

## 6. Phase separation audit

### Design intent

```
Phase 1: classify → cluster → reassemble → triage  (healthy / corrupted / unrecoverable)
Phase 2: resurrect (rules → optional GGUF) → resurrected / still_broken
```

### Verification

| Check | Result |
|-------|--------|
| Phase 1 performs silent generative repair? | **No** — `run_reassembly` does not call `apply_rule_repair` / `resurrection_bridge` |
| Phase 2 only on explicit invoke? | **Yes** — CLI `resurrect` / GUI Resurrect worker / MCP resurrect tools / `repair` alias |
| Gates before resurrect? | **Yes** — validators score pre/post; integrity threshold; `rules_only` skips GGUF |
| Buckets separated? | **Yes** — `healthy/`, `corrupted/`, `unrecoverable/`, `resurrected/`, `still_broken/` (note: **not** named `recovered/`; recovered files land in triage buckets) |
| Manifests / audit trail? | **Yes** — `recover_response.json`, `corruption_manifest.json`, `recovery_audit.json` (source SHA-256) |
| Phase violation metric (bench) | **0** on latest sealed-case run (`results/latest.json`) |

### Risks of phase collapse

| Risk | Assessment |
|------|------------|
| Generative repair without gate | Low — GGUF path requires bridge + score threshold |
| GUI “AI repair” toggle | Used for Phase 2 enablement; Phase 1 still triage-only if worker only runs `run_full_recovery` |
| Legacy `repair_header_for_file` | Delegates to `resurrect_file` — still Phase 2 API surface |
| Original vs inferred bytes | Rule/GGUF patches write new files under `resurrected/` or `still_broken/`; source under `corrupted/` retained. Manifest records attempts. Full byte-diff provenance is **partial** (message strings, not full patch journals). |

**Verdict:** Phase separation is **architecturally enforced** in the main recovery path. Residual risk is operator confusion (naming “AI repair” in GUI) rather than silent Phase 1 mutation.

---

## 7. Benchmark / case packs

### Assets reviewed

- `data/case_packs/txt-header-wipe-contig-v1/`
- `scripts/seal_case_pack.py`
- `scripts/run_benchmark_protocol.py`
- `tests/test_benchmark_protocol.py`
- `docs/validation/BENCHMARK_PROTOCOL.md`

### Case table

| Case ID | Sealed | Ground truth | Image SHA-256 prefix | Run status (latest) | Notes |
|---------|--------|--------------|----------------------|---------------------|-------|
| `txt-header-wipe-contig-v1` | Yes (`case_manifest.json`, seed 42) | Yes | `0fe4f494a31d94dc…` | OK (2026-07-13) | Contiguous text + 8-byte header wipe; rules-only resurrect path |

### Latest protocol metrics (from `results/latest.json`)

| Metric | Value |
|--------|------:|
| exact_match_rate | 0.0 |
| similarity_pass_rate | 1.0 |
| marker_hit_rate | 1.0 |
| phase_violation_count | 0 |
| resurrected / attempted | 1 / 1 |
| phase1_no_silent_repair | true |
| peer_tools | [] (none) |

### Protocol checks

| Check | Status |
|-------|--------|
| Reproducible seal instructions | Documented in manifest `seal_note` |
| `case_manifest.json` | Present |
| `ground_truth.json` | Present (markers + min similarity) |
| Artifact + decision metrics | Present in result JSON |
| Explainability artifacts | recover_response + corruption_manifest flags |
| PhotoRec peer comparison | **Not run** — known limitation stated; **no superiority claims allowed** |

**Gap:** Single sealed case pack only. Insufficient empirical breadth for public “reconstruction quality” claims across formats/fragmentation patterns.

---

## 8. Determinism and reproducibility

| Question | Answer |
|----------|--------|
| Deterministic by default? | **Mostly** for Phase 1 heuristics + CNN eval; **not fully** if genetic reassembly enabled |
| Stochastic stages? | Genetic optimizer (`random` / `np.random` / `torch.manual_seed` with seed=42 default); dataset/corruptor RNG when generating data |
| Seeds recorded? | Case packs: `disk.seed=42`. Genetic: constructor seed. Pipeline scan itself does not write a global seed block into every audit |
| Variance across runs reported? | Protocol supports multiple `run_*.json` artifacts; no automated variance summary in product CLI |
| Config/model hashes recorded? | Image SHA-256 in forensic audit; bench records classifier/sequencer paths + existence flags; **model weight SHA not systematically embedded** in recovery_audit |

**Implication:** Lab reproduction of the sealed text case is good; bit-identical outputs across machines/torch versions are **not guaranteed**.

---

## 9. Operational health

| Scenario | Behavior | Grade |
|----------|----------|-------|
| Empty disk image | `DiskImageReader` raises `ValueError` after closing FD | Good |
| Missing fragment files | Warning log + empty bytes; reassembly may produce weak files | Acceptable with observability |
| Memory pressure | Worker RLIMIT_AS; main process unlimited; base64 IPC inflates memory | Medium risk |
| Disk full / recovery cap | Reassembly free-space gate + `MAX_RECOVERY_SIZE_MB`; **scan fragment writes uncapped** | Weak on scan path |
| Worker death | `ScanIncompleteError` (fail-loud) | Good |
| Arena reset (exit 0) | Respawn | Good |
| Heartbeat residual after respawn | Prior audit accepted as low residual risk | Monitor |
| GUI Pause long duration | Blocks consumer; workers may idle-exit (`WORKER_IDLE_TIMEOUT` default 30s); `output_queue` unbounded | **High risk** |
| Cleanup on new recovery | `cleanup_scratch_directory(output_dir, 86400)` deletes **any** aged content under output (including triage buckets) | **Critical** |
| Timeouts | IPC recv timeouts; worker idle; shutdown drain 30s | Present |
| Fail-loud vs fail-silent | Scan integrity fail-loud; cleanup data loss is **silent** | Mixed |

---

## 10. Findings

| Severity | Finding | Evidence | Impact | Recommendation | Status |
|----------|---------|----------|--------|----------------|--------|
| **P0** | Output “scratch” cleanup deletes recovery artifacts older than 24h | `manager.py` ~L847–849; `cleanup.py` iterates full dir `unlink`/`rmtree` | Silent forensic/data loss on re-run into same output | Scope cleanup to `.scratch/` only; never touch triage/audit | **OPEN** |
| **P0** | `.fragments/` unbounded during scan | `_save_fragment` / `run_scan`; cap only in `run_reassembly` | Disk exhaustion before safety cap | Fragment byte/count cap + free-space preflight | **OPEN** |
| **P1** | GUI pause can break scan completeness | `gui/bridge.py` pause sleep; `pipeline.py` idle timeout + unbounded `output_queue` | Incomplete scan / user-facing “pause” lies | Cooperative pause or disable long pause; bound queue | **OPEN** |
| **P1** | MCP auth fail-open by default | `MCP_REQUIRE_TOKEN` default false | Unauthorized tool use if exposed | Fail-closed in release packaging | **OPEN** (documented SOFT) |
| **P1** | Tray close without scan leaves process alive | `setQuitOnLastWindowClosed(False)` + closeEvent accept | Ghost process; kill may need terminal if tray hidden | Explicit Minimize vs Quit; force quit-on-close if tray show fails | **OPEN** |
| **P2** | `run_scan` has no output lock | Lock only in `run_full_recovery` | Concurrent writers corrupt fragments | Shared `acquire_output_lock()` | **OPEN** |
| **P2** | Recovered file writes non-atomic | `fpath.write_bytes(data)` | Truncated files after crash | temp + `os.replace` | **OPEN** |
| **P2** | Dependencies unpinned (`>=`) | `requirements.txt` | Non-reproducible CI/supply chain | Lock file / pin | **OPEN** |
| **P2** | Bandit non-blocking in CI | `tribunal.yml` `\|\| true` | Security regressions land | Fail on high severity | **OPEN** |
| **P2** | Weak lock test | `test_lock_fix.py` swallows exceptions | False confidence | Multi-process flock fixture | **OPEN** |
| **P3** | Circular import validators ↔ registry | Import graph | Load-order fragility | Break cycle | **OPEN** |
| **P3** | God-object Manager (~967 LOC) | `manager.py` | Hard reviews/onboarding | Split by phase services | **OPEN** |
| **P3** | README test count drift (122 vs 129) | README vs pytest collect | Doc trust | Sync docs | **OPEN** |
| **P3** | Single case pack | `data/case_packs/` | Limited claims validity | More sealed packs (formats/layouts) | **OPEN** |

Prior closed findings (noise drops, filename collisions, arena abort, MCP optional token knob, IPC poison logging, etc.) remain **closed** per code + green suite — see `docs/validation/TECHNICAL_AUDIT.md`.

---

## 11. Risks

1. **Silent destruction of prior recovery outputs** (P0 cleanup) — trust killer for forensic workflows.
2. **Evidence base too thin** — one synthetic contiguous text pack; no peer carver baseline runs.
3. **Nondeterminism / model drift** — genetic path and unpinned torch versions weaken reproducibility claims.
4. **MCP exposure** — soft auth + default localhost still dangerous on multi-user hosts or mis-bind.
5. **Model-assisted repair governance** — GGUF patches need clearer authenticity labeling for court-grade use.
6. **Forensic authenticity** — reconstructed ≠ original; product docs say this, but UI/ops must never imply bit-perfect recovery.
7. **Scope creep toward classic carver** — engineering must stay pipeline/decision oriented (ADR-006).
8. **GUI lifecycle / process ghosting** — non-technical users may leave long scans or zombie processes.
9. **Resource exhaustion on large images** — fragments + base64 IPC + unbounded queues.
10. **Single-maintainer concentration** in `UndeletionManager`.

---

## 12. Recommendations

### Immediate (0–3 days)

1. Fix cleanup scope (P0) + regression test that aged `healthy/` files survive.
2. Add fragment storage cap + free-space check in `run_scan` (P0).
3. Fix or hard-disable unsafe long GUI pause (P1).
4. Document MCP fail-closed recipe for any non-dev deploy; prefer code default for release builds.

### Short-term (1–2 weeks)

1. Tray close dialog: Minimize vs Quit; quit-on-close fallback.
2. Unified output lock for all writers.
3. Atomic recovered-file writes.
4. Pin dependencies; fail CI on Bandit high.
5. Expand lock tests to real multi-process contention.
6. Add 2–3 sealed case packs (e.g. PNG header wipe, non-contiguous text, multi-file).

### Medium-term (1–2 months)

1. Split Manager into Scan / Reassembly / Resurrection services.
2. IPC efficiency (avoid base64-per-block) or shared memory.
3. Compact checkpoints (map bitmap/RLE).
4. GUI e2e (pytest-qt) for lifecycle.
5. Optional peer PhotoRec runs under BENCHMARK_PROTOCOL only when claiming comparisons.
6. Session rehydrate for GUI dashboard from `recover_response.json`.

---

## 13. Contribution readiness

| Question | Answer |
|----------|--------|
| Ready for external contribution? | **Yes, with guardrails** — docs/HANDOVER/ADR quality is high; CI Tribunal exists; product boundaries are written down |
| Safe first modules | `src/repair/rules/*`, validators, heuristic classifier, docs, new sealed case packs, tests for non-happy paths |
| Design-sensitive modules | `services/manager.py`, `utils/pipeline.py`, `utils/security.py`, `utils/ipc.py`, MCP auth, GUI lifecycle |
| Tests recommended before accepting PRs | Full `pytest tests/`; security + sovereign; any change to cleanup/scan must prove no data loss; case-pack protocol if metrics claims change |
| PR hygiene | No unpinned major dependency bumps without lock update; no Phase 1 repair; no PhotoRec superiority without peer protocol |

**Onboarding estimate:** capable mid-level engineer can contribute rules/tests within days if they read HANDOVER + ADR-006 first.

---

## 14. Attachments / references

### Generated this audit

| Path | Contents |
|------|----------|
| `reports/audits/UNDELETION_AUDIT_RESULTS.md` | This document |
| `reports/audits/logs/ruff.log` | ruff full output |
| `reports/audits/logs/pytest.log` | pytest -q summary |
| `reports/audits/logs/mypy.log` | mypy N/A / unavailable marker |

### Project references (not regenerated)

| Path | Use |
|------|-----|
| `docs/validation/TECHNICAL_AUDIT.md` | Prior closed findings |
| `docs/validation/BENCHMARK_PROTOCOL.md` | Measurement rules |
| `docs/ADR-004-security-sandbox.md` | Security design |
| `docs/ADR-005-resurrection-architecture.md` | Phase 2 design |
| `docs/ADR-006-product-positioning.md` | Product law |
| `HANDOVER.md` | Cold-start for contributors |
| `.github/workflows/tribunal.yml` | CI jobs |

### Commands executed (summary)

```bash
git rev-parse HEAD && git status --short && git log -1 --oneline && git describe --tags --always
python3 --version && uname -a
ruff check src/ tests/
python -m pytest tests/ -q --tb=line
sha256sum data/case_packs/txt-header-wipe-contig-v1/disk.img
# plus static greps for pickle, cleanup, locks, phase markers
```

---

## Executive summary

| Signal | Result |
|--------|--------|
| **ruff** | Pass (0 issues) |
| **pytest** | **129 passed** |
| **Security core** | Strong sandbox + no-pickle IPC + fail-loud scan |
| **MCP auth** | SOFT (fail-open default) |
| **Phase separation** | Enforced on main path |
| **Benchmarks** | One sealed pack, healthy protocol discipline, no peer claims |
| **Blockers for public GA** | P0 cleanup data loss; P0 fragment unbounded growth; P1 pause/MCP/tray |
| **Recommended label** | **RC1 / production-lab** — not consumer GA |

---

*End of audit — 2026-07-29 — Undeletion Engine @ 997267b*

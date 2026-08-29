# Undeletion — Project Handover Document

**Date:** 2026-08-27  
**Author context:** Enterprise audit + OpenCode RC handover (RC3).  
**Purpose:** Enable any human or AI tool to resume work without prior chat context.  
**Workspace:** `/home/carlos/undeletion`  
**Branch:** `main` @ `029dd45` (post-`arch/phase1-hygiene` merge)  
**Freeze status:** **`v1.0.0` FROZEN** — git tags `v1.0.0` `f51c37e`, `v1.0.0` `37100cf` (lab RCs, not GA). Prior `v1.0.0` at `fbb7b9c`.  
**Authority for next work:** `reports/audits/RC3_AUDIT_AND_OPENCODE_HANDOVER.md` (2026-08-27) + `docs/ADR-008-recovery-session.md` — supersedes this file for bug catalog and phases. `docs/validation/TECHNICAL_AUDIT.md` is release-readiness authority for RC4.

---

## 0. Read this first (30 seconds)

| Fact | Detail |
|------|--------|
| **What it is** | Evidence-guided **forensic reconstruction engine** — a *decision pipeline over fragmented evidence*, not “AI magic undelete” |
| **Core invariant** | **Pipeline > Model** — classify → cluster → reassemble → triage → [explicit resurrect] |
| **Product law** | Phase 1 never silently auto-repairs; Phase 2 Resurrect is explicit (`docs/ADR-005`) |
| **vs PhotoRec** | Complementary next stage when carving ends — **not** a PhotoRec replacement war (`docs/ADR-006`) |
| **Maturity** | **`v1.0.0`** lab RC tagged `37100cf`; **`204 tests passed`** (201 core + 3 destructive, ~4m10s, `QT_QPA_PLATFORM=offscreen`); `ruff` clean, `bandit -ll` clean, `verify_release 19/19` |
| **Version module** | `src/version.py` `1.0.0` |
| **Git remote** | **none** (`git remote -v` empty) — tag/push operator-owned |
| **Next ship** | **`v1.0.0` GA** — honest-1.0 criteria met and verified: `P2-4` embedder fallback (GA-003), `P2-28` MB test (GA-004), shims cleanup (GA-002), all closed with machine-attested mutation evidence; G1–G8 green, `ga_ready: true` in evidence JSON |
| **Single source of product truth** | [`docs/ADR-006-product-positioning.md`](docs/ADR-006-product-positioning.md) |
| **Resume from** | `reports/audits/RC3_AUDIT_AND_OPENCODE_HANDOVER.md` §§4–6 for bug catalog and phased workplan |

If you only open three files after this one:

1. [`reports/audits/RC3_AUDIT_AND_OPENCODE_HANDOVER.md`](reports/audits/RC3_AUDIT_AND_OPENCODE_HANDOVER.md)  
2. [`docs/ADR-006-product-positioning.md`](docs/ADR-006-product-positioning.md)  
3. [`docs/philosophy/WHAT_UNDELETION_IS_NOT.md`](docs/philosophy/WHAT_UNDELETION_IS_NOT.md)

---

## 1. Product identity (do not lose this)

Undeletion is a **decision pipeline over fragmented evidence**. Promise is process (*explicit, auditable, reproducible decisions including stop*) not outcome (“always reconstructs”).

**Category labels:** 1. Decision pipeline over fragmented evidence 2. Evidence-Guided Reconstruction Engine 3. Forensic Reconstruction Engine 4. Avoid leading with “AI Engine” (`Pipeline > Model`).

**Pipeline:** `classify → cluster → reassemble → triage → repair` (classify = heursitic + CNN, cluster = fragment grouping, reassemble = contiguous/beam, triage = healthy/corrupted/unrecoverable, repair = Phase 2 rules → optional GGUF → validator gate).

**Verbs:** Recover/carve (locate), Reconstruct (decide coherence), Resurrect (explicit repair), Stop (insufficient evidence — first-class).

**Language:** pipeline capabilities, not feature bingo. See `docs/VALUE_PROPOSITION.md`, `docs/philosophy/WHEN_CARVING_ENDS.md`.

---

## 2. Repository state (2026-08-27 audit)

| Item | Reality |
|------|---------|
| **Tag `v1.0.0`** | `fbb7b9c` — lab RC with docs/SBOM/verify_release |
| **main tip** | `7d12c6c` — arch docs Phase 0 post-tag |
| **This branch** | `arch/phase1-hygiene@030cf87` — ADR-007 Phase 1 hygiene implemented, not merged (PR-B residual A1-2) |
| **Version** | `1.0.0` still (bump to `rc3` in Phase 6 only) |
| **Tests** | **204 passed** (201 core + 3 destructive) · `pytest tests/ --ignore=tests/destructive -q` green |
| **Quality** | `ruff check src/ tests/` clean · `bandit -c bandit.yaml -r src/ -ll` 0 medium+ · `verify_release --skip-tests` 18/18 |
| **Remote** | none — `git push` requires operator to add origin |
| **Models** | `models/best_classifier.pth` + `best_sequencer.pth` present; GGUF **not bundled** — set `UNDELETE_REPAIRER_PATH` or `UNDELETE_REPAIR_MODELS_DIR` or use `--rules-only` (never `/media/carlos/data1/models`) |
| **Do not revert** | Do not `git reset --hard` to old 122-test RC1. Current 204-test tree is authority. |

**Modified tracked (high signal since RC2):** `src/services/manager.py`, `src/utils/pipeline.py`, `src/utils/security.py`, `src/services/scan_service.py`, `src/mcp_server.py`, `src/gui/bridge.py`, `scripts/export_schemas.py`, `ROADMAP.md`.

**Untracked that ARE product (must not lose):** `src/repair/backends.py` (Phase 1 hygiene), `reports/audits/RC3_AUDIT_AND_OPENCODE_HANDOVER.md`.

### Resume from freeze

```bash
git checkout arch/phase1-hygiene  # or git checkout v1.0.0 for frozen RC2
source .venv/bin/activate
export PYTHONPATH=$(pwd) QT_QPA_PLATFORM=offscreen
ls models/best_classifier.pth models/best_sequencer.pth
pytest tests/ -q  # expect 204 passed
```

---

## 3. Environment bootstrap (any machine)

```bash
cd /home/carlos/undeletion
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.lock
pip install -r requirements-dev.lock
export PYTHONPATH=$(pwd) QT_QPA_PLATFORM=offscreen

# Models expected under models/ (gitignored weights)
ls -lh models/best_classifier.pth models/best_sequencer.pth

# Optional GGUF (not in repo)
export UNDELETE_REPAIRER_PATH=/path/to/model.gguf  # or UNDELETE_REPAIR_MODELS_DIR
# alternatively: --rules-only for airgapped

# Smoke
pytest tests/ --ignore=tests/destructive -q
ruff check src/ tests/
```

System deps: `libmagic1` for `python-magic` (Docker installs it). Python 3.13.3 via `.venv`.

---

## 4. Architecture map

| Surface | Path | Notes |
|---------|------|-------|
| CLI | `src/cli.py` | Typer: recover, resurrect, manifest, report, scan, mcp, gui |
| MCP | `src/mcp_server.py` | FastMCP; token via `UNDELETE_MCP_TOKEN`; `_MAX_CACHE_SIZE=10` |
| GUI | `src/gui/` | PySide6; `bridge.py` ScanWorker/ResurrectWorker |
| Orchestrator | `src/services/manager.py` | Facade — delegates to Scan/Reassembly/Resurrection services |
| Services | `src/services/scan_service.py`, `reassembly_service.py`, `resurrection_service.py` | Phase logic; state on `self.m` (session bag until rc4) |
| Workers | `src/utils/pipeline.py` | Ephemeral multiprocess scan, `ProcessingPipeline`, RLIMITs |
| IPC | `src/utils/ipc.py` + `src/models/ipc_contracts.py` | Frame-length + orjson + Pydantic (no pickle payloads) |
| Security | `src/utils/security.py` | Path sandboxes (read/write/checkpoint) |
| Repair | `src/repair/` | `rules/` Layer 0 + `backends.py` + `resurrection_bridge.py` Layer 1 |
| Config | `src/config.py` | Env-driven thresholds, model paths |
| Contracts | `scripts/export_schemas.py` → `schemas/` | Pydantic → JSON Schema + `ipc_types.ts` |

**Two-phase workflow (ADR-005):**
```bash
# Phase 1 — reconstruct + triage (no GGUF)
python3 src/cli.py recover <image.img> ~/undeletion_output/
# Phase 2 — explicit repair
python3 src/cli.py resurrect ~/undeletion_output/ --rules-only
```

Output buckets: `healthy/` · `corrupted/` · `unrecoverable/` · `resurrected/` · `still_broken/` + `corruption_manifest.json`.

---

## 5. Environment variables (reference)

| Variable | Default / role |
|----------|----------------|
| `UNDELETE_IMAGE_ROOTS` | Allowlist for disk image reads |
| `UNDELETE_STRICT_READ_PATHS` | `1` |
| `UNDELETE_MCP_TOKEN` / `UNDELETE_MCP_REQUIRE_TOKEN` / `UNDELETE_RELEASE` | MCP auth; `1` fail-closed |
| `UNDELETE_HEALTHY_THRESHOLD` | `0.85` |
| `UNDELETE_CORRUPT_THRESHOLD` | `0.30` |
| `UNDELETE_REPAIRER_PATH` / `UNDELETE_REPAIRER_FALLBACK_PATH` / `UNDELETE_REPAIR_MODELS_DIR` | GGUF paths (models dir, not `/media/...`) |
| `UNDELETE_REPAIR_N_CTX` / `THREADS` / `MIN_SCORE` | llama.cpp tuning |
| `UNDELETE_MAX_FRAGMENT_MB` / `UNDELETE_MAX_FRAGMENT_COUNT` / `UNDELETE_MIN_FREE_DISK_MB` | Scan caps |
| `UNDELETE_MAX_RECOVERY_MB` | Recovered-file cap |
| `UNDELETE_MAX_PAUSE_SEC` | GUI pause budget |
| `UNDELETE_WORKER_MEM_LIMIT_MB` / `CPU_SEC` | Worker RLIMITs |
| `UNDELETE_NUM_WORKERS` (`UNDELETE_WORKERS` alias) / `CHUNK_SIZE` / `BATCH_SIZE` | Throughput |
| `UNDELETE_CHECKPOINT_INTERVAL` | Scan checkpoint interval |
| `UNDELETE_API_BOOST` | Cloud escalate off by default |
| `LOG_LEVEL` / `QT_QPA_PLATFORM` | Logging / GUI headless |

---

## 6. Tests & CI

```bash
export PYTHONPATH=$(pwd) QT_QPA_PLATFORM=offscreen
source .venv/bin/activate
pytest tests/ -q                              # 192
pytest tests/ --ignore=tests/destructive -q   # 189
pytest tests/destructive -q                   # 3
pytest tests/test_e2e_text_recovery.py -q
pytest tests/test_benchmark_protocol.py -q
python3 scripts/export_schemas.py --verify
```

CI `.github/workflows/tribunal.yml` — ruff, core pytest, destructive, security, schema verify.

**Last verified (2026-08-27 branch):** 204 passed · ruff clean · bandit 0 medium+ · verify_release --skip-tests 18/18.

---

## 7. Benchmark / evidence protocol

| Piece | Path |
|-------|------|
| Protocol | `docs/validation/BENCHMARK_PROTOCOL.md` |
| Case packs | `data/case_packs/txt-header-wipe-contig-v1/`, `mixed-noise-v1/`, etc |
| Seal | `python3 scripts/seal_case_pack.py --case txt-header-wipe-contig-v1` |
| Run | `python3 scripts/run_benchmark_protocol.py --case txt-header-wipe-contig-v1 --rules-only` |

Sealed image SHA `0fe4f494a31d94dc…` — `phase_violation_count=0` expected. No PhotoRec superiority claims without peer runs (`reports/peer_handoff_report.md`).

---

## 8. Known pipeline behaviors (not bugs)

- Header wipe → no exact SHA match (correct; no invention without gates).
- Junk `unrecoverable` files expected; `false_file_rate` measured not hidden.
- GGUF path machine-specific — always set env or `--rules-only`.
- Write sandbox: `~/undeletion*`, `/tmp`, `/var/tmp`; read sandbox via `UNDELETE_IMAGE_ROOTS`.

---

## 9. Dependencies

Runtime: torch, numpy, Pillow, rich, typer, python-magic, pydantic, orjson, portalocker, fastmcp, llama-cpp-python optional, PySide6. Dev: pytest, ruff, bandit, pip-audit. Docker: `Dockerfile` + `docker-compose.yml` (python:3.13-slim, `libmagic1`).

---

## 10. Roadmap (next)

**Immediate (RC3):** `reports/audits/RC3_AUDIT_AND_OPENCODE_HANDOVER.md` §§4–6 owns the bug list and 6-phase plan. **Do not** invent roadmap here — follow that file:

- **Phase 0** (this handover) — docs+chore done
- **Phase 1** P0 checkpoint + MCP rmtree (P0-1..3, P1-1/2, P2-2/3)
- **Phase 2** fail-loud pipeline + caps
- **Phase 3** GUI/Docker/packaging blockers
- **Phase 4** atomic fragments + truncation audit
- **Phase 5** RecoverySession (rc4)
- **Phase 6** tag `v1.0.0`

See `ROADMAP.md` for long-term ticks; Phase 0 ticks rc2 tag, arch Phase 1 (branch), libmagic.

---

## 11. Engineering filter (design reviews)

Accept iff improves: evidence quality at stage, explicitness of decision (incl. stop), audit trail, integrity of gates, local-first. Reject if mimics carver breadth, hides inference as exact recovery, couples Phase 1 to GGUF, demo over decision, cloud by default (`docs/ADR-006: filter`).

---

## 12. File map for common tasks

| Goal | Start here |
|------|------------|
| Change recovery | `src/services/manager.py` + `scan_service.py` / `reassembly_service.py` |
| Worker/scan | `src/utils/pipeline.py` |
| Classification | `heuristic_classifier.py` + `models/fragment_classifier.py` |
| Reassembly | `src/utils/reassembler.py` |
| Repair rules/GGUF | `src/repair/rules/*.py` + `backends.py` |
| CLI/MCP | `src/cli.py` / `src/mcp_server.py` |
| Path security | `src/utils/security.py` |
| Contracts | `src/models/ipc_contracts.py` → `export_schemas.py` |
| Synthetic disks | `src/data/corruptor.py` |

---

## 13. Prompt for next AI assistant

```
You are continuing work on Undeletion at /home/carlos/undeletion.
Read reports/audits/RC3_AUDIT_AND_OPENCODE_HANDOVER.md, docs/ADR-006, docs/philosophy/WHAT_UNDELETION_IS_NOT.md, docs/ADR-005 before coding.
Hard rules: Pipeline>Model; Phase1 never silently repairs; not PhotoRec replacement; no superiority claims; do not reopen closed P0s; no RecoverySession/shm IPC/new deps unless phase says; orjson+Pydantic no pickle; sandboxes; minimal diff; NEEDS_APPROVAL for new packages.
Bootstrap: source .venv/bin/activate && export PYTHONPATH=$(pwd) && export QT_QPA_PLATFORM=offscreen
Verify: ruff check src/ tests/; bandit -c bandit.yaml -r src/ -ll; pytest tests/ -q
```

---

## 14. Documentation index

| Doc | Use |
|-----|-----|
| **HANDOVER.md** (this) | Cold start (now points to RC3 audit for bugs) |
| `reports/audits/RC3_AUDIT_AND_OPENCODE_HANDOVER.md` | **Authority for RC3 phases** |
| `docs/validation/TECHNICAL_AUDIT.md` | RC2 release-readiness authority |
| `README.md` | Public narrative |
| `ROADMAP.md` | Long-term roadmap (ticks updated) |
| `docs/ADR-00*.md` | Architecture decisions |
| `docs/validation/BENCHMARK_PROTOCOL.md` | Measure before claim |

---

*Handover rewritten 2026-08-27 from live tree `030cf87` (192 tests, `v1.0.0`). Prefer `reports/audits/RC3_AUDIT_AND_OPENCODE_HANDOVER.md` over chat memory.*

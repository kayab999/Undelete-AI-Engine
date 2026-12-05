# Undeletion — Project Handover Document

**Date:** 2026-12-05  
**Author context:** Post-GA hardening / audit remediation.  
**Purpose:** Enable any human or AI tool to resume work without prior chat context.  
**Workspace:** repository root (`git rev-parse --show-toplevel`)  
**Branch:** `main` (see `git log -1` for the exact commit)  
**Release status:** local `v1.0.0` tag (`8919862`) exists but is unsigned and was never pushed; `v1.1.0-rc1` is a candidate, **not tagged or released**. Remote has no tags and no GitHub releases.  
**Maturity:** **lab-grade RC** — not enterprise-ready and not yet forensically auditable.  
**Authority for next work:** [`docs/STATUS.md`](docs/STATUS.md) + [`docs/security/THREAT_MODEL.md`](docs/security/THREAT_MODEL.md) + `reports/audits/ga_debt_ledger.toml`. Older RC audits are frozen-historical.

> This document is hand-maintained and has lagged behind the tree before. When it
> conflicts with `docs/STATUS.md` or CI, those win.

---

## 0. Read this first (30 seconds)

| Fact | Detail |
|------|--------|
| **What it is** | Evidence-guided **forensic reconstruction engine** — a *decision pipeline over fragmented evidence*, not “AI magic undelete” |
| **Core invariant** | **Pipeline > Model** — classify → cluster → reassemble → triage → [explicit resurrect] |
| **Product law** | Phase 1 never silently auto-repairs; Phase 2 Resurrect is explicit (`docs/ADR-005`) |
| **vs PhotoRec** | Complementary next stage when carving ends — **not** a PhotoRec replacement war (`docs/ADR-006`) |
| **Maturity** | **Lab-grade RC.** 233 tests pass; `ruff` clean; `bandit -ll` clean; **pip-audit has open advisories (97 in 12 packages on 2026-12-05)**; mypy is not a gate; no OS-level worker isolation. |
| **Version module** | `src/version.py` `1.1.0-rc1` |
| **Git remote** | `origin` → `https://github.com/kayab999/Undelete-AI-Engine` (no remote tags/releases) |
| **Next ship** | **Blocked** until M0–M2 gates in `docs/STATUS.md` close. Do not publish an “Enterprise RC” label. |
| **Status authority** | [`docs/STATUS.md`](docs/STATUS.md) · [`docs/security/THREAT_MODEL.md`](docs/security/THREAT_MODEL.md) · [`docs/ADR-010-mcp-transport.md`](docs/ADR-010-mcp-transport.md) |
| **Single source of product truth** | [`docs/ADR-006-product-positioning.md`](docs/ADR-006-product-positioning.md) |
| **Resume from** | [`docs/STATUS.md`](docs/STATUS.md) and `reports/audits/ga_debt_ledger.toml` |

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

## 2. Repository state (2026-12-05)

> This table is a snapshot. The authoritative tip is `git log -1`; the authoritative
> status page is [`docs/STATUS.md`](docs/STATUS.md).

| Item | Reality |
|------|---------|
| **Tag `v1.0.0`** | local annotated tag at `8919862` — **unsigned and never pushed** |
| **Remote tags / releases** | **0 / 0** (`git ls-remote --tags origin`, `gh release list`) |
| **main tip** | see `git log -1` (this table is a snapshot, not authority) |
| **This branch** | `main` |
| **Version** | `1.1.0-rc1` (`src/version.py`) — candidate, not tagged or released |
| **Tests** | **233 passed** · `QT_QPA_PLATFORM=offscreen pytest tests/ -q` |
| **Quality** | `ruff check src/ tests/` clean · `bandit -c bandit.yaml -r src/ -ll` 0 medium+ · **mypy not a gate (27–32 errors)** · **pip-audit open advisories** |
| **Remote** | `origin` → `https://github.com/kayab999/Undelete-AI-Engine` |
| **Models** | `models/best_classifier.pth` + `best_sequencer.pth` present; GGUF **not bundled** — set `UNDELETE_REPAIRER_PATH` or `UNDELETE_REPAIR_MODELS_DIR` or use `--rules-only` |
| **Maturity** | **lab-grade RC** — not enterprise-ready, not forensically auditable |
| **Do not revert** | Do not `git reset --hard` to old RC trees. The current 233-test tree is authority. |

**Current work:** audit remediation. Start from
[`docs/STATUS.md`](docs/STATUS.md), [`docs/security/THREAT_MODEL.md`](docs/security/THREAT_MODEL.md),
and [`docs/ADR-010-mcp-transport.md`](docs/ADR-010-mcp-transport.md).

### Resume from freeze

```bash
git checkout main
source .venv/bin/activate
export PYTHONPATH=$(pwd) QT_QPA_PLATFORM=offscreen
ls models/best_classifier.pth models/best_sequencer.pth
pytest tests/ -q  # expect 233 passed (229 core + 4 destructive)
```

---

## 3. Environment bootstrap (any machine)

```bash
cd "$(git rev-parse --show-toplevel)"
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
pytest tests/ -q                              # 233
pytest tests/ --ignore=tests/destructive -q   # 229
pytest tests/destructive -q                   # 4
pytest tests/test_e2e_text_recovery.py -q
pytest tests/test_benchmark_protocol.py -q
python3 scripts/export_schemas.py --verify
```

CI `.github/workflows/tribunal.yml` — ruff, core pytest, destructive, security, schema verify.

**Last verified (2026-12-05 working tree):** 233 passed · ruff clean · bandit 0 medium+ · pip-audit **not clean** (97 advisories in 12 packages).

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

**RC3 plan (historical, completed):** `reports/audits/RC3_AUDIT_AND_OPENCODE_HANDOVER.md` §§4–6 held the RC3 bug list and 6-phase plan:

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
You are continuing work on Undeletion at the repository root.
Read docs/STATUS.md, docs/security/THREAT_MODEL.md, docs/ADR-006, docs/philosophy/WHAT_UNDELETION_IS_NOT.md, docs/ADR-005 before coding.
Hard rules: Pipeline>Model; Phase1 never silently repairs; not PhotoRec replacement; no superiority claims; do not reopen closed P0s; no RecoverySession/shm IPC/new deps unless phase says; orjson+Pydantic no pickle; sandboxes; minimal diff; NEEDS_APPROVAL for new packages.
Bootstrap: source .venv/bin/activate && export PYTHONPATH=$(pwd) && export QT_QPA_PLATFORM=offscreen
Verify: ruff check src/ tests/; bandit -c bandit.yaml -r src/ -ll; pytest tests/ -q
```

---

## 14. Documentation index

| Doc | Use |
|-----|-----|
| **HANDOVER.md** (this) | Cold start |
| `docs/STATUS.md` | **Current status and allowed/blocked claims** |
| `docs/security/THREAT_MODEL.md` | STRIDE across image, MCP, local-user, supply chain |
| `docs/ADR-010-mcp-transport.md` | stdio default / HTTP opt-in decision |
| `reports/audits/ga_debt_ledger.toml` | Debt ledger (source of truth for open gates) |
| `docs/validation/GA_READINESS_AUDIT.md` | Historical release audit (frozen) |
| `reports/audits/RC3_AUDIT_AND_OPENCODE_HANDOVER.md` | Frozen-historical RC3 audit |
| `README.md` | Public narrative |
| `ROADMAP.md` | Long-term roadmap (ticks updated) |
| `docs/ADR-00*.md` | Architecture decisions |
| `docs/validation/BENCHMARK_PROTOCOL.md` | Measure before claim |

---

*Handover refreshed 2026-12-05. Status authority is [`docs/STATUS.md`](docs/STATUS.md); verify the tip with `git log -1`.*

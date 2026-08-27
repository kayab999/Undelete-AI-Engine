# Release Notes — Undeletion `v0.1.0-rc3`

**Status:** Release Candidate 3 (lab / specialist correctness RC)  
**Date:** 2026-08-27  
**Prior freeze:** `v0.1.0-rc2` (2026-07-30) at `fbb7b9c`

RC3 is a **correctness** RC: checkpoint forensic completeness, pipeline fail-loud, Docker/GUI ship blockers, and integrity consistency. It is still lab / specialist, not consumer GA. No RecoverySession (deferred to `v0.1.0-rc4`).

### Release-readiness supersession

| Snapshot | Tests / gate | Use for ship? |
| --- | ---: | --- |
| RC2 `verify_release.py` | **192 passed** (189+3) · **19/19 PASS** | Historical — RC2 lab |
| **RC3 `verify_release.py`** | **192 passed** · **19/19 PASS** | **Yes** — this RC |

Also verified at RC3 close: ruff clean · bandit medium+ clean · SBOM regenerated · MCP fail-closed · protocol `txt-header-wipe-contig-v1` + `mixed-noise-v1` `all_success_criteria_met true`.

---

## What changed since RC2

### Phase 0 — Stewardship (docs+chore)
- `HANDOVER.md` rewritten to `arch/phase1-hygiene@030cf87`, 192 tests, `0.1.0-rc2` → `0.1.0-rc3` prep, GGUF via `UNDELETE_REPAIRER_PATH`/`UNDELETE_REPAIR_MODELS_DIR` (no `/media/carlos`)
- `ROADMAP.md` ticks: `v0.1.0-rc2` tag `fbb7b9c`, arch Phase 1 on branch, `libmagic1` in Docker
- `scripts/export_schemas.py` `--verify` now diffs temp vs committed (fails if stale) + `BlockResult` added to `ALL_MODELS` (18 schemas)

### Phase 1 — Forensic completeness (P0/P1)
- **P0-1 checkpoint holes:** `scan_service.py` persists `image_sha256/size/block_size`, `next_block` frontier, `seen_blocks` set, dedup `active_groups`; resume never skips holes, never duplicates; `processing_pipeline` respects frontier via dedup
- **P0-2 GUI incomplete:** terminal checkpoint `complete:true` always written even `reporter=None`; second scan with `complete=true` idempotent
- **P0-3 MCP rmtree:** `mcp_server.py` only `rmtree` engine-owned `undeletion_scan_*` temp dirs; never operator `output_dir`; register only after success
- **P1-1 off-by-one:** `next_block` exclusive (`last_block+1`), dedup
- **P1-2 caps recount:** fragment count/bytes recounted from `.fragments/` on resume
- **P2-2/3:** checkpoint write failures now `IOError` (fail loud); checkpoint bound to image identity (mismatch raises)

### Phase 2 — Fail-loud pipeline + resource honesty
- **P1-3 backpressure:** `pipeline.py` `while input_queue.full()` now drains heartbeats/status, checks `monitor.get_dead_workers()` + non-zero exits, 30s timeout → `ScanIncompleteError`
- **P1-4 worker FATAL:** `worker_process` `FATAL → sys.exit(1)` (was `break` → `exit 0` respawn)
- **P1-13 disk tail:** `disk_ops.py` `total_blocks = ceil(file_size/512)`, tail block short (was dropped)
- **P2-12 heartbeat:** `ipc.py` `HEARTBEAT_TIMEOUT = max(15, 3*HEARTBEAT_INTERVAL)`
- **P2-11 env knobs:** `pipeline.py` honors `UNDELETE_NUM_WORKERS`/`UNDELETE_CHUNK_SIZE` (alias `UNDELETE_WORKERS` kept)
- **P1-11 reasm cap silent:** `reassembly_service.py` cap now `IOError` + `candidate_rejections.json` + `cluster_truncation_audit.json` (was silent `RecoverResponse`)

### Phase 3 — GUI/Docker/packaging ship blockers
- **P1-5 Docker:** `docker-compose.yml` CLI output `/app/recovered_files` → `/tmp/undeletion_output` (sandbox), added `UNDELETE_IMAGE_ROOTS`/`UNDELETE_RELEASE=1`
- **P1-6 MCP defaults:** `UNDELETE_MCP_HOST 127.0.0.1`, `UNDELETE_RELEASE=1`, `UNDELETE_MCP_REQUIRE_TOKEN=1`, no `changeme` default, `entrypoint python3 src/cli.py mcp` + `mcp_server.py __main__` shares CLI refuse logic
- **P2-27 Dockerfile:** `requirements.lock` (was `requirements.txt`)
- **P1-7 GUI terminate:** `main_window.py` never `QThread.terminate()`; cooperative `cancel()` + `wait(8000)` + `join` resurrect worker; `bridge.py` token `_gui_cancel_token` checked in reassembly
- **P2-13 bytearray:** `bridge.py` emits `bytes(map_data)` snapshot (was mutable `bytearray`)
- **P1-8 settings placebo:** `settings.py` wires `UNDELETE_MAX_RECOVERY_MB`/`UNDELETE_NUM_WORKERS` (was only checkpoint interval)
- **P2-14/15/16:** `new_scan.py` duplicate `addLayout` removed, “AI Header Hallucination” → “Phase 2 Resurrection” default off, `dashboard.py` “Powered by AI” → “Evidence-Guided Reconstruction Engine” pipeline copy
- **P1-9 packaging:** `build_release.sh` no longer `rm *.spec` (was deleting tracked spec)
- **P2-25/26:** `undeletion-ai.spec` `console=True` + manuals in datas, `.desktop` `Exec=undeletion-ai` (was hardcoded `/home/carlos`)
- **P1-12 escalate gate:** `resurrection_service.py` escalate now uses `HEALTHY_THRESHOLD 0.85` gate (was 0.30)

### Phase 4 — Integrity consistency
- **P2-1 atomic fragments:** `scan_service.py` `write_atomic` (was `Path.write_bytes`)
- **P2-5 MP4 fall-through:** `candidate_evidence.py` `mp4_insufficient_boxes` now correctly rejected (was fall-through to success)
- **P2-6 output_dir:** `_get_recover_response` compares `output_dir` (was ignoring)
- **P2-8 resurrect lock:** `resurrect_file` now `optional_output_lock` nested (was skipped)
- **P2-10 truncation audit:** `reassembler.py` truncations now `cluster_truncation_audit.json` structured (was log-only)
- **P2-22 lock unlink:** `output_lock.py` only unlink if PID matches (was unlink-after-unlock race)

---

## Allowed claims (RC3 — unchanged from RC2)

- Decision pipeline `classify → cluster → reassemble → triage → [resurrect]` with phase separation
- Phase 1 does not silently auto-repair (`phase_violation_count = 0`)
- Canonical positioning:

  > When file carving reaches its limits, Undeletion continues with an auditable reconstruction phase.

- Classical carving remains appropriate first line.

## Forbidden claims (RC3)

Same as RC2 — no general “better than PhotoRec”, file count headline, guaranteed bit-exact, universal format, validator authenticity.

See `docs/philosophy/WHAT_UNDELETION_IS_NOT.md`, `docs/validation/BENCHMARK_PROTOCOL.md`.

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

See `docs/release/KNOWN_LIMITATIONS.md`. Highlights unchanged except checkpoint/MCP/Docker/GUI fixes landed; residual `false_file_rate` under junk-dense, `MAX_FRAGMENTS` truncation now audited, pipeline tail now covered.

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

1. Clean host 2. `python3 scripts/verify_release.py` (19/19) 3. `git tag -a v0.1.0-rc3 -F docs/release/TAG_MESSAGE_v0.1.0-rc3.txt` 4. Push `main` + tag after review

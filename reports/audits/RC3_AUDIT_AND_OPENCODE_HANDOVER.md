# Undeletion — Enterprise Audit + OpenCode RC Handover

**Date:** 2026-08-27  
**Auditor:** live workspace inspection (not chat memory)  
**Tree:** `/home/carlos/undeletion`  
**Branch:** `arch/phase1-hygiene` @ `030cf87`  
**Authority for this document:** this audit supersedes `HANDOVER.md` (RC1-era, stale) for *what to do next*.  
**Authority for already-shipped RC2 claims:** `docs/release/RELEASE_NOTES_v0.1.0-rc2.md` + tag `v0.1.0-rc2`.

OpenCode must **read this file first**, then ADR-006 / WHAT_UNDELETION_IS_NOT / ADR-005.  
OpenCode must **not** start coding from `HANDOVER.md` (it still describes uncommitted RC1 and 122 tests).

---

## 0. Thirty-second status

| Fact | Reality (2026-08-27) |
|------|----------------------|
| Product | Evidence-guided reconstruction engine. Pipeline > Model. Phase 1 never silently repairs. |
| Shipped freeze | **`v0.1.0-rc2`** tag → `fbb7b9c` (lab / specialist RC, not consumer GA) |
| `main` tip | `7d12c6c` — architecture audit Phase 0 docs **after** the tag |
| Current branch | `arch/phase1-hygiene` — ADR-007 Phase 1 hygiene **implemented, not merged** |
| Version module | still `0.1.0-rc2` |
| Tests this audit | **192 passed** (189 core + 3 destructive), ~4m10s, `QT_QPA_PLATFORM=offscreen` |
| Ruff / Bandit | clean / medium+ clean |
| `verify_release.py --skip-tests` | **18/18 PASS** (pytest already run separately) |
| Git remote | **none** (`git remote -v` empty) |
| Next ship target | **`v0.1.0-rc3`** — correctness RC (P0/P1 below). Not 1.0.0. |

**Bottom line:** RC2 is a real, gated lab candidate. It is **not** release-complete. This branch added architecture hygiene and **192 tests**, but several **forensic-integrity bugs** remain (checkpoint resume, MCP cache `rmtree`, Docker default output). Those block calling the next tag an honest RC.

Do **not** reopen closed P0s from `docs/validation/TECHNICAL_AUDIT.md` (SF-1/SF-2/SF-3, MCP-REL, atomic recovered writes). Those stay closed.

---

## 1. Method and evidence

| Method | Result |
|--------|--------|
| Static read of entrypoints, services, pipeline, security, GUI, MCP, packaging | Findings cited `file:line` |
| Import / sandbox probe | `/app/recovered_files` rejected; repo-relative `recovered_files` allowed under `~/undeletion` |
| `pytest tests/` | **192 passed** (executed) |
| `ruff check src/ tests/` | clean |
| `bandit -c bandit.yaml -r src/ -ll` | 0 medium+ |
| `python3 scripts/verify_release.py --skip-tests` | 18/18 |
| Prior audits | RC2 technical + architecture (maintainability). This audit is **functional + packaging + GUI**. |

CHANGE/IMPLEMENTATION notes in the workplan use the PTA evidence grades. New bugs below are **C1** (code + tests executed) or **C2** (source). Do not treat model memory as fact.

---

## 2. What is healthy (do not “fix”)

- Entrypoints → `UndeletionManager` only (CLI / GUI / MCP).
- Phase 1 (`run_reassembly`) does **not** call rules/GGUF. Resurrect is explicit.
- Path sandbox (`realpath` first), orjson **payloads**, frame-length prefix, worker RLIMIT, output lock on scan/full-recovery/batch-resurrect.
- Scratch cleanup only `.scratch`/`.tmp`.
- Fragment **caps** exist (count + MB) and fail loud on the scan path.
- Sealed case packs + protocol + peer-handoff narrative (no PhotoRec superiority claims).
- Architecture Phase 1 on this branch: `src/repair/backends.py`, lazy validator registry, `tests/test_architecture_hygiene.py`.
- Product law: ADR-006. Keep it.

**Non-goals until a measured trigger (already decided):** shared-memory IPC, binary checkpoints, PhotoRec in CI, cluster-policy product PR, “better than PhotoRec”.

---

## 3. Development status vs labels

```text
v0.1.0-rc1  ──tag──►  engineering freeze (2026-07-13)
v0.1.0-rc2  ──tag──►  fbb7b9c  distributable lab RC (docs/SBOM/verify_release)
main        ──tip──►  7d12c6c  Phase 0 architecture docs
arch/phase1-hygiene ──HEAD──► 030cf87  Phase 1 hygiene (PR-B) + this audit
                        │
                        ▼
                   v0.1.0-rc3  (this workplan)  correctness + merge hygiene
                   v0.1.0-rc4  RecoverySession + atomic fragments + truncation audit
                   not 1.0.0   until packaging/GUI honesty + Docker path work
```

| ROADMAP checkbox | Actual |
|------------------|--------|
| Tag `v0.1.0-rc2` still `[ ]` | **Tagged** at `fbb7b9c` |
| Arch Phase 1 still `[ ]` | **Done on this branch**, not on `main` |
| python-magic / Docker | `libmagic1` already in `Dockerfile` |
| Portable GGUF defaults | `config.py` uses `MODELS_DIR`, not `/media/carlos/...` |
| Arch Phase 2 RecoverySession | **Not done** (`self.m` session bag remains) |
| Arch Phase 3 atomic fragments | **Not done** (`Path.write_bytes`) |
| Interactive triage / PDF export / FS metadata in recover | **Not done** (MFT scraper is latent) |

`HANDOVER.md` still says 122 tests, uncommitted RC1, machine-specific GGUF. **Treat it as historical.** Phase 0 rewrites it.

---

## 4. Bug catalog

Severity:

| Sev | Meaning |
|-----|---------|
| **P0** | Silent forensic incompleteness or destruction of operator evidence |
| **P1** | Wrong result, hang, data loss, or ship-blocker for Docker/GUI RC |
| **P2** | Incorrect operator contract, test theater, or integrity gap with workaround |
| **P3** | Hygiene, naming, docs, residual |

### P0 — must fix before `v0.1.0-rc3`

#### P0-1 `SCAN-CKPT-HOLES` — checkpoint resume is not a contiguous frontier

**Evidence:** `src/services/scan_service.py:200-241`, `src/utils/pipeline.py:331-370`.  
Workers return batches **out of order**. `last_block` is the `original_idx` of the Nth *yield*, not covered prefix. Resume does `range(start_block, total, chunk_size)` → **skips holes**. GUI always sets `checkpoint_path` (`src/gui/bridge.py:109-117`).  
`tests/test_save_state.py` only round-trips JSON — **no resume integration test**.

**Remediation:** Persist completed `chunk_id`s or a contiguous covered prefix + image SHA. Resume only from a true frontier. Deduplicate `active_groups` on load. Bind checkpoint to image identity.

**Test:** 2+ workers, small `chunk_size`, delay so chunk 1 finishes before chunk 0; checkpoint; resume; every interesting block present **exactly once**.

#### P0-2 `SCAN-CKPT-GUI-INCOMPLETE` — GUI never writes a completion checkpoint

**Evidence:** `scan_service.py:243-244` (`if self.m.reporter and safe_checkpoint`). GUI does **not** pass `reporter`. After a “finished” GUI scan, `scan_checkpoint.json` is the last *interval* snapshot. A second run **skips from a mid-image index**. CLI recover is safer because it passes `ScanReporter`.

**Remediation:** Always write a terminal checkpoint `{complete: true, last_block: total_blocks, image_sha256}` when the generator finishes, reporter or not. Second scan with `complete=true` must not skip.

**Test:** `run_scan(..., checkpoint_path=..., reporter=None)` over > interval blocks; JSON has `complete=true`; second scan does not skip.

#### P0-3 `MCP-CACHE-RMTREE` — cache eviction deletes operator output trees

**Evidence:** `src/mcp_server.py:88-92`, `:145-146`.  
`scan_disk_image` stores **caller `output_dir`** in `_scan_cache_dirs`. `_evict_cache_entry` / `clear_scan_cache` always `shutil.rmtree` that path. Default temp dirs are disposable; user recovery trees are not. FIFO at 10 entries. Register happens **before** scan success.

**Remediation:** `rmtree` **only** paths created by `_scan_cache_dir()`. Never delete operator `output_dir`. Evict managers without deleting evidence. Register cache dirs only after success, and only for engine-owned temp dirs.

**Test:** Plant `healthy/evidence.bin` under a user output dir; fill cache / `clear_scan_cache`; file must survive.

---

### P1 — RC3 blockers (correctness / ship)

#### P1-1 `SCAN-CKPT-OFFBYONE` — inclusive resume duplicates fragments

Save uses current `original_idx`; pipeline start is inclusive (`pipeline.py:331`). Duplicate indices → concatenated fragment twice. Deduplicate on load; persist exclusive end (`last_block+1`).

#### P1-2 `SCAN-CKPT-CAPS-RESET` — resume recounts fragment caps from 0

`scan_service.py:160-161` after loading groups. SF-2 can be exceeded across resume. Recount `.fragments/` from disk.

#### P1-3 `PIPE-BACKPRESSURE-HANG` — full input queue does not check liveness

`pipeline.py:374-376` vs liveness only at chunk-loop top. Dead workers + full queue → **infinite spin**, no `ScanIncompleteError`. Drain status/heartbeats and fail loud with timeout.

#### P1-4 `WORKER-FATAL-EXIT0` — FATAL then `break` exits 0 = arena reset

`pipeline.py:130-134`, `:338-350`. Parent may respawn instead of `SCAN_INCOMPLETE`. Non-zero exit on FATAL; only treat exit 0 as arena reset when iterations completed.

#### P1-5 `DOCKER-OUTPUT-SANDBOX` — compose default output is illegal

`docker-compose.yml` CLI → `/app/recovered_files`. Write sandbox is `$HOME` + `/tmp` + `/var/tmp` + `undeletion*` (`security.py`). Probe: `validate_output_path('/app/recovered_files')` **fails**. Default `docker-compose` scan cannot succeed.

**Remediation:** Output to `/tmp/undeletion_output` **or** whitelist `/app/recovered_files` in the image; set `UNDELETE_IMAGE_ROOTS` on the CLI service.

#### P1-6 `DOCKER-MCP-DEFAULTS` — compose contradicts deploy checklist

`UNDELETE_MCP_HOST=0.0.0.0`, token default `changeme-set-in-production`, **no** `UNDELETE_RELEASE`. Entrypoint `python3 src/mcp_server.py` skips CLI refuse-to-start (`cli.py:407-420`). `__main__` uses SSE without `_warn_if_mcp_soft_open`.

**Remediation:** `UNDELETE_RELEASE=1`, require token, no published default secret, bind 127.0.0.1 unless documented. `__main__` must share CLI start policy.

#### P1-7 `GUI-TERMINATE-LOCK` — `QThread.terminate()` can leak the output lock

`main_window.py:227-234`, `:282-291`. Lock is process-flock; `terminate()` skips `finally`. Same-process retry → `OutputLockedError` until app exit. Cancel is only sampled in `on_fragment` — **reassembly ignores cancel** (`bridge.py:89-117`).

**Remediation:** Cooperative cancel token into scan **and** reassembly. **Never** `QThread.terminate()`. Join `ResurrectWorker` on close (`GUI-2`).

#### P1-8 `GUI-SETTINGS-PLACEBO` — settings do not reach the engine

`src/gui/pages/settings.py:88-96` only sets `UNDELETE_CHECKPOINT_INTERVAL`. Workers/GPU/max size stay in `QSettings`. GUI default max size **1000 MB** vs engine **500**. Pipeline reads `UNDELETE_WORKERS`, not `UNDELETE_NUM_WORKERS` (`config.py:32` vs `pipeline.py:216`).

**Remediation:** One env name per knob; map GUI → those envs **before** scan, or disable the controls with an honest “not wired” label. Do not pretend.

#### P1-9 `PKG-SPEC-DELETE` — `packaging/build_release.sh` deletes tracked `*.spec`

Line 24: `rm -rf "${DIST_DIR}" "${BUILD_DIR}" *.spec` removes `undeletion-ai.spec`.

#### P1-10 `SCHEMA-VERIFY-THEATER` — `--verify` overwrites then reads back

`scripts/export_schemas.py:37-63`. Tribunal job name claims “match committed schemas”. There is **no** `git diff`. Export to a temp dir and diff against `schemas/`.

#### P1-11 `REASM-CAP-SILENT` — recovery-size cap returns a successful `RecoverResponse`

`reassembly_service.py:183-186` vs scan caps that `raise IOError`. Later clusters dropped. Set `incomplete=true` (or raise), persist skipped clusters, non-zero CLI exit.

#### P1-12 `RESURRECT-ESCALATE-GATE` — Phase 3 writes `resurrected/` at score 0.30

`resurrection_service.py:240-258` vs `resurrect_file` which uses `integrity_threshold` (0.85). Same success rule as Phase 2.

#### P1-13 `DISK-TAIL-DROP` — bytes not a multiple of 512 are never read

`disk_ops.py:17-18`. Empty file raises; 100-byte image “succeeds” with 0 blocks. Fail loud or yield a short tail block; never claim complete coverage.

---

### P2 — should fix in RC3 if time, else RC3.1 / RC4

| ID | Title | Where | Remediation |
|----|-------|-------|-------------|
| P2-1 | Fragment writes not atomic | `scan_service.py:53` | `write_atomic`; short `.bin` → scan incomplete |
| P2-2 | Checkpoint write failures swallowed | `scan_service.py:266-269` | Fail the scan |
| P2-3 | Checkpoint not bound to image SHA | `scan_service.py:181-195` | Store hash/size; reject mismatch |
| P2-4 | Untrained `FragmentEmbedder` | `manager.py:80`, `clusterer.py:13-20` | Load weights **or** cluster by physical runs and audit that decision |
| P2-5 | MP4 evidence fall-through | `candidate_evidence.py:138-142` | `else: reject mp4_insufficient_boxes` |
| P2-6 | `_get_recover_response` ignores `output_dir` | `reassembly_service.py:53-59` | Compare dirs; else load disk |
| P2-7 | MCP scan cache does not skip recover | `mcp_server.py:183` vs docstring | Copy fragments / document always-rescan |
| P2-8 | `resurrect_file` / `escalate` skip output lock | `resurrection_service.py:63-146` | Nested lock like batch |
| P2-9 | `repair_header` `exists()` before sandbox | `mcp_server.py:360-367` | Validate first |
| P2-10 | Cluster truncation log-only | `reassembler.py:41-50` | Structured audit artifact |
| P2-11 | `UNDELETE_NUM_WORKERS` / `CHUNK_SIZE` unused | `config.py` vs `pipeline.py` | Pipeline must read the documented names |
| P2-12 | Heartbeat timeout hardcoded 15s | `ipc.py:123` | `>= 3 × HEARTBEAT_INTERVAL` |
| P2-13 | GUI emits mutable `bytearray` | `bridge.py:105-107` | Emit `bytes(map_data)` |
| P2-14 | New Scan `addLayout(row)` twice | `new_scan.py:64,84` | Delete duplicate |
| P2-15 | Dashboard copy violates ADR-006 | `dashboard.py:28-33` (“hallucination”, “Powered by AI”) | Pipeline language |
| P2-16 | New Scan “AI Header Hallucination” checked | `new_scan.py:98-99` | Phase-2 wording; default off or honest |
| P2-17 | Results not refreshed after resurrect | `main_window.py:189-197` | Reload listing |
| P2-18 | Unexpected worker death → “Recovery Complete” empty | `main_window.py:209-225` | Failed/cancelled page |
| P2-19 | `scan --json` still tqdm | `cli.py:82` | `disable=quiet or json_output` |
| P2-20 | `scan --genetic` no-op | `cli.py:55` | Remove flag |
| P2-21 | TUI SIGINT `sys.exit(0)` | `cli_ui.py:90-93` | Exit 2 after checkpoint |
| P2-22 | Lock unlink-after-unlock / stale unlink | `output_lock.py:163-220` | Do not unlink while another flock may exist |
| P2-23 | `mp.Queue` still pickles the frame | `ipc.py` + `pipeline.py` queues | Claim gap vs ADR-004. Bytes pipe / `send_bytes`. **Do not** start this in RC3 unless extra budget. |
| P2-24 | Schema TS incomplete / `BlockResult` not exported | `export_schemas.py` | Add model; CI generate TS |
| P2-25 | PyInstaller `--windowed` on CLI + no manuals in datas | `build_release.sh`, spec | Split GUI/CLI; add README/USER_MANUAL |
| P2-26 | `.desktop` hardcodes `/home/carlos/undeletion` | `undeletion-ai.desktop` | Install-prefix |
| P2-27 | Dockerfile uses `requirements.txt` not lock | `Dockerfile:16-20` | Install from `requirements.lock` |
| P2-28 | SF-2 MB-cap test uses count cap | `test_p0_resource_lifecycle.py:114-123` | Exercise real MB path |
| P2-29 | Destructive IPC poison test is theater | `tests/destructive/test_ipc_poisoning.py` | Real framed payload; include in CI |
| P2-30 | MCP errors are ad-hoc strings | `mcp_server.py` | JSON error envelope |
| P2-31 | Entropy max 7.9 can drop JPEG/ZIP bodies | `triage.py:8-40` | Document + measure; do not silently “tune” without protocol |

### P3 — backlog (do not mix into P0 PRs)

- Dual “bridge” / dual “triage” names (A2-1).
- `NUM_WORKERS` in config unused; `BATCH_SIZE` unused; `PipelineConfig` unused.
- MCP token `!=` vs `hmac.compare_digest`.
- IPC extra trailing bytes truncated not rejected.
- `resurrected/path.name` collisions.
- Sidebar “Support Development” dead.
- `ResultsPage.resurrect_requested` unused.
- Label 0 (CNN 7-class) not in `CLASS_MAP` (likely “unknown” — document).
- `verify_release.py` hardcodes `0.1.0-rc2`.
- Tribunal does not run `verify_release.py`; feature branches only CI via PR to `main`.

---

## 5. Closed / do not reopen

SF-1 scratch-only cleanup · SF-2 fragment caps · SF-3 pause budget · MCP fail-closed when `UNDELETE_RELEASE=1` · unique recovered names · contiguous noise runs · empty-image mmap · non-writable torch copy · atomic recovered/manifest writes · output lock on full recovery · arena respawn on exit 0 **when it is a true arena reset** · Bandit gate · lockfiles · SBOM · peer-handoff-v1 · scale spike deferred IPC.

Architecture A1-3 / A1-4 / A2-3: **addressed on this branch**. A1-1/A1-2 session bag: **Phase 2 (RecoverySession), not RC3 product**.

---

## 6. Phased workplan to RC

Execute **in order**. Do not combine a product-behavior PR with RecoverySession. Each phase is one OpenCode session (or one PR) unless noted.

### Phase 0 — Stewardship (no product behavior)

**Goal:** Safe starting point for the rest.  
**PR:** `docs+chore: RC3 handover; HANDOVER rewrite; ROADMAP ticks; schema verify is a real diff`

- Rewrite root `HANDOVER.md` from this document (current branch, 192 tests, RC2 tag, no `/media/carlos` GGUF).
- Tick ROADMAP: rc2 tag, arch Phase 1 (note: merge pending), libmagic in Docker.
- Fix `export_schemas.py --verify` to diff against committed schemas (P1-10). Add `BlockResult` to export.
- Do **not** bump `src/version.py` yet.
- Do **not** merge to `main` until Phase 1 tests are green if you already have product fixes stacked; otherwise merge hygiene-only first.

**Acceptance:** `python3 scripts/export_schemas.py --verify` fails if a committed schema is stale; `HANDOVER.md` matches `git describe` / test count.

### Phase 1 — Forensic completeness (P0 + checkpoint family)

**Goal:** Resume cannot silently skip or duplicate evidence. MCP cannot delete operator trees.

Fixes: P0-1, P0-2, P0-3, P1-1, P1-2, P2-2, P2-3 (checkpoint bind).

**Files:** `scan_service.py`, `pipeline.py` (only if needed for chunk_id), `mcp_server.py`, `gui/bridge.py`, new tests.

**Do not:** RecoverySession, IPC rewrite, GUI chrome, clusterer weights.

**Acceptance:** new resume tests green; MCP rmtree test green; existing protocol packs still meet `phase_violation_count=0`.

### Phase 2 — Fail-loud pipeline + resource honesty

**Goal:** Hangs and silent truncation become explicit stops.

Fixes: P1-3, P1-4, P1-11, P1-13, P2-11, P2-12.

**Files:** `pipeline.py`, `ipc.py` (timeout only), `disk_ops.py`, `reassembly_service.py`, `config.py` wiring, CLI exit codes.

**Acceptance:** SIGKILL-during-full-queue raises `ScanIncompleteError` within a deadline; `UNDELETE_NUM_WORKERS` actually changes worker count; tail bytes fail-loud or are scanned; recovery cap does not look complete.

### Phase 3 — GUI/Docker/packaging ship blockers

**Goal:** Default operator paths work; cancel/settings are honest.

Fixes: P1-5, P1-6, P1-7, P1-8, P1-9, P1-12, P2-13–P2-18, P2-25–P2-27 as time allows.

**Do not:** rewrite the GUI. Minimal diffs.

**Acceptance:** compose CLI output path validates; compose MCP not fail-open; cancel never `terminate()`; settings either work or are disabled; escalate uses healthy threshold.

### Phase 4 — Integrity consistency (was Arch Phase 3)

**Goal:** Crash-safe fragments + auditable truncation.

Fixes: P2-1, P2-5, P2-6, P2-8, P2-10, P2-22, P2-28.

Optional same PR: P2-4 (embedder: **physical-run fallback + audit note** if no weights file exists — do not invent a new model).

### Phase 5 — Architecture RecoverySession (was Arch Phase 2) → `v0.1.0-rc4`

**Only after RC3 is tagged.** Behavior-preserving.

- `RecoverySession` / `FragmentStore` / `ArtifactStore`
- Services take Session, not full Manager
- Retire monkeypatch re-exports (A1-2)
- New ADR-008

**Do not** mix with P0/P1 product fixes.

### Phase 6 — RC3 release engineering

**After Phases 0–3 are on the intended ship branch** (Phase 4 can slip to rc3.1).

- Bump `src/version.py` → `0.1.0-rc3`
- `LockMetadata.version` from `src.version` (stop hardcoding)
- Update `scripts/verify_release.py` expected version
- Regen SBOM
- `docs/release/RELEASE_NOTES_v0.1.0-rc3.md` + known limitations + deploy checklist
- Allowed/forbidden claims **unchanged** (ADR-006)
- `python3 scripts/verify_release.py` full (pytest included)
- Protocol: `txt-header-wipe-contig-v1` + `mixed-noise-v1` `--rules-only`
- Tag **manually** after green: `v0.1.0-rc3`

---

## 7. Suggested PR / OpenCode session map

| Session | Title | Risk |
|---------|-------|------|
| 0 | HANDOVER rewrite + schema verify-is-diff | None |
| 1 | Checkpoint resume + GUI complete flag + MCP rmtree | Medium (scan path) |
| 2 | Pipeline fail-loud + env knobs + disk tail + recovery cap | Medium |
| 3 | Docker/GUI cancel/settings/escalate gate/build.sh | Medium |
| 4 | Atomic fragments + truncation audit + MP4 gate | Medium |
| 5 | RecoverySession (rc4) | Medium — **separate tag** |
| 6 | Version/docs/SBOM/tag rc3 | Low if 1–3 done |

Do not combine session 5 with 1–3.

---

## 8. Verification gates (every code phase)

```bash
export PYTHONPATH=$(pwd)
export QT_QPA_PLATFORM=offscreen
source .venv/bin/activate
ruff check src/ tests/
bandit -c bandit.yaml -r src/ -ll
python3 -m pytest tests/ --ignore=tests/destructive -q
```

If scan/reassembly/MCP touched:

```bash
python3 -m pytest tests/destructive -q
python3 scripts/run_benchmark_protocol.py --case txt-header-wipe-contig-v1 --rules-only
python3 scripts/run_benchmark_protocol.py --case mixed-noise-v1 --rules-only
```

If GUI touched: `python3 -m pytest tests/test_gui_lifecycle.py -q`  
If contracts touched: `python3 scripts/export_schemas.py --verify`

---

## 9. Global hard rules for OpenCode (paste every session)

```
You are implementing Undeletion at /home/carlos/undeletion.

Read first:
  reports/audits/RC3_AUDIT_AND_OPENCODE_HANDOVER.md
  docs/ADR-006-product-positioning.md
  docs/philosophy/WHAT_UNDELETION_IS_NOT.md
  docs/ADR-005-resurrection-architecture.md

Hard rules:
- Pipeline > Model. Product is classify → cluster → reassemble → triage → [explicit resurrect].
- Never silently repair in Phase 1.
- Not a PhotoRec replacement. No superiority claims. No file-count marketing.
- Do not reopen closed P0s in docs/validation/TECHNICAL_AUDIT.md unless a regression test fails.
- Do not start RecoverySession, shared-memory IPC, or new third-party deps unless the phase says so.
- IPC payloads stay orjson + Pydantic (no pickle payloads). Do not add pickle.
- Outputs must pass path sandboxes.
- Names encode role. No silent defaults. No print-for-control-flow.
- Minimal diff. Existing tests: extend, do not replace.
- New third-party packages are NEEDS_APPROVAL — do not pip install new names.
- After code: ruff, bandit -ll, pytest as in §8. Do not claim tests passed unless executed.

Bootstrap:
  source .venv/bin/activate && export PYTHONPATH=$(pwd) && export QT_QPA_PLATFORM=offscreen
```

---

## 10. Copy-paste OpenCode prompts (one per phase)

### Prompt — Phase 0 (docs + schema verify)

```
Implement ONLY Phase 0 from reports/audits/RC3_AUDIT_AND_OPENCODE_HANDOVER.md.

Work:
1. Rewrite HANDOVER.md to current tree (branch arch/phase1-hygiene, tag v0.1.0-rc2 at fbb7b9c, 192 tests, version 0.1.0-rc2, GGUF via UNDELETE_REPAIRER_PATH / models dir — not /media/carlos). Keep product identity and engineering filter. Point “resume” at this RC3 audit for bugs.
2. Tick ROADMAP.md items that are actually done (rc2 tag, arch phase 1 on this branch, libmagic in Docker). Leave RecoverySession unchecked.
3. Fix scripts/export_schemas.py --verify so it compares generated schemas to committed files in a temp dir (git diff / filecmp). Must FAIL if schemas/ is stale. Include BlockResult in ALL_MODELS.
4. Do not change recovery behavior, version string, or GUI.

Verify: ruff; pytest tests/test_architecture_hygiene.py -q; python3 scripts/export_schemas.py --verify
```

### Prompt — Phase 1 (P0 checkpoint + MCP rmtree)

```
Implement ONLY Phase 1 from reports/audits/RC3_AUDIT_AND_OPENCODE_HANDOVER.md (P0-1, P0-2, P0-3, P1-1, P1-2, P2-2, P2-3).

Required behavior:
- Checkpoints record image sha256, file size, block size, contiguous covered frontier OR completed chunk ids, and a `complete` bool.
- Resume never skips holes; never duplicates indices; never starts from a mid-yield original_idx as if it were a prefix.
- GUI scans (reporter=None) still write a terminal complete checkpoint when the generator finishes.
- Failed checkpoint writes fail the scan (no swallow).
- Mismatched image vs checkpoint raises.
- Resume recounts fragment store bytes/count from disk before applying caps.
- MCP _evict_cache_entry / clear_scan_cache must not rmtree operator output_dir. Only engine-owned temp scan cache dirs.

Add tests (do not delete existing test_save_state.py — extend):
- multi-worker out-of-order checkpoint resume uniqueness + coverage
- run_scan reporter=None writes complete=true
- MCP clear/evict preserves planted healthy/evidence.bin
- resume recounts fragment caps

Do not touch RecoverySession, Docker, GUI chrome, or IPC transport.
Verify per §8 including mixed-noise and txt-header-wipe protocol if scan_service.py changed.
```

### Prompt — Phase 2 (fail-loud pipeline)

```
Implement ONLY Phase 2 from reports/audits/RC3_AUDIT_AND_OPENCODE_HANDOVER.md (P1-3, P1-4, P1-11, P1-13, P2-11, P2-12).

Required behavior:
- While input_queue.full(), drain heartbeats/status and detect dead workers; timeout → ScanIncompleteError (no infinite spin).
- Worker FATAL must not exit 0; parent must not treat FATAL as arena reset.
- UNDELETE_NUM_WORKERS and UNDELETE_CHUNK_SIZE (documented names) must be honored by ProcessingPipeline. Keep UNDELETE_WORKERS as alias if needed.
- HeartbeatMonitor timeout >= 3 * UNDELETE_HEARTBEAT_INTERVAL_SEC.
- Disk images with size % 512 != 0: fail loud OR scan the tail; never report complete coverage while unread bytes remain. Empty 100-byte “success” is a bug.
- Hitting MAX_RECOVERY_SIZE_MB must not look like a complete successful RecoverResponse (incomplete flag or raise + CLI non-zero). Persist skipped clusters.

Tests: backpressure+SIGKILL; FATAL poison ≠ respawn; env knobs; tail image; recovery cap incomplete.
Do not rewrite IPC off mp.Queue in this phase.
Verify §8 + destructive tests.
```

### Prompt — Phase 3 (GUI / Docker / packaging)

```
Implement ONLY Phase 3 from reports/audits/RC3_AUDIT_AND_OPENCODE_HANDOVER.md.

Required:
- docker-compose CLI output path must pass validate_output_path inside the image (P1-5).
- docker-compose MCP: UNDELETE_RELEASE=1, no default changeme token, do not bind 0.0.0.0 unless documented; mcp_server __main__ shares CLI fail-closed/warn (P1-6).
- GUI: never QThread.terminate(); cooperative cancel during reassembly; join ResurrectWorker on close (P1-7).
- Settings: wire UNDELETE_MAX_RECOVERY_MB / workers to the same env names Phase 2 honors, OR disable controls with honest copy. No placebo (P1-8).
- packaging/build_release.sh must not rm tracked *.spec (P1-9).
- escalate_repair uses the same integrity_threshold as resurrect_file before writing resurrected/ (P1-12).
- Fix new_scan.py duplicate addLayout(row). Emit bytes() snapshots for disk map. After resurrect, reload results. Do not show Recovery Complete on crash (P2-13,14,17,18).
- Replace dashboard/new_scan “hallucination” / “Powered by AI” copy with ADR-006 pipeline language (P2-15, P2-16).

Do not implement RecoverySession. Do not add PhotoRec. Do not change Phase 1 to auto-resurrect.
Verify: pytest tests/test_gui_lifecycle.py tests/test_security.py tests/test_mcp_recovery.py -q plus ruff.
```

### Prompt — Phase 4 (integrity consistency)

```
Implement ONLY Phase 4 from reports/audits/RC3_AUDIT_AND_OPENCODE_HANDOVER.md.

- Atomic fragment writes (write_atomic). Short/empty fragment on load → fail loud.
- Structured cluster truncation audit (UNDELETE_MAX_FRAGMENTS) on RecoveredFileEntry or candidate_rejections / dedicated JSON.
- MP4 assess: no boxes ⇒ reject (fix fall-through in candidate_evidence.py:138-142).
- _get_recover_response must not return in-memory response for a different output_dir.
- resurrect_file/escalate take the output lock (nested if batch holds it).
- output_lock: do not unlink in a way that splits the flock inode (P2-22). Add a contended stale-lock test.
- Fix test_scan_aborts_on_fragment_mb_cap to actually hit the MB cap.

If no embedder weights exist under models/, do not train a new net. Either skip loading and cluster by physical contiguity with an audit note, or document degraded clustering in KNOWN_LIMITATIONS. Do not silently use random Conv1d weights without a decision record.

Verify §8 + txt-header-wipe + mixed-noise protocol.
```

### Prompt — Phase 5 (RecoverySession — rc4 only)

```
Implement Architecture Phase 2 ONLY as specified in reports/audits/ARCHITECTURE_AUDIT_RC2.md and ADR-007 follow-ups.

- Extract RecoverySession (paths, active_groups, reporters, models, triage_router, diagnostics).
- Services take Session, not full Manager. Ports: FragmentStore, ArtifactStore.
- Retire manager monkeypatch re-exports; tests patch config or ports.
- Public CLI/GUI/MCP API unchanged. No product features in this PR.
- Add ADR-008.

Acceptance: no services→manager import need at runtime; protocol packs green; architecture hygiene tests updated.
Do this only after v0.1.0-rc3 is tagged.
```

### Prompt — Phase 6 (tag rc3)

```
Release engineering for v0.1.0-rc3. Do not add features.

- src/version.py = 0.1.0-rc3; LockMetadata.version from src.version
- Update scripts/verify_release.py expected version
- python3 scripts/generate_sbom.py
- Release notes + known limitations + deploy checklist + tag message (copy RC2 claims discipline)
- python3 scripts/verify_release.py  (full, including pytest)
- Protocol txt-header-wipe-contig-v1 and mixed-noise-v1 --rules-only
- Print the exact git tag command; do not push; there is no origin unless the operator adds one.

Forbidden claims remain those in docs/release/RELEASE_NOTES_v0.1.0-rc2.md.
```

---

## 11. What OpenCode should ask the operator (STOP/ASK)

Only if a phase cannot proceed:

1. **Git remote / GitHub org** — none configured. Tag/push is operator-owned.
2. **Embedder weights** — there is no `models/best_embedder.pth`. Phase 4 must choose physical-run clustering vs a new training job (training is **out of RC3 scope** unless requested).
3. **IPC pickle transport (P2-23)** — replacing `mp.Queue` is a large change; deferred to a dedicated security PR after rc3 unless the operator wants it in Phase 2.

If the operator is silent, OpenCode follows the phase prompt and leaves those three alone.

---

## 12. Honest residual after RC3

Even a perfect RC3 is still:

- Lab / specialist, not consumer GA
- Synthetic sealed images, not multi-GB hostile drives
- Not a PhotoRec replacement
- GGUF optional and unbundled
- Manager session bag remains until rc4
- IPC still uses `mp.Queue` pickle for the **envelope** until a dedicated PR
- Cluster policy / compact checkpoints still deferred (scale spike)

Ship claim remains:

> When file carving reaches its limits, Undeletion continues with an auditable reconstruction phase.

---

*Generated from live tree `030cf87` on 2026-08-27. Prefer this file over HANDOVER.md and over chat memory.*

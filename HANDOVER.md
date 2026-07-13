# Undeletion — Project Handover Document

**Date:** 2026-07-13  
**Author context:** Deep audit + RC1 freeze session.  
**Purpose:** Enable **any** human or AI tool to resume work without prior chat context.  
**Workspace:** `/home/carlos/undeletion`  
**Branch:** `main`  
**Freeze status:** **RC1 FROZEN** (2026-07-13) — git tag **`v0.1.0-rc1`** on `main` (run `git rev-parse v0.1.0-rc1^{commit}` for the tip SHA).

---

## 0. Read this first (30 seconds)

| Fact | Detail |
|------|--------|
| **What it is** | Evidence-guided **forensic reconstruction engine** — a *decision pipeline over fragmented evidence*, not “AI magic undelete” |
| **Core invariant** | **Pipeline > Model** — classify → cluster → reassemble → triage → repair |
| **Product law** | Phase 1 never silently auto-repairs; Phase 2 (Resurrect) is explicit |
| **vs PhotoRec** | Complementary next stage when carving ends — **not** a PhotoRec replacement war |
| **Maturity** | Engineering RC1 on disk; **git history is NOT RC1** (see §2) |
| **Tests** | **122 collected**; last full core run was green (see §8) |
| **Single source of product truth** | [`docs/ADR-006-product-positioning.md`](docs/ADR-006-product-positioning.md) |

If you only open three files after this one:

1. [`docs/ADR-006-product-positioning.md`](docs/ADR-006-product-positioning.md)  
2. [`docs/philosophy/WHAT_UNDELETION_IS_NOT.md`](docs/philosophy/WHAT_UNDELETION_IS_NOT.md)  
3. [`CHECKPOINT_RC1.md`](CHECKPOINT_RC1.md)

---

## 1. Product identity (do not lose this)

### Essence

Undeletion is **not** primarily a recovery tool or a repair tool.

It is a **decision pipeline over fragmented evidence**.

**Promise (robust):**  
> Explicit, auditable, reproducible decisions about how to attempt reconstruction — including why we reconstructed, failed, or **stopped**.

**Promise (fragile — do not sell):**  
> “We always reconstruct / we beat PhotoRec.”

### Category labels (prefer in this order)

1. Decision pipeline over fragmented evidence  
2. Evidence-Guided Reconstruction Engine  
3. Forensic Reconstruction Engine  
4. Avoid leading with “AI Engine”

### Pipeline stages (the product)

```
classify → cluster → reassemble → triage → repair
```

| Stage | Decision |
|-------|----------|
| Classify | What is this block? (heuristic + optional CNN) |
| Cluster | Which fragments belong together? |
| Reassemble | What order? (contiguous disk order / beam / genetic) |
| Triage | healthy / corrupted / unrecoverable |
| Repair | Phase 2 only: rules → optional GGUF → validator gate |

**Pipeline > Model:** swap CNN or GGUF → still Undeletion. Remove pipeline/audit → no product.

### Verbs

| Verb | Meaning |
|------|---------|
| Recover / carve | Locate identifiable structure (classical tools; our Phase 1 surface) |
| Reconstruct | Decide how to restore coherence from evidence |
| Resurrect | Explicit repair under gates |
| Stop | Evidence insufficient — first-class success of *process* |

### Language discipline

Say **pipeline capabilities**, not feature bingo:

- Prefer: “Expanded reconstruction capability for PNG corruption patterns”  
- Avoid: “Added PNG support” / “New AI feature”

Full narrative: [`docs/VALUE_PROPOSITION.md`](docs/VALUE_PROPOSITION.md) · [`docs/philosophy/WHEN_CARVING_ENDS.md`](docs/philosophy/WHEN_CARVING_ENDS.md)

---

## 2. Repository state (CRITICAL — highest risk)

### Honest status (post-freeze)

| Item | Reality |
|------|---------|
| Target state after freeze | Commit on `main` + tag **`v0.1.0-rc1`** containing RC1 pipeline, docs, tests, case pack |
| Pre-freeze risk | RC1 lived largely uncommitted; **do not** reset hard to the old single initial commit |
| Resume from | `git checkout v0.1.0-rc1` or latest `main` after freeze |
| Large local artifacts | Still ignore/backup: `stress.img`, `dist/`, `.venv` — not part of the product tag |

### Resume from freeze

```bash
git checkout v0.1.0-rc1   # commit f786e33
source .venv/bin/activate
export PYTHONPATH=$(pwd)
# CNN weights are gitignored — ensure models/*.pth exist (or run scripts/setup_test_env.py for dummies)
ls models/best_classifier.pth models/best_sequencer.pth
pytest tests/ -q
```

Then continue from ROADMAP (more case packs, peer protocol, formats).

### Modified tracked files (high signal)

Core: `src/services/manager.py`, `src/utils/pipeline.py`, `src/utils/security.py`, `src/cli.py`, `src/mcp_server.py`, `src/models/ipc_contracts.py`, `src/data/corruptor.py`, GUI bridge/pages, tests, CI `tribunal.yml`, docs/README.

### Untracked paths that ARE part of the product (must not lose)

```
src/repair/                          # Layer 0 rules + Layer 1 GGUF bridge
src/utils/heuristic_classifier.py
src/services/diagnostics.py
src/services/triage_router.py
docs/ADR-004-security-sandbox.md
docs/ADR-005-resurrection-architecture.md
docs/ADR-006-product-positioning.md
docs/VALUE_PROPOSITION.md
docs/philosophy/
docs/validation/BENCHMARK_PROTOCOL.md
data/case_packs/txt-header-wipe-contig-v1/
scripts/seal_case_pack.py
scripts/run_benchmark_protocol.py
scripts/e2e_audit_run.py
requirements-dev.txt
schemas/* (many Phase1/2 contracts)
tests/test_security.py
tests/test_e2e_text_recovery.py
tests/test_benchmark_protocol.py
tests/test_rule_repair.py
tests/test_heuristic_classifier.py
tests/test_mcp_resurrect.py
tests/test_audit_fixes.py
tests/test_cli_agent_output.py
tests/test_diagnostics.py
HANDOVER.md                          # this file
```

### Suggested commit message (when ready)

```
RC1: two-phase recover/resurrect, security sandbox, positioning, sealed case pack

- Recover → Resurrect pipeline (ADR-005); rule + optional GGUF repair
- Heuristic classifier, contiguous reassembly, triage thresholds
- Security sandboxes + orjson IPC (ADR-004); MCP/CLI parity
- Product positioning ADR-006; philosophy docs; benchmark protocol
- Case pack txt-header-wipe-contig-v1 + seal/run scripts
- Expand tests to 122 collected
```

---

## 3. Environment bootstrap (any machine)

```bash
cd /home/carlos/undeletion   # or clone path
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -r requirements-dev.txt   # pytest, ruff, etc.
export PYTHONPATH=$(pwd)

# Models (bundled weights expected under models/)
ls -lh models/best_classifier.pth models/best_sequencer.pth

# Smoke
pytest tests/ -q
```

**Observed local env (audit machine):**

- Python **3.13.3** via `.venv` (~5.7G with torch)  
- Project tree ~1.2G excluding venv/dist (includes large `stress.img` etc.)  
- Models present: classifier ~4MB, sequencer ~8MB  

**System deps:** `libmagic` for `python-magic` (Docker installs `libmagic1`).  
**Optional GGUF:** not in repo; set `UNDELETE_REPAIRER_PATH` or use `--rules-only`.

**Portability footgun:** `src/config.py` defaults GGUF dir to `/media/carlos/data1/models` — always override with env on other machines.

---

## 4. Architecture map

### Entry points

| Surface | Path | Notes |
|---------|------|-------|
| CLI | `src/cli.py` | Typer: recover, resurrect, manifest, list-files, report, scan, mcp, gui, gui-desktop, escalate |
| MCP | `src/mcp_server.py` | FastMCP tools; token via `UNDELETE_MCP_TOKEN` |
| GUI | `src/gui/` | PySide6; bridges into manager |
| Orchestrator | `src/services/manager.py` | **Central brain** — start here for behavior changes |
| Workers | `src/utils/pipeline.py` | Ephemeral multiprocess scan (ADR-002) |
| IPC | `src/utils/ipc.py` + `src/models/ipc_contracts.py` | Frame-length + orjson + Pydantic (ADR-001/003) |
| Security | `src/utils/security.py` | Path sandboxes (ADR-004) |
| Repair | `src/repair/` | rules/* + resurrection_bridge.py |
| Heuristics | `src/utils/heuristic_classifier.py` | Magic/ASCII refine CNN labels |
| Config | `src/config.py` | Env-driven thresholds and model paths |
| Contracts export | `scripts/export_schemas.py` | `python3 scripts/export_schemas.py --verify` |

### Two-phase workflow (ADR-005)

```bash
# Phase 1 — reconstruct + triage (no GGUF)
python3 src/cli.py recover <image.img> ~/undeletion_output/

# Phase 2 — explicit repair
python3 src/cli.py resurrect ~/undeletion_output/ --rules-only
# or with GGUF:
export UNDELETE_REPAIRER_PATH=/path/to/model.gguf
python3 src/cli.py resurrect ~/undeletion_output/
```

**Output buckets:** `healthy/` · `corrupted/` · `unrecoverable/` · `resurrected/` · `still_broken/`  
**Artifacts:** `corruption_manifest.json`, `recover_response.json`, audit reports.

### MCP agent flow

```
scan_disk_image → recover_files → get_corruption_manifest
  → resurrect_batch → get_recovery_report
```

Also: `list_recovered_files`, `resurrect_file`, `repair_header`, `escalate_repair`, `clear_scan_cache`.

### ADRs (all under `docs/`)

| ADR | Topic |
|-----|--------|
| 001 | Frame-length IPC |
| 002 | Ephemeral workers / arena reset |
| 003 | Pydantic-first contracts |
| 004 | Security sandbox |
| 005 | Resurrection architecture (Recover → Resurrect) |
| 006 | **Product positioning / anti-drift** |

### Drift rejection example (ADR-006)

> “Have the LLM rewrite every corrupted file in Phase 1.”  
> **Reject** — collapses Reconstruct/Resurrect, kills auditability.

---

## 5. Environment variables (reference)

| Variable | Default / role |
|----------|----------------|
| `UNDELETE_IMAGE_ROOTS` | Allowlist for disk image reads |
| `UNDELETE_STRICT_READ_PATHS` | `1` by default |
| `UNDELETE_MAX_IMAGE_SIZE_GB` | Optional max image size |
| `UNDELETE_MCP_TOKEN` | MCP auth |
| `UNDELETE_MCP_HOST` / `PORT` | Default localhost |
| `UNDELETE_HEALTHY_THRESHOLD` | `0.85` |
| `UNDELETE_CORRUPT_THRESHOLD` | `0.30` |
| `UNDELETE_REPAIRER_PATH` | GGUF primary |
| `UNDELETE_REPAIRER_FALLBACK_PATH` | Smaller GGUF |
| `UNDELETE_REPAIR_N_CTX` / `THREADS` / `MIN_SCORE` | llama.cpp tuning |
| `UNDELETE_API_BOOST` | Cloud escalate; **off** by default |
| `UNDELETE_WORKER_MEM_LIMIT_MB` / `CPU_SEC` | Worker RLIMITs |
| `UNDELETE_NUM_WORKERS` / `CHUNK_SIZE` / `BATCH_SIZE` | Throughput |
| `UNDELETE_FORENSIC_HASH` | Source image hash |
| `UNDELETE_MODELS_DIR` | CNN weights dir |
| `LOG_LEVEL` | Logging |

Full tables also in `CHECKPOINT_RC1.md`.

---

## 6. Tests & CI

### Local

```bash
export PYTHONPATH=$(pwd)
source .venv/bin/activate

pytest tests/ -q                              # 122 collected
pytest tests/ --ignore=tests/destructive -q # core
pytest tests/destructive -q                   # blast radius / IPC
pytest tests/test_e2e_text_recovery.py -q     # inject txt → recover → resurrect
pytest tests/test_benchmark_protocol.py -q    # seal + protocol health
```

**Last verified (handover audit era):**

- Core (no destructive): green (~119 in one run; suite evolved to **122 total**)  
- Destructive: green  
- Benchmark protocol case pack: green (exit 0)

### CI

`.github/workflows/tribunal.yml` — ruff, core pytest, sovereign controls, destructive, security, schema export verify.

### Schema contracts

```bash
python3 scripts/export_schemas.py --verify
```

Schemas live in `schemas/` (JSON + `ipc_types.ts`).

---

## 7. Benchmark / evidence protocol

**Philosophy:** measure *how* before claiming *what*. No PhotoRec superiority claims without peer runs.

| Piece | Path |
|-------|------|
| Protocol | `docs/validation/BENCHMARK_PROTOCOL.md` |
| Case pack | `data/case_packs/txt-header-wipe-contig-v1/` |
| Seal | `python3 scripts/seal_case_pack.py --case txt-header-wipe-contig-v1` |
| Run | `python3 scripts/run_benchmark_protocol.py --case txt-header-wipe-contig-v1 --rules-only` |

**Sealed image SHA-256:**  
`0fe4f494a31d94dc3a0d9d0ee7c61f5b915d9e4813efcc6c4f3350e4212b7483`

**Honest results snapshot:**

- `exact_match_rate = 0` expected (8-byte header wipe irreversible)  
- similarity ~0.99, marker found, body-after-wipe ~1.0  
- `phase_violation_count = 0`  
- Phase 2 rules resurrect attempted  

Next packs (roadmap): non-contiguous fragments; JPEG/PNG; optional PhotoRec peer slot under same protocol.

---

## 8. Pipeline health notes (known behaviors)

| Observation | Guidance |
|-------------|----------|
| Header wipe → no exact SHA match | Correct; do not “fix” by inventing missing bytes without gates |
| Noise may produce junk `unrecoverable` files | Expected; false-file rate not yet vs carvers |
| Reassembler may pad to block size | Similarity metrics account for zip/original and strip variants |
| PyTorch warning non-writable numpy | Cosmetic in reassembler; optional future copy-fix |
| GGUF default path is machine-specific | Always set env or use `--rules-only` |
| Write sandbox | Outputs under `~/undeletion*`, `/tmp`, `/var/tmp` (see security.py) |
| Read sandbox | Images under `UNDELETE_IMAGE_ROOTS` / project `data/` |

---

## 9. Dependencies

**Runtime (`requirements.txt`):** torch, torchvision, numpy, scikit-learn, Pillow, rich, typer, python-magic, pydantic, orjson, portalocker, fastmcp, optional llama-cpp-python, openai, PySide6.

**Dev (`requirements-dev.txt`):** pytest, pytest-cov, ruff, psutil, bandit, pip-audit.

**Docker:** `Dockerfile` + `docker-compose.yml` — Python 3.13 slim, non-root user, libmagic, localhost MCP.

---

## 10. Roadmap (priority order for next human/tool)

1. **Freeze git RC1** — commit/tag everything intentional; #1 risk.  
2. **Portable GGUF defaults** — empty/unset instead of `/media/carlos/...`.  
3. **Expand case packs** — non-contig, JPEG/PNG header damage.  
4. **Peer tool slot** in protocol (PhotoRec optional) — still no general “we win” marketing.  
5. **Forensic report export** (JSON/PDF) as audit product.  
6. **Format plugins** that feed evidence stages, not signature checkbox wars.  
7. **FS metadata** (NTFS/APFS/ext4) only as reconstruction evidence.  
8. **Remove cloud escalate** when local path covers production.  

See [`ROADMAP.md`](ROADMAP.md).

---

## 11. Engineering filter (paste into design reviews)

Accept a change only if it improves at least one of:

1. Evidence quality at a pipeline stage  
2. Explicitness of a decision (including stop)  
3. Audit trail / agent visibility  
4. Integrity of triage or repair gates  
5. Local-first operability  

Reject if it mainly:

- Mimics carver breadth without reconstruction value  
- Hides inference as exact recovery  
- Silently couples Phase 1 to generative repair  
- Optimizes model demos over decision records  
- Requires cloud by default  

---

## 12. File map for common tasks

| Goal | Start here |
|------|------------|
| Change recovery behavior | `src/services/manager.py` |
| Worker/scan performance | `src/utils/pipeline.py` |
| Classification quality | `heuristic_classifier.py` + `models/fragment_classifier.py` |
| Reassembly order | `src/utils/reassembler.py`, manager contiguous fast path |
| Repair rules | `src/repair/rules/*.py` |
| GGUF repair | `src/repair/resurrection_bridge.py`, `services/bridge.py` |
| CLI flags | `src/cli.py` |
| MCP tools | `src/mcp_server.py` |
| Path security | `src/utils/security.py` |
| Contracts/schemas | `src/models/ipc_contracts.py` → export_schemas |
| Synthetic disks | `src/data/corruptor.py`, `scripts/seal_case_pack.py` |
| Positioning/copy | ADR-006, VALUE_PROPOSITION, WHAT_UNDELETION_IS_NOT |

Approx. **~6.3k LOC** under `src/**/*.py` (audit count).

---

## 13. Prompt for the next AI assistant

Copy-paste this when starting a new session:

```
You are continuing work on Undeletion at /home/carlos/undeletion.

Read HANDOVER.md, docs/ADR-006-product-positioning.md, and
docs/philosophy/WHAT_UNDELETION_IS_NOT.md before coding.

Hard rules:
- Pipeline > Model; product is classify→cluster→reassemble→triage→repair
- Never silently repair in Phase 1; Resurrect is explicit (ADR-005)
- Not a PhotoRec replacement; handoff when carving ends
- No superiority claims without sealed protocol + peer runs
- Working tree has RC1 largely UNCOMMITTED — do not discard untracked files
- Prefer process/audit improvements over new model fashion
- Outputs must pass path sandboxes; IPC is orjson+Pydantic only (no pickle)

Bootstrap: source .venv/bin/activate && export PYTHONPATH=$(pwd)
Verify: pytest tests/ -q
```

---

## 14. Documentation index

| Doc | Use |
|-----|-----|
| **HANDOVER.md** (this file) | Resume from cold start |
| README.md | Public narrative + quick start |
| CHECKPOINT_RC1.md | Env table + smoke resume |
| DEVELOPMENT_GUIDE.md | Structure + workflow |
| ROADMAP.md | Backlog |
| MANIFESTO.md | Collaborator tenets |
| USER_MANUAL.md | Operator workflow |
| docs/ADR-00*.md | Architecture decisions |
| docs/VALUE_PROPOSITION.md | Positioning / claims |
| docs/philosophy/* | Limits + carver handoff |
| docs/validation/BENCHMARK_PROTOCOL.md | How we measure |
| packaging/COMMERCIAL_GUIDE.md | Early commercial notes (aspirational) |

---

## 15. Audit summary (scores / honesty)

| Dimension | Assessment |
|-----------|------------|
| Architecture & separation | Strong (manager / pipeline / repair / contracts) |
| Security design | Strong (sandboxes, IPC, RLIMITs, MCP token) |
| Product positioning | Strong on disk (ADR-006 corpus) — protect it |
| Test depth | Strong for size (122, E2E, destructive, protocol) |
| **Git release hygiene** | **Weak** — RC1 not committed |
| Market differentiation | Defensible *if* process promise held; needs more sealed cases |
| Commercial packaging | Incomplete; do not oversell |
| Default GGUF path | Non-portable |

**Bottom line for the next owner:**  
The **engineering and philosophy are RC1-ready**. The **repository is not**. Your first act of stewardship is almost certainly **commit + tag without losing untracked RC1 files**, then continue expanding evidence packs and format reconstruction capabilities under ADR-006.

---

## 16. Farewell note

This project’s durable advantage is not a particular CNN or GGUF. It is a **governed decision pipeline** that can explain reconstruction, failure, and stopping — local-first, phase-separated, complementary to classical carving.

Keep **Pipeline > Model**. Keep **WHAT_UNDELETION_IS_NOT**. Commit the work.

Good luck with the next tools and the next stretch of the road.

---

*Handover generated from live workspace audit. Prefer repository state over chat memory.*

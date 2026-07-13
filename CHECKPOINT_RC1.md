# Checkpoint: Undeletion Engine — Release Candidate 1 (RC1)

**Date:** 2026-07-13 (frozen) · original RC1 content 2026-06-25  
**Status:** **RC1 FROZEN** — tag `v0.1.0-rc1` · Local-First Two-Phase Pipeline + E2E + protocol case pack

## Current Progress

The project is a decoupled, streaming-capable forensic tool with enterprise-grade security controls.

### Architecture (Decoupled & Streaming)

- **UndeletionManager (Service Layer):** Orchestrates scanning, clustering, reassembly, and repair.
- **True Streaming Pipeline:** Multi-process engine yielding results in real-time for TB-scale processing.
- **Portability:** Config via `src/config.py` with environment variable support.

### Security (ADR-004)

- Output sandbox with symlink-first resolution (`validate_output_path`)
- Read sandbox for disk images (`validate_read_path`, `UNDELETE_IMAGE_ROOTS`)
- Checkpoint path validation (`validate_checkpoint_path`)
- orjson IPC on all channels including worker input (`InputBatch`)
- Worker RLIMITs configurable via `UNDELETE_WORKER_MEM_LIMIT_MB` / `UNDELETE_WORKER_CPU_SEC`
- MCP token auth via `UNDELETE_MCP_TOKEN`
- Scan integrity: `ScanIncompleteError` on batch loss or worker death

### Core Components

- Fast Triage (vectorized Shannon Entropy)
- Heuristic Classifier (magic-byte + ASCII label refinement)
- AI Classifier (1D-CNN, 7 classes)
- Semantic Clusterer (DBSCAN)
- Reassembler (contiguous disk-order fast path + beam search + genetic)
- Rule Repair (Layer 0: jpeg, png, zip, docx, text)
- Resurrection Bridge (Layer 1: local GGUF via llama.cpp, optional)
- Multi-layer validators + content-type inference at triage

### Two-Phase Workflow (ADR-005)

```bash
python3 src/cli.py recover <image> <output>     # Phase 1
python3 src/cli.py resurrect <output> --rules-only   # Phase 2 (airgap)
```

### Interfaces

- **CLI:** `recover`, `resurrect`, `manifest`, `list-files`, `report`, `scan`, `mcp`
- **MCP Server:** `python3 src/mcp_server.py` or `python3 src/cli.py mcp`
- **Docker:** Non-root container, localhost MCP bind by default

### Test Status

**122 tests collected** (includes `test_e2e_text_recovery` and sealed case pack `test_benchmark_protocol`).

### Reconstruction evidence (protocol)

```bash
python3 scripts/seal_case_pack.py --case txt-header-wipe-contig-v1
python3 scripts/run_benchmark_protocol.py --case txt-header-wipe-contig-v1 --rules-only
```

See [docs/validation/BENCHMARK_PROTOCOL.md](docs/validation/BENCHMARK_PROTOCOL.md).

---

## Full handover

For a cold start (new machine, new assistant, or long pause), read **[HANDOVER.md](HANDOVER.md)** first — repository risk, architecture map, test status, and engineering filters.

## How to Resume after Restart

### 1. Environment Setup

```bash
cd ~/undeletion
source .venv/bin/activate
export PYTHONPATH=$PYTHONPATH:$(pwd)
```

### 2. Verify Installation

```bash
pip install -r requirements.txt
python -m pytest tests/ -q
```

### 3. Run a Smoke Test

```bash
python3 scripts/setup_test_env.py
python3 src/cli.py recover data/test_disks/test_disk.img ~/undeletion_output/
python3 src/cli.py resurrect ~/undeletion_output/ --rules-only
pytest tests/test_e2e_text_recovery.py -q
```

### Docker Mode

```bash
docker-compose up --build undeletion-cli
docker-compose up undeletion-mcp  # requires UNDELETE_MCP_TOKEN
```

---

## Enterprise Configuration

| Variable | Default | Purpose |
|----------|---------|---------|
| `UNDELETE_IMAGE_ROOTS` | `data/`, project root, `/tmp` | Allowed disk image read paths |
| `UNDELETE_MCP_TOKEN` | (unset) | MCP tool authentication |
| `UNDELETE_MCP_HOST` | `127.0.0.1` | MCP bind address |
| `UNDELETE_FORENSIC_HASH` | `1` | SHA-256 source image hash |
| `LOG_LEVEL` | `INFO` | Logging verbosity |
| `UNDELETE_WORKER_MEM_LIMIT_MB` | `8192` | Per-worker virtual memory cap |
| `UNDELETE_HEALTHY_THRESHOLD` | `0.85` | Triage → `healthy/` |
| `UNDELETE_CORRUPT_THRESHOLD` | `0.30` | Triage → `corrupted/` (between corrupt and healthy) |
| `UNDELETE_REPAIRER_PATH` | external GGUF path | Phase 2 local LLM (not bundled) |
| `UNDELETE_REPAIRER_FALLBACK_PATH` | 1.5B GGUF path | Smaller/faster GGUF fallback |
| `UNDELETE_REPAIR_N_CTX` | `2048` | llama.cpp context size |
| `UNDELETE_REPAIR_THREADS` | half CPU count | llama.cpp threads |
| `UNDELETE_API_BOOST` | `0` | Cloud escalation (off by default) |
| `UNDELETE_MCP_REQUIRE_TOKEN` | `0` | Fail closed if token unset when `1` |
| `UNDELETE_MAX_FRAGMENTS` | `100` | Beam reassembly fragment cap |
| `UNDELETE_MIN_FREE_DISK_MB` | `64` | Free-space floor before reassembly |
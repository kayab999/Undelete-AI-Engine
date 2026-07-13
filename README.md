# Undeletion — Evidence-Guided Reconstruction Engine

**RC1 frozen:** tag `v0.1.0-rc1` · see [HANDOVER.md](HANDOVER.md)

Traditional **file carving** recovers what still has enough structure to be identified. When a file is fragmented, partially overwritten, or metadata-damaged, the usual result is a corrupt file—or no result.

**Undeletion addresses that intermediate space.** It is not primarily a recovery tool or a repair tool. It is a **decision pipeline over fragmented evidence**: classify, reassemble, score, and optionally repair—with **explicit, auditable reasons** to reconstruct, fail, or stop. **Local-first.** No cloud required for the default path.

> When file carving reaches its limits, Undeletion continues with auditable reconstruction decisions.

We do **not** position as “a better PhotoRec.” PhotoRec-class tools own locate-and-extract. Undeletion owns the **next stage**: governed reconstruction (and optional resurrection) with a trail. See [ADR-006](docs/ADR-006-product-positioning.md) and [When Carving Ends](docs/philosophy/WHEN_CARVING_ENDS.md).

## The product is the pipeline (Pipeline > Model)

```
classify → cluster → reassemble → triage → repair
```

| Stage | Decision |
|-------|----------|
| **Classify** | What kind of evidence is this block? (heuristic + optional CNN) |
| **Cluster** | Which fragments belong together? |
| **Reassemble** | In what order? (contiguous disk order, or beam/genetic) |
| **Triage** | Healthy, repairable, or stop? → `healthy/` · `corrupted/` · `unrecoverable/` |
| **Repair** | Phase 2 only: apply rules / optional GGUF under validator gates—or leave `still_broken/` |

**Pipeline > Model.** Models are replaceable stages. In five years nobody will remember the GGUF; they will remember whether decisions were governed. Remove the pipeline and there is no product.

We promise **process**, not miracles: not “we always reconstruct,” but “we always decide explicitly and leave a trail.”

**Verbs:** carving **recovers**. Undeletion **reconstructs** (and may **resurrect**)—or **stops** with a reason.

## Two phases (never mixed silently)

1. **Recover / reconstruct** — scan → classify → cluster → reassemble → triage. No inline generative repair.  
2. **Resurrect** — explicit rules + optional local GGUF → validator gate → `resurrected/` or `still_broken/`.

```bash
source .venv/bin/activate
export PYTHONPATH=$PYTHONPATH:$(pwd)

# Phase 1
python3 src/cli.py recover data/test_disks/test_disk.img ~/undeletion_output/

# Phase 2 — rules only (airgap)
python3 src/cli.py resurrect ~/undeletion_output/ --rules-only

# Phase 2 — rules + local GGUF
export UNDELETE_REPAIRER_PATH=/path/to/qwen2.5-coder-3b-instruct-q4_k_m.gguf
python3 src/cli.py resurrect ~/undeletion_output/

# Agents / IDE
python3 src/cli.py mcp
```

## Documentation

| Document | Purpose |
|----------|---------|
| **[HANDOVER.md](HANDOVER.md)** | **Cold-start for any human/AI tool** — audit, git risk, bootstrap, filters |
| [Value proposition](docs/VALUE_PROPOSITION.md) | Pipeline > Model; process promise; claim discipline |
| [ADR-006 Positioning](docs/ADR-006-product-positioning.md) | Decision pipeline; drift filter for future engineering |
| [When carving ends](docs/philosophy/WHEN_CARVING_ENDS.md) | Handoff vs PhotoRec-class tools |
| [What Undeletion is not](docs/philosophy/WHAT_UNDELETION_IS_NOT.md) | Limits that build trust |
| [Benchmark protocol](docs/validation/BENCHMARK_PROTOCOL.md) | How we measure—before what we claim |
| [Technical audit](docs/validation/TECHNICAL_AUDIT.md) | Bug findings + fixes (code health) |
| [User Manual](USER_MANUAL.md) | Operator workflow |
| [Development Guide](DEVELOPMENT_GUIDE.md) | Structure & principles |
| [Roadmap](ROADMAP.md) | Post-RC1 objectives |
| [Manifesto](MANIFESTO.md) | Collaborator tenets |
| [Architecture ADRs](docs/) | IPC, workers, contracts, security, resurrection |
| [RC1 Checkpoint](CHECKPOINT_RC1.md) | Resume / env table |

## Security model (Enterprise RC)

- **Write sandbox:** Output and checkpoints under safe roots (`validate_output_path`).
- **Read sandbox:** Disk images under `UNDELETE_IMAGE_ROOTS`; sensitive paths blocked.
- **IPC:** orjson + frame-length prefixing — no pickle.
- **MCP:** `UNDELETE_MCP_TOKEN`; bind localhost by default.
- **Integrity:** Scans fail loud (`ScanIncompleteError`) on worker death or lost batches.

## Models (optional stages)

| Model | Size | Phase | Required? |
|-------|------|-------|-----------|
| `models/best_classifier.pth` | 4 MB | Reconstruct | Optional (heuristics-only degraded mode) |
| `models/best_sequencer.pth` | 8 MB | Reconstruct | Optional |
| GGUF repair model | ~1–2 GB | Resurrect | Optional (`--rules-only`) |

GGUF is external — not shipped. See [ADR-005](docs/ADR-005-resurrection-architecture.md).

## Tests & reconstruction evidence

```bash
pytest tests/ -q                              # 122 tests collected
pytest tests/test_e2e_text_recovery.py -q
pytest tests/test_benchmark_protocol.py -q

# Sealed case pack (protocol: measure before claim)
python3 scripts/seal_case_pack.py --case txt-header-wipe-contig-v1
python3 scripts/run_benchmark_protocol.py --case txt-header-wipe-contig-v1 --rules-only
```

See [Benchmark protocol](docs/validation/BENCHMARK_PROTOCOL.md) — first pack is Undeletion-only; no peer superiority claims.

---
*Evidence-guided reconstruction. Local-first. Part of the Sovereign Tools Ecosystem.*

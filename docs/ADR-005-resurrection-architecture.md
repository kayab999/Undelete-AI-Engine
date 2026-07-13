# ADR-005: Resurrection Architecture (Recover → Resurrect)

## Status
Accepted

## Context
Undeletion AI serves two distinct workflows:
1. **Recover** — scan, reassemble, validate (Recuva-class undelete).
2. **Resurrect** — repair corrupted subsets offline via rules + local GGUF.

External agents (Cursor, CI pipelines) are the primary consumers. CLI and MCP must expose identical capabilities with structured Pydantic JSON — the PySide6 GUI is a human convenience layer.

## Decision

### Two-phase pipeline
- **Phase 1** (`run_full_recovery` / `recover`): scan → heuristic + CNN classify → cluster → reassemble → content-aware validate → triage into `healthy/`, `corrupted/`, `unrecoverable/`. No inline AI repair.
- **Phase 2** (`resurrect_batch`): read `corruption_manifest.json` → Layer 0 rules → Layer 1 GGUF patches → re-validate → `resurrected/` or `still_broken/`.

### Phase 1 classification & reassembly (2026-06 audit fixes)
- **Heuristic pre-filter** (`src/utils/heuristic_classifier.py`): magic-byte and ASCII/text detection refines CNN labels before fragments are grouped. Prevents plain-text blocks from being mislabeled as binary formats.
- **Contiguous fast path**: when clustered fragments are physically adjacent on disk, reassembly concatenates in block-index order instead of beam search (avoids scrambled output on sequential injections).
- **Content-type inference**: post-reassembly scoring can override the CNN bucket type when validators score higher on an inferred type (e.g. assembled bytes are clearly text).
- **Salvage triage**: recognizable content that would score `unrecoverable` may be promoted to `corrupted/` when inferred-type validation exceeds `UNDELETE_CORRUPT_THRESHOLD`.

### Triage thresholds
- `UNDELETE_HEALTHY_THRESHOLD` (default 0.85) → `healthy/`
- `UNDELETE_CORRUPT_THRESHOLD` (default 0.30) → between thresholds → `corrupted/`
- Below corrupt threshold → `unrecoverable/`

### Repair layers
| Layer | Component | Scope |
|-------|-----------|-------|
| 0 | `src/repair/rules/` | JPEG SOI, PNG sig, ZIP/DOCX PK header, plain-text padding strip |
| 1 | `ResurrectionBridge` | Offset-aware GGUF patches via `LocalBackend` (chat completion), validator gate |
| 2 | `escalate_repair` | Cloud API — **disabled** unless `UNDELETE_API_BOOST=1` (candidate for removal) |

### Local GGUF configuration
GGUF models are **not bundled**. Set paths via environment:

| Variable | Purpose |
|----------|---------|
| `UNDELETE_REPAIRER_PATH` | Primary GGUF (default: Qwen2.5-Coder-3B-Instruct Q4) |
| `UNDELETE_REPAIRER_FALLBACK_PATH` | Smaller/faster fallback (1.5B Q4) |
| `UNDELETE_REPAIR_MODELS_DIR` | Directory prefix for default GGUF filenames |
| `UNDELETE_REPAIR_N_CTX` | llama.cpp context window (default `2048`) |
| `UNDELETE_REPAIR_THREADS` | llama.cpp thread count |
| `UNDELETE_REPAIR_MIN_SCORE` | Minimum validator score to accept a patch |

### Interface parity
Every MCP tool has a CLI equivalent. All responses are Pydantic models exported to `schemas/`. CLI supports `--json` and `--quiet`.

### Agent workflow
```
scan_disk_image → recover_files → get_corruption_manifest → resurrect_batch → get_recovery_report
```

### Offline contract
`rules_only=True` skips GGUF entirely for airgapped hosts. No network calls in Phase 1–2.

`include_unrecoverable=True` (CLI: `--include-unrecoverable`) extends Phase 2 to files in `unrecoverable/` as well as `corrupted/`. Use when Phase 1 salvage triage did not promote a repairable file.

## Consequences
- Breaking change: `recover_files` returns `RecoverResponse` JSON (human format via `format=human`).
- `repair_header` MCP tool delegates to `resurrect_file`.
- Corrupted files are not auto-repaired during recovery; agents must explicitly invoke Phase 2.
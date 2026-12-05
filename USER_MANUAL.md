# User Technical Manual — Undeletion AI Engine

## Overview

Undeletion uses a **two-phase** workflow:

1. **Recover** — scan a disk image, classify fragments, reassemble files, triage by integrity.
2. **Resurrect** — repair corrupted files with deterministic rules, optionally local GGUF.

Phase 2 is separate and must be invoked explicitly (CLI, MCP, or GUI).

## CLI Workflow

```bash
source .venv/bin/activate
export PYTHONPATH=$(pwd)

# Phase 1
python3 src/cli.py recover disk.img ~/undeletion_output/ --json

# Inspect results
python3 src/cli.py list-files ~/undeletion_output/
python3 src/cli.py manifest ~/undeletion_output/

# Phase 2 — rules only (no GGUF, airgap-safe)
python3 src/cli.py resurrect ~/undeletion_output/ --rules-only

# Phase 2 — rules + local GGUF
export UNDELETE_REPAIRER_PATH=/path/to/qwen2.5-coder-3b-instruct-q4_k_m.gguf
python3 src/cli.py resurrect ~/undeletion_output/

# Retry files that landed in unrecoverable/
python3 src/cli.py resurrect ~/undeletion_output/ --rules-only --include-unrecoverable
```

### Output directories

| Bucket | Meaning |
|--------|---------|
| `healthy/` | Integrity ≥ 0.85 — usable as-is |
| `corrupted/` | Repairable — Phase 2 target |
| `unrecoverable/` | Low integrity — use `--include-unrecoverable` to retry |
| `resurrected/` | Successfully repaired in Phase 2 |
| `still_broken/` | Phase 2 attempted but below threshold |

## GUI Usage

1. **Prepare your image**: Raw format (`.dd`, `.img`, `.raw`).
2. **New Scan**: Select image and output directory.
3. **Genetic Reassembly**: Enable for heavily fragmented, non-contiguous clusters (slower).
4. **AI repair**: Applies only during **Resurrect** (Phase 2), not during initial recovery.

## Understanding the Disk Map

- **Cyan**: JPEG fragments
- **Green**: PNG fragments
- **Yellow**: Text/log fragments
- **Red**: Junk or discarded blocks

Plain-text blocks are detected by ASCII heuristics even when the CNN mislabels them.

## Models

### Bundled (Phase 1)

- `models/best_classifier.pth` — fragment type CNN (~4 MB)
- `models/best_sequencer.pth` — continuity scorer (~8 MB)

Missing models → **degraded mode** (magic-byte + heuristic classification only).

### External GGUF (Phase 2, optional)

Not included in the repository. Recommended: **Qwen2.5-Coder-3B-Instruct Q4_K_M**.

```bash
export UNDELETE_REPAIRER_PATH=/path/to/qwen2.5-coder-3b-instruct-q4_k_m.gguf
export UNDELETE_REPAIRER_FALLBACK_PATH=/path/to/qwen2.5-coder-1.5b-instruct-q4_k_m.gguf  # optional
```

Use `--rules-only` when you do not want to load a GGUF at all.

## Safety Limits

| Variable | Default | Role |
|----------|---------|------|
| `UNDELETE_MAX_RECOVERY_MB` | 500 | Cap total **recovered file** bytes at reassembly |
| `UNDELETE_MAX_FRAGMENT_MB` | 2048 | Cap `.fragments/` growth during **scan** |
| `UNDELETE_MAX_FRAGMENT_COUNT` | 0 (off) | Cap number of fragment files during scan |
| `UNDELETE_MIN_FREE_DISK_MB` | 64 | Free-space floor before scan/reassembly |
| `UNDELETE_MAX_PAUSE_SEC` | ~half of worker idle | GUI pause auto-resumes after this budget |

Scratch cleanup only touches `output/.scratch` and `output/.tmp` — never `healthy/`, manifests, or audits.

### MCP (agents)

- **Default: stdio.** `undeletion-ai mcp` speaks over stdin/stdout, opens no port and
  requires no token.
- **HTTP is opt-in.** `undeletion-ai mcp --http` requires `UNDELETE_MCP_TOKEN` and
  `Authorization: Bearer <token>` on every request. Release builds refuse a
  non-loopback bind.
- `auth_token` as a tool argument is deprecated for one release: it is ignored and
  logs a warning. Use the HTTP header instead.
- `UNDELETE_MCP_REQUIRE_TOKEN` now only affects the legacy helper; stdio ignores it.

## Troubleshooting

- **Model not found**: Degraded mode activates; contiguous fragments still reassemble in disk order.
- **Lock contention**: Another operation is writing the same output dir. Wait for it to finish, or if the process is dead, remove `.undeletion.lock` only when no Undeletion PID is alive. Message includes holder PID and operation (`scan` / `full_recovery` / `resurrect` / …).
- **OOM**: Lower `UNDELETE_NUM_WORKERS` or `UNDELETE_REPAIR_N_CTX`.
- **Resurrect attempted 0**: No files in `corrupted/` — try `--include-unrecoverable` or lower `UNDELETE_CORRUPT_THRESHOLD`.
- **GGUF import error**: `pip install llama-cpp-python` or use `--rules-only`.

## Observability

- Logs: `logs/` (rotated at 5 MB, 5 backups)
- Forensic audit: `<output>/recovery_audit.json` (source image SHA-256)
- Agent contracts: `<output>/recover_response.json`, `corruption_manifest.json`

## Security

Output must be under `~/undeletion*`, `/tmp`, or `/var/tmp`. Disk images must be under `UNDELETE_IMAGE_ROOTS`. See [ADR-004](docs/ADR-004-security-sandbox.md).
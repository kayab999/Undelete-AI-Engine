# Undeletion Development Guide

Canonical guide to project structure, architectural principles, and development workflows.

## Product boundary (read first)

Before proposing features, read:

- [ADR-006 Product Positioning](docs/ADR-006-product-positioning.md) — what problem we own
- [What Undeletion Is Not](docs/philosophy/WHAT_UNDELETION_IS_NOT.md) — hard limits
- [When Carving Ends](docs/philosophy/WHEN_CARVING_ENDS.md) — handoff vs carvers

**Filter:** prefer work that improves evidence, **explicit decisions** (including stop), audit, triage/repair gates, or local-first operation.  
Do not chase “better PhotoRec” feature parity for its own sake. **Pipeline > Model.** The product is the decision pipeline:

```
classify → cluster → reassemble → triage → repair
```

Changelog language: **pipeline capabilities** (e.g. “expanded reconstruction capability for PNG corruption patterns”), not bare “added PNG support.”  
Measurement claims: only under [docs/validation/BENCHMARK_PROTOCOL.md](docs/validation/BENCHMARK_PROTOCOL.md).

## Project Structure

| Path | Purpose |
|------|---------|
| `src/` | Core engine, CLI, GUI, MCP server |
| `src/services/manager.py` | Central orchestrator facade (`UndeletionManager`) |
| `src/services/*_service.py` | Phase services (scan / reassembly / resurrection / audit) |
| `reports/audits/ARCHITECTURE_AUDIT_RC2.md` | Layers, cycles, coupling, remediation phases |
| `src/utils/heuristic_classifier.py` | Magic-byte + ASCII block label refinement |
| `src/utils/pipeline.py` | Ephemeral multiprocess scan workers |
| `src/repair/rules/` | Layer 0 deterministic repair (jpeg, png, zip, docx, text) |
| `src/repair/resurrection_bridge.py` | Layer 1 offset-aware GGUF patches |
| `docs/` | ADRs + product philosophy |
| `docs/philosophy/` | Positioning limits and carver handoff |
| `tests/` | Unit, integration, and destructive tests |
| `schemas/` | Pydantic JSON Schema exports |
| `models/` | Bundled PyTorch CNN weights (classifier + sequencer) |
| `scripts/e2e_audit_run.py` | Manual end-to-end corruption audit |
| `scripts/seal_case_pack.py` | Seal benchmark images + ground truth |
| `scripts/run_benchmark_protocol.py` | Run protocol metrics on a sealed case |
| `data/case_packs/` | Sealed reconstruction evidence packs |

## Architectural Principles

1. **Pydantic-First Contracts:** All IPC messages are strictly validated using Pydantic v2.
2. **Ephemeral Workers:** Workers respawn periodically to prevent memory fragmentation (ADR-002).
3. **IPC Frame-Length Prefixing:** All inter-process communication is length-prefixed (ADR-001).
4. **Absolute Path Safety:** I/O paths validated against sandbox rules (ADR-004).
5. **Two-Phase Separation:** Recover never invokes GGUF inline; Resurrect is explicit (ADR-005).
6. **Local-First:** Rules and bundled CNNs are the default; GGUF and cloud API are opt-in.
7. **Pipeline over models:** Stages and audit trails define the product; models are pluggable (ADR-006).
8. **Claim honesty:** No silent inference as “exact recovery”; failure buckets are first-class.
9. **Manager as facade:** Phase logic lives in services; public API stable (ADR-007). Session bag debt and follow-ups: [ARCHITECTURE_AUDIT_RC2](reports/audits/ARCHITECTURE_AUDIT_RC2.md).

## Dependency direction (allowed)

```text
entrypoints (cli / gui / mcp)
    → services.manager (facade)
        → phase services (scan / reassembly / resurrection / audit)
            → utils | models | repair
```

**Forbidden edges (do not introduce):**

```text
repair  ↛ services
utils   ↛ services | gui | entrypoints
models  ↛ services | gui
config  ↛ services
```

Name collisions to remember:

| Concept | Module | Role |
| --- | --- | --- |
| GUI workers | `src/gui/bridge.py` | Qt `QThread` workers |
| LLM backends | `src/repair/backends.py` | Local/cloud completion (canonical; legacy `src/services/bridge.py` retired) |
| Phase 2 wrapper | `src/repair/resurrection_bridge.py` | GGUF/rules application |
| Scan prefilter | `src/utils/triage.py` | Entropy / empty-block filter |
| Bucket routing | `src/services/triage_router.py` | integrity → healthy/corrupted/unrecoverable |

## Phase Overview

```
recover  → scan → classify (heuristic + CNN) → cluster → reassemble → triage
resurrect → rules → [optional GGUF] → validator gate → resurrected/ | still_broken/
```

## Development Workflow

1. **Position:** Check ADR-006 / WHAT_UNDELETION_IS_NOT — does this serve reconstruction after carving limits?
2. **Propose:** Create or update an ADR for architectural changes.
3. **Validate:** Add tests — unit tests for rules/heuristics; `test_e2e_text_recovery.py` for pipeline regressions.
4. **Implement:** Extend Pydantic contracts when adding MCP/CLI fields; run `python3 scripts/export_schemas.py --verify`.
5. **Document:** Keep `docs/`, `README.md`, and `USER_MANUAL.md` aligned; avoid AI-first marketing copy.

## Running Tests

```bash
source .venv/bin/activate
export PYTHONPATH=$(pwd)

pytest tests/ -q
pytest tests/test_heuristic_classifier.py tests/test_rule_repair.py -q
pytest tests/test_e2e_text_recovery.py -q          # ~30s integration
pytest tests/test_benchmark_protocol.py -q           # seal + protocol health
pytest tests/destructive/ -q                          # IPC stress / blast radius

# Sealed reconstruction evidence (ADR-006 / BENCHMARK_PROTOCOL)
python3 scripts/seal_case_pack.py --case txt-header-wipe-contig-v1
python3 scripts/run_benchmark_protocol.py --case txt-header-wipe-contig-v1 --rules-only
```

Optional GGUF tests require `llama-cpp-python` and `UNDELETE_REPAIRER_PATH` pointing at a valid GGUF file.

## Key Environment Variables

See `src/config.py` and [CHECKPOINT_RC1.md](CHECKPOINT_RC1.md) for the full table. Common overrides:

```bash
export UNDELETE_REPAIRER_PATH=/path/to/model.gguf
export UNDELETE_HEALTHY_THRESHOLD=0.85
export UNDELETE_CORRUPT_THRESHOLD=0.30
export UNDELETE_IMAGE_ROOTS=/tmp:$(pwd)/data
```
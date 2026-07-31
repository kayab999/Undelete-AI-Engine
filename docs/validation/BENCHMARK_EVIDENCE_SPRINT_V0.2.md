# Benchmark Evidence Sprint v0.2

**Status:** v0.2 **landed** + **mixed-noise-v1** (2026-07-30)  
**Date:** 2026-07-30  
**Governs:** [BENCHMARK_PROTOCOL.md](BENCHMARK_PROTOCOL.md) · [ADR-006](../ADR-006-product-positioning.md)  
**Prerequisite:** RC1 hardening closed (P0 lifecycle, P2 integrity, release engineering)

---

## Strategic context

Hardening is closed. The remaining bottleneck is **product evidence**, not silent failures:

> When file carving reaches its limits, Undeletion continues with an auditable reconstruction phase.

This sprint expands sealed case packs so that claim language stays protocol-bound.  
**No peer superiority claims** without sealed peer runs under the same protocol.

---

## Goals

1. Ship **≥3 new sealed case packs** beyond `txt-header-wipe-contig-v1`.
2. Cover layout classes already listed in the protocol:
   - non-contiguous fragments
   - header corruption
   - partial body / truncation
3. Keep **phase_violation_count = 0** and explainability artifacts on every run.
4. Document **limits of each case** (what it does *not* prove).

## Non-goals

- Feature parity with PhotoRec
- Marketing comparison tables
- New ML models
- GPU/CUDA as default

---

## Case pack roster (v0.2)

| Case ID | Stress | Corruption | Primary metrics |
|---------|--------|------------|-----------------|
| `txt-header-wipe-contig-v1` | Contiguous text | Header wipe | Existing baseline (v0.1) |
| `jpeg-noncontig-v1` | Non-contiguous JPEG | Fragment gaps | similarity / reordering / phase_violation=0 |
| `png-header-corrupt-v1` | Contiguous PNG | Header wipe | manifest + rules resurrect + triage |
| `zip-truncated-v1` | Contiguous ZIP | Tail truncate | stop correctness / unrecoverable / still_broken |
| `mixed-noise-v1` | Mixed types + junk | multi + noise | triage consistency, false_file_rate, phase=0 |

---

## Definition of Done (per pack)

- [ ] `definition.json` versioned under `data/case_packs/<id>/`
- [ ] `case_manifest.json` sealed with `image_sha256`
- [ ] `ground_truth.json` with hashes + `block_map`
- [ ] Deterministic re-seal (double seal → same SHA-256)
- [ ] `results/latest.json` from protocol runner (`--rules-only` default)
- [ ] `phase_violation_count == 0`
- [ ] Explainability: recover_response and/or corruption_manifest present when applicable
- [ ] Pytest coverage: seal determinism + (integration) pipeline health
- [ ] **Limits** documented in case `definition.json` → `known_limitations` or sprint doc

---

## Interpretation rules

| Result | Allowed language |
|--------|------------------|
| Pack passes criteria | “On this sealed case, pipeline decisions met protocol criteria” |
| Multiple packs pass | “Evidence across N sealed corruption classes” |
| Peer not run | **Do not** claim “better than PhotoRec” |
| Exact match fails but similarity/validator pass | Report as usable-but-imperfect; not exact |

---

## How to run

```bash
export PYTHONPATH=$(pwd)
source .venv/bin/activate

# Seal all packs
python3 scripts/seal_case_pack.py --all

# Run protocol (rules-only Phase 2)
python3 scripts/run_benchmark_protocol.py --case jpeg-noncontig-v1 --rules-only
python3 scripts/run_benchmark_protocol.py --case png-header-corrupt-v1 --rules-only
python3 scripts/run_benchmark_protocol.py --case zip-truncated-v1 --rules-only
python3 scripts/run_benchmark_protocol.py --case mixed-noise-v1 --rules-only

# Tests
pytest tests/test_benchmark_protocol.py -q
```

---

## Case limits (honest)

| Case | Does not prove |
|------|----------------|
| `jpeg-noncontig-v1` | General photo recovery on real drives; only synthetic non-contig layout |
| `png-header-corrupt-v1` | All PNG corruptions; only leading-byte wipe |
| `zip-truncated-v1` | Full archive forensics; only tail truncation of a tiny zip |
| `mixed-noise-v1` | Real multi-GB corpus; general superiority; false_file_rate is best-effort under noise |

---

## Exit criteria for sprint close

1. ~~Three+ packs sealed~~ (+ `mixed-noise-v1`) and covered by tests.  
2. Protocol `results/latest.json` per pack.  
3. Docs/audit updated.  
4. Zero PhotoRec superiority language.

---

*Evidence before claims. Pipeline > Model.*

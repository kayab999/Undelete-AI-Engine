# False-File Forensics & Junk Decision Hardening

**Date:** 2026-07-30  
**Case:** `mixed-noise-v1`  
**Status:** Landed

## Goal

Convert `false_file_rate` from a bare ratio into:

1. **Traceable analysis** (which baits / stages)
2. **Better stop decisions** (do not write without minimum format evidence)

Without gaming metrics by deleting outputs after the fact.

## Pipeline policy

Module: `src/utils/candidate_evidence.py`

Before writing a recovered file, reassembly requires **minimum format/body evidence**:

| Family | Minimum evidence |
|--------|------------------|
| JPEG | SOI + SOS or substantial non-null body |
| PNG | Signature + IHDR or substantial body |
| ZIP | PK local/EOCD or enough structure |
| Text | ≥64 printable chars; not highly repetitive orphan |

Also: single-block candidates with near-zero integrity score are not written.

Rejected candidates are logged to:

```text
<output>/candidate_rejections.json
```

## Protocol artifact

`results/latest.json` includes:

```json
"false_file_analysis": {
  "false_file_rate": 0.25,
  "rejections_before_write": N,
  "by_bait": [ { "bait_id", "rejected_before_write", "false_outputs_written", "suspected_cause", "suspected_stage" } ],
  "unmatched_outputs": [ ... ],
  "policy": "minimum_format_evidence_before_write + GT best-match attribution"
}
```

## Honest interpretation

- Lower `false_file_rate` is good only when **decisions** improve (rejections with reasons).
- Residual false files under noise are expected; they must remain **visible** in the analysis.
- No peer / PhotoRec claims.

## Mixed-noise snapshot (post-hardening, rules-only)

See committed `data/case_packs/mixed-noise-v1/results/latest.json` after re-run. Typical direction:

```text
phase_violation_count = 0
triage_consistency_rate = 1.0
all_success_criteria_met = true
false_file_rate reduced vs initial ~0.43 (exact value run-dependent)
false_file_analysis.by_bait present
```

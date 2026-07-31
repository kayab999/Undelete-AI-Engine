# Scale Spike Report

## Metadata

| Field | Value |
| --- | --- |
| Date (UTC) | 2026-07-30T22:40:51.673467+00:00 |
| Git | `997267b-dirty` |
| requirements.lock SHA256 | `2390b7f5291869bf8962b5684451067f3b1d594955be28356f8573d2d435f071` |
| Python | 3.13.3 |
| Platform | Linux-6.14.0-37-generic-x86_64-with-glibc2.41 |
| CPU count | 4 |
| Mode | rules-only (`run_full_recovery`) |
| N runs | 3 |

## Purpose

Measure **resource governance** under long scan / many interesting blocks.

Not a recovery-superiority benchmark. Not a peer comparison.

Questions answered:

1. Does Undeletion scale in a controlled way on a decoy-dense synthetic image?
2. Which component degrades first?
3. Which refactor is justified now?

## Case

| Field | Value |
| --- | --- |
| case_id | `long-scan-fragments-v1` |
| image size | 24 MB (`disk.img`) |
| image_sha256 | `0472a307162c6e4d…` (sealed) |
| GT files | 2 (`txt_anchor_01`, `png_header_01`) |
| junk_patterns | partial JPEG SOI ×1200, partial PNG sig ×600, noise ×400 |
| seed | 2026 |

## Runs

| run | wall_s | peak_rss_mb | fragments | frag_mb | ckpt_mb | rejections | error |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | 52.796 | 2207.78 | 1448 | 0.707 | 0.0246 | 0 |  |
| 2 | 96.758 | 2276.67 | 1448 | 0.707 | 0.0245 | 2 |  |
| 3 | 102.927 | 2292.14 | 1448 | 0.707 | 0.0245 | 0 |  |

## Aggregates

- wall_time_sec mean/max: **84.16** / **102.927**
- peak_rss_mb mean/max: **2258.86** / **2292.14**
- fragments count mean: **1448.0**
- checkpoint_mb mean: **0.0245**
- errors: **0** / 3

Supporting observation from quality re-run logs:

- scan ≈ **5 s**
- reassembly dominates remainder
- `UNDELETE_MAX_FRAGMENTS=100` truncation on a ~1444-fragment junk cluster

## Quality gates (protocol, rules-only)

No-regression gate (must hold for spike acceptance):

| Gate | Value |
| --- | --- |
| phase_violation_count | **0** |
| triage_consistency_rate | **1.0** |
| false_file_rate | **0.0** |
| all_success_criteria_met | **true** |
| recover_ok | **true** |
| scan_complete | **true** |
| output_file_count | 2 |

```json
{
  "phase_violation_count": 0,
  "all_success_criteria_met": true,
  "recover_ok": true,
  "scan_complete": true,
  "triage_consistency_rate": 1.0,
  "false_file_rate": 0.0,
  "output_file_count": 2
}
```

Note: GT criteria for this pack use `decision_stress` + relaxed text similarity (min 0.50). Text anchor similarity was ~0.55 with marker present; PNG header-wipe recovered with high zip-score and allowed non-healthy triage.

## Bottleneck analysis

| Candidate bottleneck | Measured | Severity |
| --- | --- | --- |
| Checkpoint JSON | ~0.025 MB | **Not a problem** at this size |
| Scan IPC | scan ~5 s of ~50–100 s wall | Latent only |
| `.fragments` count | 1448 files / ~0.7 MB | Soft pressure (FS metadata) |
| Reassembly / clusters | dominates wall; MAX_FRAGMENTS truncation | **First soft pressure** |
| Worker deaths / ScanIncomplete | 0 errors in N=3 | Not observed |
| Peak RSS | ~2.2–2.3 GB total (main+workers) | Elevated, not OOM-class for lab hosts |

**First component to degrade:** reassembly over dense decoy clusters (CPU time + cluster truncation), not checkpoint serialization or IPC base64 alone.

## Decision (formal closure)

**Status: scale spike CLOSED with evidence. No emergency refactor.**

```text
checkpoint: no rompe (~25 KB)
IPC: latente, no killer
worker deaths: no
ScanIncompleteError: no
reassembly/cluster: presión suave (MAX_FRAGMENTS truncation)
quality gates: intactos
```

Catastrophic red flags (OOM-class RSS, multi-GB checkpoints, ScanIncomplete storms) were **not** observed. Decoy-dense images make reassembly the cost center; `candidate_evidence` rejections help but cluster sizing still burns CPU.

### Explicit product ranking after this spike

| Priority | Work | Status |
| --- | --- | --- |
| 1 | Leave scale documented as formal closure | **Done (this report + TECHNICAL_AUDIT)** |
| 2 | Optional peer-handoff under `BENCHMARK_PROTOCOL` | Optional product narrative — not opened here |
| 3 | Optional cluster policy spike (governed caps + audit + recall tests) | Optional internal/perf PR — not emergency |
| 4 | `large-checkpoint-v1` | **Discarded for now** — no measured pressure |
| — | IPC shared-memory / binary checkpoint | **Deferred** — no measured killer |

### If cluster policy is opened later (acceptance sketch)

Must **not** be “just lower/raise caps.” Required:

- Auditable `cluster_truncations` (original/kept/dropped counts, policy, selection)
- No silent discard of legitimate multi-fragment GT without stop reason
- No-regression on `mixed-noise-v1` and `long-scan-fragments-v1` quality gates
- `false_file_rate` not worse; `phase_violation_count = 0`
- Prefer explainable selection (score/diversity/anchors) over silent `first_n` if truncating

### Explicitly deferred (with triggers)

| Item | Trigger to reopen |
| --- | --- |
| `large-checkpoint-v1` / binary checkpoint | Checkpoint size or save/load time becomes material (multi-GB maps) |
| IPC shared-memory / raw payload | Multi-GB spike shows IPC bytes or main RSS dominated by payloads |
| Fragment index + retention | `.fragments` count/FS metadata dominates wall time on larger cases |

### What is NOT recommended

- Emergency IPC rewrite
- Emergency binary checkpoint / RLE bitmap “just in case”
- Opening `large-checkpoint-v1` on current evidence
- Collapsing phases or lowering quality gates to “pass” scale
- General PhotoRec-superiority claims without protocol peers

## Artifacts

| Path | Role |
| --- | --- |
| `data/case_packs/long-scan-fragments-v1/` | Sealed case pack |
| `data/case_packs/long-scan-fragments-v1/results/scale/latest.json` | Machine-readable N=3 + decision |
| `scripts/run_scale_spike.py` | Instrumented runner |
| `reports/scale_spike_report.md` | This report |

## Acceptance of this spike

| Criterion | Met |
| --- | --- |
| N=3 instrumented runs | Yes |
| Environment snapshot | Yes |
| Quality no-regression gates | Yes |
| Explicit bottleneck + decision | Yes |
| No IPC/checkpoint code change in this PR scope | Yes (measure-only) |

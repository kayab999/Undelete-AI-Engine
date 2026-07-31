# Peer Handoff Report — carving → reconstruction

**Status:** Protocol evidence (not a product marketing claim)

## Metadata

| Field | Value |
| --- | --- |
| handoff_id | `peer-handoff-v1` |
| protocol_version | `0.1.0` |
| date_utc | 2026-07-30T23:13:26.095253+00:00 |
| git | `997267b-dirty` |
| lock SHA256 | `2390b7f5291869bf8962b5684451067f3b1d594955be28356f8573d2d435f071` |
| host | Linux-6.14.0-37-generic-x86_64-with-glibc2.41 · CPU 4 |
| Undeletion mode | rules-only |
| PhotoRec | `PhotoRec 7.2, Data Recovery Utility, February 2024` · present=True |
| PhotoRec binary | `/home/carlos/undeletion/.tools/testdisk-7.2/photorec_static` |
| PhotoRec command template | `photorec /log /d <out>/recup /cmd <image> partition_none,options,mode_ext2,fileopt,everything,enable,search` |

## Purpose

Demonstrate **handoff**, not rivalry:

```text
carving baseline (locate/extract) → reconstruction decisions (classify/cluster/reassemble/triage)
```

Aligned with `docs/philosophy/WHEN_CARVING_ENDS.md` and `docs/validation/BENCHMARK_PROTOCOL.md`.

**Forbidden:** general superiority claims, file-count headline metrics, “use Undeletion instead of PhotoRec.”

## Case: `txt-header-wipe-contig-v1` (contiguous_baseline)

**Purpose:** Show classical carving as appropriate first line when enough structure remains; Undeletion still produces a decision trail.

**Image SHA-256:** `0fe4f494a31d94dc3a0d9d0ee7c61f5b915d9e4813efcc6c4f3350e4212b7483`

### PhotoRec (peer candidates)

| Metric | Value |
| --- | ---: |
| candidates_written | 5 |
| candidates_mapped_to_gt | 1 |
| exact_match_rate | 0.0 |
| similarity_pass_rate | 0.0 |
| marker_hit_rate | 1.0 |
| false_file_rate | 0.8 |
| unmapped_output_count | 4 |

Decision metrics: **N/A** (carver produces candidates, not a phase-separated trail).

Per GT file (peer):

| file_id | format | sim | marker | meets_artifact | best |
| --- | --- | ---: | --- | --- | --- |
| audit_text_01 | text | 0.3976 | True | False | f0000021.txt |

### Undeletion (reconstruction + decision trail)

| Metric | Value |
| --- | ---: |
| exact_match_rate | 0.0 |
| similarity_pass_rate | 1.0 |
| marker_hit_rate | 1.0 |
| false_file_rate | 0.3333 |
| output_file_count | 3 |
| phase_violation_count | **0** |
| triage_consistency_rate | **N/A** (no expected_triage in case GT) |
| explainability.manifest | True |
| candidate_rejections | 0 |
| all_success_criteria_met | True |
| recover_ok | True |

Per GT file (Undeletion):

| file_id | format | sim | bucket | criteria | triage_ok |
| --- | --- | ---: | --- | --- | --- |
| audit_text_01 | text | 0.9906 | corrupted | True | None |

### Reading (contiguous baseline)

Classical carving remains an appropriate **first line** when enough structure exists for locate/extract. Undeletion is not required to “beat” the carver here; it still produces a **decision trail** (triage, manifests, phase separation).

## Case: `mixed-noise-v1` (handoff_stress)

**Purpose:** Show intermediate space: fragmentation, header wipe, junk baits — where carving candidates alone are incomplete and reconstruction decisions matter.

**Image SHA-256:** `6dea6f09697667dec1cf9a0c42a59137f9db9127659a148c0d464dcffa6c367e`

### PhotoRec (peer candidates)

| Metric | Value |
| --- | ---: |
| candidates_written | 5 |
| candidates_mapped_to_gt | 1 |
| exact_match_rate | 0.0 |
| similarity_pass_rate | 0.0 |
| marker_hit_rate | 0.25 |
| false_file_rate | 0.8 |
| unmapped_output_count | 4 |

Decision metrics: **N/A** (carver produces candidates, not a phase-separated trail).

Per GT file (peer):

| file_id | format | sim | marker | meets_artifact | best |
| --- | --- | ---: | --- | --- | --- |
| txt_clean_01 | text | 0.1899 | True | False | f0000011.txt |
| jpeg_noncontig_01 | jpeg | 0.0688 | False | False | f0000214.dovecot |
| png_header_01 | png | 0.0645 | False | False | f0000214.dovecot |
| zip_trunc_01 | zip | 0.3132 | False | False | f0000214.dovecot |

### Undeletion (reconstruction + decision trail)

| Metric | Value |
| --- | ---: |
| exact_match_rate | 0.0 |
| similarity_pass_rate | 1.0 |
| marker_hit_rate | 0.25 |
| false_file_rate | 0.4 |
| output_file_count | 5 |
| phase_violation_count | **0** |
| triage_consistency_rate | **1.0** |
| explainability.manifest | True |
| candidate_rejections | 0 |
| all_success_criteria_met | True |
| recover_ok | True |

Per GT file (Undeletion):

| file_id | format | sim | bucket | criteria | triage_ok |
| --- | --- | ---: | --- | --- | --- |
| txt_clean_01 | text | 0.8117 | healthy | True | True |
| jpeg_noncontig_01 | jpeg | 0.435 | corrupted | True | True |
| png_header_01 | png | 0.0226 | unrecoverable | True | True |
| zip_trunc_01 | zip | 0.8901 | corrupted | True | True |

### Reading (handoff stress)

This case stresses fragmentation, header corruption, and junk baits. Carving may still locate some clean signatures; reconstruction decisions (triage consistency, rejections, phase_violation_count=0) are the product-critical evidence for the **handoff stage**.

## Allowed narrative (only)

- On named sealed cases, record carving candidate set vs Undeletion decision trail.
- phase_violation_count = 0 on Undeletion path.
- Classical carving remains appropriate first line on simple contiguous layouts.
- When carving reaches limits, reconstruction continues with auditable triage/manifests.

## Forbidden claims

- ❌ Undeletion is better than PhotoRec in general.
- ❌ Undeletion recovers more files in general.
- ❌ Use Undeletion instead of PhotoRec.
- ❌ File count as sole headline metric.

## Known limitations

- Synthetic sealed images only — not a real multi-GB drive corpus.
- Two named cases only — not format-family coverage.
- PhotoRec has no Undeletion-equivalent decision trail; peer decision metrics are N/A.
- Validator-pass ≠ forensic authenticity of content.
- Peer may win or match on simple contiguous cases; expected, not a product failure.
- PhotoRec file-type heuristics may emit false candidates (e.g. .dovecot) on raw images.
- No CI dependency on PhotoRec; peer_run_manual may be true if run interactively elsewhere.

## Handoff sentence (protocol-safe)

> When file carving reaches its limits, Undeletion continues with an auditable reconstruction phase (`phase_violation_count = 0`, triage/manifests present).

Not: “Undeletion is better than PhotoRec.”

## Artifacts

| Path | Role |
| --- | --- |
| `data/peer_handoff/peer-handoff-v1/definition.json` | Handoff definition |
| `data/peer_handoff/peer-handoff-v1/peer_manifest.json` | Peer tool identity |
| `data/peer_handoff/peer-handoff-v1/results/handoff_latest.json` | Machine-readable |
| `reports/peer_handoff_report.md` | This report |

## Reproduction

```bash
export PYTHONPATH=$(pwd)
# optional: export UNDELETE_PHOTOREC_BIN=/path/to/photorec_static
python3 scripts/run_peer_handoff.py --handoff peer-handoff-v1
```

PhotoRec is **not** a CI dependency. Without a binary, peer metrics are skipped; Undeletion path still produces decision evidence.

# Benchmark Protocol — Reconstruction Evidence

**Status:** Protocol defined; results not yet published as product claims  
**Purpose:** Define **how we measure** before we claim **what we achieved**  
**Governs claims under:** [ADR-006](../ADR-006-product-positioning.md)

This is not a demo script. It is an engineering and scientific protocol.

**Order of work:** methodology first → results later.  
Winning tables without a protocol are marketing. A protocol without inflated claims is trust.

---

## 0. What we are measuring

Undeletion is a **decision pipeline over fragmented evidence** (ADR-006). Benchmarks must therefore capture two families of outcomes:

| Family | Question | Why it matters |
|--------|----------|----------------|
| **Artifact quality** | Did we produce a usable / ground-truth-faithful file? | Operator value |
| **Decision quality** | Did we classify, triage, repair, or stop for reasons that match the evidence? | Forensic / product value |

A run that writes many files but cannot explain stages is a **protocol failure**, even if a naive “file count” looks good.

We do **not** start from “Undeletion beats tool X.” We start from: **same inputs, same rules, comparable metrics, known limits.**

---

## 1. Input image

Each case ships as a **named, versioned** disk image (or image generator seed).

| Field | Requirement |
|-------|-------------|
| `case_id` | Stable ID, e.g. `frag-jpeg-noncontig-v1` |
| `image_path` / generator | Path or script that rebuilds the image bit-for-bit |
| `image_sha256` | Hash of the image bytes after generation |
| `layout description` | Block size, injected files, fragmentation pattern, corruption type |
| `carver_expectation` | Qualitative: “signature carve likely succeeds / partial / fails” — **hypothesis**, not a measured claim until run |

**Corruption / layout classes (expand over time):**

- Contiguous deleted file (carver baseline)
- Non-contiguous fragments (reconstruction stress)
- Header damaged / truncated
- Partial overwrite of body
- Mixed types in one image (label noise)

Images and generators should live under version control or a release artifact store with the hash recorded in the case manifest.

---

## 2. Ground truth

For every injected logical file:

| Field | Requirement |
|-------|-------------|
| `file_id` | Stable ID |
| `original_sha256` | Hash of pristine bytes |
| `format` | e.g. `jpeg`, `png`, `txt`, `zip`, `docx` |
| `block_map` | Ordered list of block indices (and gaps) used to build the file on disk |
| `corruption_applied` | None / header / body / both |
| `success_criteria` | What counts as success (see §4) |

Ground truth is **mandatory**. Runs without it may be exploratory; they must not enter published comparison tables.

---

## 3. Recovery tools (and configurations)

Record **exact** tool identity so runs are reproducible:

| Tool | Record |
|------|--------|
| Undeletion | git commit / version, CLI flags, env (`UNDELETE_*`), rules-only vs GGUF path+hash if used |
| PhotoRec (or peer) | version, filesystem options, file-type enablement, output dir policy |
| Others (optional) | same rigor |

**Rules:**

- Same host class of machine where possible (CPU count, RAM, OS noted).
- No silent post-processing outside the tool’s normal pipeline unless declared as a separate stage.
- Undeletion Phase 1 and Phase 2 reported **separately** (reconstruct vs resurrect decisions).

---

## 4. Integrity metrics

### 4.1 Artifact metrics (primary)

| Metric | Definition |
|--------|------------|
| **Exact match rate** | Share of ground-truth files with `sha256` equal to original |
| **Validator-pass rate** | Share passing format validators above a declared threshold (state the threshold) |
| **Byte-recovery ratio** | For partial success: longest correct prefix / coverage vs original (define per format family) |
| **False file rate** | Outputs not corresponding to any ground-truth object (junk proliferation) |
| **Usable-but-imperfect** | Validator-pass but not exact match (document; do not count as exact) |

**Forbidden as sole headline metric:** “number of files written.”

### 4.2 Decision metrics (product-critical)

| Metric | Definition |
|--------|------------|
| **Triage consistency** | Healthy / corrupted / unrecoverable vs ground-truth recoverability |
| **Stop correctness** | Cases where stopping (`unrecoverable` / `still_broken`) was justified by insufficient evidence |
| **Phase violation count** | Any auto-repair or generative write during Phase 1 (target: **0**) |
| **Manifest completeness** | Corrupted candidates appear in `corruption_manifest` with required fields |
| **Explainability artifact present** | Report / JSON / scores emitted for the run (pass/fail) |

### 4.3 Operational metrics (secondary)

Wall time, peak RSS, worker deaths, `ScanIncompleteError` rate — reported but not used to claim reconstruction superiority alone.

---

## 5. Reproducibility

A published result must include enough to re-run:

1. Case manifest (`case_id`, image hash, ground truth hashes)  
2. Tool versions and full command lines  
3. Random seeds if any stage is stochastic (genetic reassembly, etc.)  
4. Environment note (OS, CPU, relevant env vars)  
5. Raw outputs or a script that regenerates the metrics table  

**Reproducibility bar:** a third party with the case pack and this protocol can regenerate metrics within declared tolerance (exact hashes for deterministic paths; documented variance for stochastic stages).

Prefer deterministic flags for comparison tables; if genetic/beam exploration is enabled, report seed and variance across N runs.

---

## 6. Known limitations

Every results section (when published) **must** restate limits; the protocol itself assumes:

- Protocol coverage ≠ real-world drive diversity  
- Ground-truth injections are cleaner than hostile adversaries or unknown FS layouts  
- Validator-pass ≠ legal/forensic authenticity of content  
- Model-assisted Phase 2 is **inference under gates**, not bit-exact recovery  
- Peer carvers may win on simple contiguous cases; that is **expected** and not a product failure  
- Absence of a format family from the case pack is not evidence of capability  

See also [WHAT_UNDELETION_IS_NOT](../philosophy/WHAT_UNDELETION_IS_NOT.md).

---

## 7. Tooling (this repository)

| Script | Role |
|--------|------|
| [`scripts/seal_case_pack.py`](../../scripts/seal_case_pack.py) | Build `disk.img` bit-for-bit from `definition.json`; write `ground_truth.json` + `case_manifest.json` (image SHA-256) |
| [`scripts/run_benchmark_protocol.py`](../../scripts/run_benchmark_protocol.py) | Run Undeletion Phase 1+2; emit artifact + decision metrics under `results/` |
| [`scripts/run_peer_handoff.py`](../../scripts/run_peer_handoff.py) | Optional PhotoRec peer + Undeletion on named cases; handoff report (**no superiority claims**; PhotoRec **not** a CI dep) |
| [`scripts/run_scale_spike.py`](../../scripts/run_scale_spike.py) | Resource-governance spike (wall/RSS/fragments/checkpoint) — not recovery superiority |
| [`tests/test_benchmark_protocol.py`](../../tests/test_benchmark_protocol.py) | Deterministic seal + pipeline health gate |
| [`tests/test_peer_handoff.py`](../../tests/test_peer_handoff.py) | Handoff definition + peer scoring without requiring PhotoRec in CI |

```bash
export PYTHONPATH=$(pwd)
python3 scripts/seal_case_pack.py --case txt-header-wipe-contig-v1
python3 scripts/run_benchmark_protocol.py --case txt-header-wipe-contig-v1 --rules-only
pytest tests/test_benchmark_protocol.py -q
```

Case layout:

```
data/case_packs/<case_id>/
  definition.json      # source of truth (tracked)
  case_manifest.json   # sealed hash + metadata (tracked)
  ground_truth.json    # hashes + block_map (tracked)
  disk.img             # regenerable (optional to commit)
  results/latest.json  # last protocol run (tracked snapshot OK)
```

### Primary success metric (artifact)

`byte_similarity` / `score` = best **zip-aligned matches / len(original)** over light null-strip variants (same family as the text E2E test).  
Also recorded: `max_len` (stricter padding penalty) and `body_after_wipe_best` (content after irreversible header loss).

**Exact match** remains separate: header-wipe cases are expected to fail exact SHA-256 while still meeting similarity criteria.

---

## 8. Results

**No peer superiority claims.** File count is never a headline metric.

### 8.0 Peer handoff (`peer-handoff-v1`)

Handoff pack (not a carver replacement war):

| Item | Location |
|------|----------|
| Definition | [`data/peer_handoff/peer-handoff-v1/definition.json`](../../data/peer_handoff/peer-handoff-v1/definition.json) |
| Peer manifest | `data/peer_handoff/peer-handoff-v1/peer_manifest.json` |
| Machine results | `data/peer_handoff/peer-handoff-v1/results/handoff_latest.json` |
| Human report | [`reports/peer_handoff_report.md`](../../reports/peer_handoff_report.md) |

| case_id | Role | Peer | Undeletion decision gates (typical) |
|---------|------|------|--------------------------------------|
| `txt-header-wipe-contig-v1` | contiguous baseline | PhotoRec optional | `phase_violation_count=0`, criteria met |
| `mixed-noise-v1` | handoff stress | PhotoRec optional | `phase_violation_count=0`, `triage_consistency_rate=1.0` |

```bash
export PYTHONPATH=$(pwd)
# optional local peer (never a CI dependency):
# export UNDELETE_PHOTOREC_BIN=/path/to/photorec_static
python3 scripts/run_peer_handoff.py --handoff peer-handoff-v1
```

**Allowed narrative only:** on named sealed cases, carving produces a candidate set; Undeletion produces a phase-separated decision trail.  
**Forbidden:** “Undeletion is better than PhotoRec,” “recovers more files in general,” “use instead of PhotoRec.”

**Governance note (RC2):** Peer-handoff runs are **optional evidence artifacts**. They do not convert into general comparative claims. PhotoRec is **not** a CI dependency and is **not** bundled in the product.

See also [WHEN_CARVING_ENDS](../philosophy/WHEN_CARVING_ENDS.md) measured scenarios · [RELEASE_NOTES_v0.1.0-rc2](../release/RELEASE_NOTES_v0.1.0-rc2.md).

### 8.1 Case pack status

| case_id | Image SHA-256 (prefix) | Ground truth | Peer tools | Status |
|---------|------------------------|--------------|------------|--------|
| `txt-header-wipe-contig-v1` | `0fe4f494a31d94dc…` | 1× text, header wipe 8 B, contiguous | PhotoRec (optional, handoff) | Sealed + run |
| `mixed-noise-v1` | `6dea6f09697667de…` | mixed + junk baits | PhotoRec (optional, handoff) | Sealed + run |
| `peer-handoff-v1` | (references above) | multi-case | PhotoRec 7.2 when present | Handoff report |

Full hash (`txt-…`): `0fe4f494a31d94dc3a0d9d0ee7c61f5b915d9e4813efcc6c4f3350e4212b7483`  
Regenerate: `python3 scripts/seal_case_pack.py --case txt-header-wipe-contig-v1`

### 8.2 Run snapshot (`txt-header-wipe-contig-v1`, rules-only)

Representative metrics from `data/case_packs/txt-header-wipe-contig-v1/results/latest.json` (re-run to refresh; values may vary slightly with model/worker nondeterminism on secondary outputs):

| Family | Metric | Value | Notes |
|--------|--------|-------|-------|
| Artifact | exact_match_rate | **0.0** | Expected: 8-byte header wipe is irreversible |
| Artifact | similarity_pass_rate | **1.0** | Primary score ≥ 0.90 |
| Artifact | marker_hit_rate | **1.0** | Audit marker present |
| Artifact | per-file byte_similarity | **~0.99** | zip/original style |
| Artifact | body_after_wipe_best | **1.0** | Body after wipe fully recovered |
| Decision | phase_violation_count | **0** | No silent Phase-1 repair |
| Decision | triage | corrupted=1, unrecoverable≥0 | Text → corrupted; noise may yield junk bucket |
| Decision | resurrect (rules) | attempted≥1, resurrected≥1 | Layer-0 text strip |
| Decision | explainability | recover_response + corruption_manifest | Present |
| Health | recover_ok / criteria met | **true** | Pipeline gate |

### 8.3 Interpretation (honest, non-comparative)

- The pipeline **continued** past identification: classified/reassembled text, triaged to `corrupted/`, left a manifest, and applied explicit Phase-2 rules without merging phases.
- **Exact original bytes are not restored** when the header was wiped—failure of exact match is correct forensic behavior, not a hidden success.
- An extra `unrecoverable` noise artifact may appear; false-file rate vs carvers is **not** claimed here.
- This does **not** prove superiority over PhotoRec. It proves the **measurement path** and a first reconstruction decision trail on a sealed image.

### 8.4 Allowed narrative from this pack only

- Describe decision stages and scores on `txt-header-wipe-contig-v1`.  
- Do **not** generalize to “production recovery rates.”  
- Do **not** claim carver win/loss until peer tools are added under §3.

---

## 9. Governance

| Change | Requires |
|--------|----------|
| New metric in published claims | Update this protocol; keep definitions stable or version them (`protocol_version`) |
| Claim “better than PhotoRec” (any scope) | Sealed cases + peer runs under §3–§5 + explicit case-mix limits |
| Silent change to success criteria | Forbidden; bump protocol version |
| Demo video without case_id / hash | Marketing only; not “evidence” under this document |

**Protocol version:** `0.1.0` (method + first sealed Undeletion-only case).

---

## Related

- [ADR-006 Product Positioning](../ADR-006-product-positioning.md)  
- [VALUE_PROPOSITION.md](../VALUE_PROPOSITION.md)  
- [WHEN_CARVING_ENDS.md](../philosophy/WHEN_CARVING_ENDS.md)  
- [data/case_packs/](../../data/case_packs/) — sealed definitions  

# When Carving Ends — Undeletion and PhotoRec-Class Tools

This document defines the **handoff**, not a rivalry.

## The right question

Wrong frame:

> How do we prove we are better than PhotoRec?

Right frame:

> **Where does PhotoRec’s work end, and Undeletion’s work begin?**

PhotoRec (and similar carvers) have twenty-plus years of maturity, enormous install bases, and broad practical coverage. Competing as “a better PhotoRec” is a weak, hard-to-sustain position.

Competing as **the next stage when carving can no longer advance** is defensible.

## Two jobs

| Job | Goal | Typical tools |
|-----|------|----------------|
| **Locate & extract** | Find signatures / structures and write out candidates | PhotoRec, TestDisk, classic carvers |
| **Reconstruct & repair** | Reorder fragments, score integrity, repair under evidence | **Undeletion** |

Undeletion may also scan and assemble; that does not make it a carver replacement. Its **product center of gravity** is reconstruction after identification alone is not enough.

## Handoff narrative

```
Disk image
    │
    ▼
Classical carving / undelete
    │  still enough structure?
    │
    ├─ yes → usable files (carving job done)
    │
    └─ no / partial / corrupt candidates
           │
           ▼
       Undeletion pipeline
           classify → cluster → reassemble → triage → [resurrect]
```

Operators may run only Undeletion end-to-end. The **positioning** still treats classical carving as the default first line for simple cases, and Undeletion as the engine for the intermediate space: fragmented, damaged, or triage-worthy material.

## Verb distinction

| Tool class | Dominant verb | Meaning |
|------------|---------------|---------|
| PhotoRec-class | **recover** | Locate something that still exists as identifiable structure |
| Undeletion | **reconstruct** | Infer missing structure to restore coherence from remaining evidence |
| Undeletion Phase 2 | **resurrect** | Explicit repair under validation gates |

Same disk image; different work.

## What not to claim (yet)

Without published, reproducible comparisons:

- Do not claim general win rates against PhotoRec  
- Do not use “when PhotoRec returns garbage, use us” as a factual claim  
- Do use: **when file carving reaches its limits, reconstruction continues here**

### Measured scenarios (protocol, not marketing)

Under [`BENCHMARK_PROTOCOL.md`](../validation/BENCHMARK_PROTOCOL.md) and pack `peer-handoff-v1`:

| Case | Role | What we measured |
|------|------|------------------|
| `txt-header-wipe-contig-v1` | Contiguous baseline | PhotoRec may emit a text candidate (marker present); Undeletion continues with triage/manifests and `phase_violation_count = 0` |
| `mixed-noise-v1` | Handoff stress | Fragmentation + header wipe + junk baits; Undeletion reports decision metrics (`triage_consistency_rate`, rejections, phase separation) beyond candidate dumps |

**Report:** [`reports/peer_handoff_report.md`](../../reports/peer_handoff_report.md)

**Claims still forbidden without broader protocol coverage:** general win rates vs PhotoRec; “when PhotoRec returns garbage, use us” as a universal fact.

## Practical complementarity

| Situation | Prefer |
|-----------|--------|
| Intact-enough headers, simple deleted files, max format breadth, free ubiquitous tool | PhotoRec-class first |
| Heavy fragmentation, partial overwrite, corrupt headers, need integrity scores and repair options | Undeletion |
| Air-gapped reconstruction with explicit repair phase and agent/JSON workflow | Undeletion |
| Need “one button, every filesystem signature ever” | Do not promise Undeletion as sole answer |

## Engineering implication

Roadmap items that only expand carver-like signature tables **without** improving reconstruction evidence or audit are lower priority under [ADR-006](../ADR-006-product-positioning.md).

Filesystem metadata parsers (NTFS/APFS/ext4) are welcome when they **feed** reconstruction evidence—not as a stealth rebrand into “yet another carver.”

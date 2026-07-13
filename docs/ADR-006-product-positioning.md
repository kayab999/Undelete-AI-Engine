# ADR-006: Product Positioning — Decision Pipeline over Fragmented Evidence

**Status:** Accepted  
**Date:** 2026-07-08  
**Deciders:** Product + Systems Engineering  
**Technical Story:** Delimit the problem Undeletion solves so future engineering choices reinforce a coherent product category—and so the project does not drift for years under feature pressure.

## Context

The engine is technically mature at RC1 (two-phase pipeline, sandboxes, CLI/MCP contracts). Positioning lagged architecture:

1. Comparisons defaulted to “are we better than PhotoRec?”
2. Marketing language over-weighted “AI” rather than the reconstruction pipeline.
3. Feature proposals risked expanding into file systems, formats, and guarantees that classical carvers already own—or that no honest tool can promise.

Without an explicit problem boundary, every new capability can dilute the product. This ADR exists primarily to **prevent drift**.

## Decision

### 1. What the product *is* (essence)

Undeletion is **not** primarily a recovery tool.  
Undeletion is **not** primarily a repair tool.

Undeletion is a **decision pipeline over fragmented evidence**.

It does not promise:

> “I will always reconstruct this.”

It promises something more defensible—especially in forensic contexts:

> “I will make **explicit, auditable, and reproducible decisions** about how to attempt reconstruction of this evidence—and I will leave a trail of why I reconstructed, why I failed, or why I stopped.”

**Outcome promises** (“always works”) are fragile.  
**Process promises** (“always explainable”) are robust. Traceability and justification of process can matter as much as the recovered file.

### 2. Category labels

Preferred labels (in order of preference):

1. **Decision pipeline over fragmented evidence** (essence — use in design reviews)
2. **Evidence-Guided Reconstruction Engine** (public category)
3. **Forensic Reconstruction Engine** (short form)
4. Avoid leading with **AI Engine** (commodity claim in 2026; models are replaceable stages)

“AI” may appear as an implementation detail of specific stages (classification, optional repair), never as the product identity.

### 3. Strategic invariant: Pipeline > Model

| Horizon | What changes | What must not depend on fashion |
|---------|----------------|----------------------------------|
| 2 years | Better models appear | Product identity |
| 5 years | Nobody remembers which GGUF we used | Competitive advantage |

```
classify → cluster → reassemble → triage → repair
```

- Replace the CNN with a transformer → still Undeletion.
- Replace GGUF with a better local model → still Undeletion.
- Remove the pipeline stages and audit trail → **no product**.

**Engineering priority:** strengthen stages, contracts, validators, decision records, and evidence artifacts. Models are pluggable stages inside the pipeline.

This advantage is hard to copy: competitors can swap models; recreating a governed, auditable decision system is the real work.

### 4. Language: capabilities, not “features”

Prefer language that reinforces the category:

| Avoid | Prefer |
|-------|--------|
| “Added PNG support” | “Expanded reconstruction capability for PNG corruption patterns” |
| “New AI repair feature” | “New Phase-2 decision path for header repair under validator gates” |
| “Supports more formats” | “Improves evidence handling for format family X at stage Y” |

Changelog and roadmap items should name **which pipeline stage** gained capability and **what decisions** become possible or more honest.

### 5. Problem boundary

Classical file carving recovers what still has enough structure to be **identified**. When a file is heavily fragmented, partially overwritten, or metadata-damaged, carving often yields a corrupt file—or nothing.

Undeletion addresses that **intermediate space**: not only extraction, but a continued **decision process**—classify fragments, reassemble clusters, score integrity, apply repair strategies when evidence allows, and **stop with an explicit reason** when it does not.

### 6. Complementary, not competitive (vs PhotoRec-class tools)

The governing question is **not**:

> How do we prove we are better than PhotoRec?

It is:

> **Where does PhotoRec’s work end, and Undeletion’s work begin?**

- PhotoRec / TestDisk-class tools: decades of maturity, broad coverage. They own **locate and extract**.
- Undeletion: owns **decisions to reconstruct and (optionally) repair** after extraction-quality recovery is insufficient.

We do **not** position as “PhotoRec, but better.” We position as **the next stage when carving has reached its limits**.

### 7. Verbs that define the product

| Verb | Meaning | Owner |
|------|---------|--------|
| **Recover / carve** | Locate something that still exists as identifiable structure | Classical tools (and our Phase 1 scan/extract surface) |
| **Reconstruct** | Decide how to restore coherence from remaining evidence | **Undeletion core** |
| **Resurrect / repair** | Decide whether and how to patch under validation gates | Undeletion Phase 2 (explicit, optional) |
| **Stop / triage out** | Decide that evidence is insufficient—and record that | **First-class product behavior** |

CLI names may still say `recover` for operator familiarity; product language must not collapse reconstruction into mere recovery, or success into the only acceptable outcome.

### 8. Two-phase separation as product law

Per ADR-005:

1. **Phase 1 — Recover/reconstruct:** scan → classify → cluster → reassemble → triage (`healthy` / `corrupted` / `unrecoverable`). No inline GGUF.
2. **Phase 2 — Resurrect:** explicit rules → optional local GGUF → validator gate.

Mixing silent auto-repair into Phase 1 violates auditability and this ADR.

#### Drift-prevention example

Proposal: *“Have the LLM rewrite every corrupted file end-to-end.”*

**Response under this ADR:** That collapses Reconstruct and Resurrect, hides decisions inside a generative black box, and replaces a decision pipeline with an outcome lottery. **Rejected** unless redesigned as an explicit Phase-2 path with gates, logs, and fail-stop semantics.

The boundary **Recover → Reconstruct → Resurrect** ends the discussion.

### 9. Claim discipline

Until results are published under [validation/BENCHMARK_PROTOCOL.md](validation/BENCHMARK_PROTOCOL.md):

- Prefer: *“When file carving reaches its limits, Undeletion continues with an auditable reconstruction phase.”*
- Prefer process claims: *“Decisions are explicit, scored, and phase-separated.”*
- Avoid: general superiority over named carvers; “always reconstructs.”

Stronger comparative language requires the protocol’s metrics (valid outputs and decision fidelity—not only files written).

## Consequences

### Positive

- Feature (capability) requests can be filtered: *Does this improve a pipeline decision, its evidence, or its audit trail?*
- Inconsistent “just let the model fix it” proposals die early.
- Competitive advantage is structural (pipeline governance), not model fashion.
- Forensic buyers can evaluate process honesty, not only hit rates.

### Negative / constraints

- Will not market as universal first-line recovery for every trivial undelete.
- Will not promise reconstruction under insufficient evidence.
- Broad filesystem metadata support is **supplementary** unless it feeds reconstruction decisions.
- Cloud escalation remains optional and de-emphasized (local-first).

### Engineering filter (use in design reviews)

Accept a change only if it improves at least one of:

1. Evidence quality at a pipeline stage  
2. Explicitness of a decision (including the decision to stop)  
3. Audit trail / operator or agent visibility  
4. Integrity of triage or repair gates  
5. Local-first operability  

Reject or defer if it mainly:

- Mimics carver breadth without reconstruction value  
- Hides inference as “exact recovery”  
- Couples Phase 1 silently to generative repair  
- Optimizes for model demos over decision records  
- Requires cloud for the default path  

## Related documents

- [VALUE_PROPOSITION.md](VALUE_PROPOSITION.md)
- [philosophy/WHEN_CARVING_ENDS.md](philosophy/WHEN_CARVING_ENDS.md)
- [philosophy/WHAT_UNDELETION_IS_NOT.md](philosophy/WHAT_UNDELETION_IS_NOT.md)
- [validation/BENCHMARK_PROTOCOL.md](validation/BENCHMARK_PROTOCOL.md)
- [ADR-005](ADR-005-resurrection-architecture.md) — Recover → Resurrect
- [MANIFESTO.md](../MANIFESTO.md)

## Alternatives considered

- **“AI undelete that beats PhotoRec”:** Rejected — unwinnable general war; confuses category.
- **Carver replacement:** Rejected — discards complementary workflow and decades of carver value.
- **Model-first product:** Rejected — models are replaceable; **Pipeline > Model**.
- **Outcome-first marketing (“we always recover”):** Rejected — indefensible under insufficient evidence; weak forensically.
- **Silent auto-repair everywhere:** Rejected — destroys the decision boundary and audit promise.

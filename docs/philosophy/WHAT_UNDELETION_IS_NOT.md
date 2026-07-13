# What Undeletion Is Not

A credibility document. These constraints guide product language **and** engineering. Violating them requires an explicit ADR update—not a README slogan.

## We are not…

### 1. A PhotoRec replacement for simple recoveries

Undeletion does **not** aim to displace PhotoRec (or similar carvers) for straightforward signature-based recovery. Those tools own locate-and-extract at massive scale and maturity.

We address the stage **after** carving reaches its limits. See [WHEN_CARVING_ENDS.md](WHEN_CARVING_ENDS.md).

### 2. A guarantor of correct reconstruction

When evidence is insufficient, Undeletion must **not** pretend certainty. Outputs may land in `corrupted/`, `unrecoverable/`, or `still_broken/`. Failure modes are part of the product, not a shame to hide.

We do **not** sell the promise “we always reconstruct.” We sell **explicit decisions** about whether and how to attempt reconstruction—including the decision to stop.

### 3. A black box that hides inference

We do **not** present heuristic or model-assisted repairs as bit-exact original recovery. Phase separation, scores, manifests, and validator gates exist so operators can see **what was reconstructed vs what was repaired**.

### 4. A cloud-dependent service

The default path does **not** require network connectivity. Cloud escalation is opt-in and de-emphasized. Local-first is non-negotiable product law.

### 5. A blender of recovery and repair

We do **not** silently auto-repair during Phase 1. Recover/reconstruct and Resurrect remain **separate and auditable** (ADR-005, ADR-006). Convenience shortcuts that collapse phases are design defects.

### 6. An “AI product” whose identity is the model

We are **not** primarily an AI engine. **Pipeline > Model.** Models may assist classification or optional repair; the product is the **decision pipeline and evidence trail**. Replacing CNNs or GGUF does not redefine Undeletion; removing stages does.

### 6b. An outcome lottery dressed as forensics

We are **not** “let the LLM rewrite everything corrupt.” That collapses phase boundaries and replaces governed decisions with an unaccountable outcome. See ADR-006 drift-prevention example.

### 7. Magic undelete for every format and filesystem

We do **not** claim universal format or filesystem coverage. Expanding support must serve reconstruction quality and honesty of triage—not checkbox wars with carvers.

### 8. A license to invent missing content without gates

Generative or model-based patches that bypass integrity thresholds, or that invent large content without validation, are **out of philosophy**. Repair without a gate is not resurrection; it is fabrication.

## Positive restatement (what we are)

- A **decision pipeline over fragmented evidence**  
- An **evidence-guided forensic reconstruction engine** (public category)  
- Local-first, phase-separated, audit-oriented  
- Complementary to classical carving  
- Explicit about limits, scores, stop reasons, and failure buckets  

## Use this file when…

- Writing README, landing pages, or commercial copy  
- Reviewing proposals that “just auto-fix everything” or collapse phases  
- Naming changelog items (**pipeline capabilities**, not feature bingo)  
- Deciding whether to chase carver feature parity  
- Answering “why not only PhotoRec?” without overclaiming  

## Related

- [ADR-006 Product Positioning](../ADR-006-product-positioning.md)  
- [VALUE_PROPOSITION.md](../VALUE_PROPOSITION.md)  
- [MANIFESTO.md](../../MANIFESTO.md)  

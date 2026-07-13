# Value Proposition — Undeletion

**Canonical positioning:** [ADR-006](ADR-006-product-positioning.md)  
**Limits:** [philosophy/WHAT_UNDELETION_IS_NOT.md](philosophy/WHAT_UNDELETION_IS_NOT.md)  
**Complement to carvers:** [philosophy/WHEN_CARVING_ENDS.md](philosophy/WHEN_CARVING_ENDS.md)  
**Evidence (how we measure):** [validation/BENCHMARK_PROTOCOL.md](validation/BENCHMARK_PROTOCOL.md)

## Strategic invariant

> **Pipeline > Model**

In two years there will be better models. In five years nobody will remember which GGUF we used. If value lives in the **decision pipeline**, advantage does not depend on model fashion.

## One sentence (no “AI” required)

> Undeletion is a **decision pipeline over fragmented evidence**: when file carving reaches its limits, it makes **explicit, auditable, reproducible decisions** about how to attempt reconstruction—and records why it reconstructed, failed, or stopped—**local-first**.

If that sentence holds without naming a model, product identity is healthy.

## One sentence (category label)

> **Evidence-guided reconstruction engine** — process-first, not outcome-lottery.

## One paragraph (problem → promise)

Traditional file-carving tools recover what still has enough structure to be identified. When a file is fragmented, partially overwritten, or metadata-damaged, the usual outcome is a corrupt file—or no result.

Undeletion addresses that intermediate space. It does not primarily promise “we will always rebuild the file.” It promises something more defensible in forensic settings: **governed decisions** at each stage—classify, cluster, reassemble, triage, optionally repair—with scores, phase separation, and failure as first-class results.

## What we sell (order of importance)

1. **The decision pipeline** — classify → cluster → reassemble → triage → repair  
2. **Explainability of process** — why reconstruct / why stop / what was repaired  
3. **Evidence and audit artifacts** — buckets, manifests, reports, JSON contracts  
4. **Phase separation** — reconstruct first; resurrect only when explicitly invoked  
5. **Local-first operations** — rules and optional on-box models; cloud off by default  
6. **Models (secondary)** — improve stages; never define the product  

Swap the models tomorrow: still Undeletion.  
Remove the pipeline: not Undeletion.

## Promise shift (commercial core)

| Fragile promise | Robust promise |
|-----------------|----------------|
| “We always reconstruct” | “We always **decide explicitly** and leave a trail” |
| “Better than PhotoRec” | “**Next stage** when carving ends” |
| “Powered by AI” | “**Pipeline-governed** reconstruction; models optional” |
| Feature checklist | **Pipeline capabilities** at named stages |

For DFIR buyers, **justification of process** can matter as much as the recovered bytes.

## Language: capabilities, not features

| Avoid | Prefer |
|-------|--------|
| Added PNG support | Expanded reconstruction capability for PNG corruption patterns |
| New AI feature | New Phase-2 decision path under validator gates |
| More formats | Better evidence handling for format family X at stage Y |

## Verbs

| Do not collapse into | Prefer |
|----------------------|--------|
| “We recover files better” | “We **decide how to reconstruct** from evidence” |
| “AI magic undelete” | “**Auditable decisions** across pipeline stages” |
| “PhotoRec replacement” | “**Next stage** after carving reaches its limits” |

**Recover** = locate identifiable structure.  
**Reconstruct** = decide how to restore coherence.  
**Resurrect** = decide whether/how to repair under gates.  
**Stop** = decide evidence is insufficient—and say so.

## Audience messages

### DFIR / lab

Not only blobs: triage, manifests, phase-separated repair, and a stop reason when evidence runs out.

### Enterprise / air-gapped

Default path needs no network. Sandboxes, typed IPC, fail-loud scans.

### Automation / agents

Same pipeline via CLI and MCP with Pydantic/JSON: decisions as data.

### Power user

When carving stops helping, reconstruction decisions continue—or stop with an explanation.

## Claim discipline

**Allowed now (architecture-backed):**

- Decision pipeline with named stages  
- Phase separation; local-first  
- Auditable artifacts; failure buckets  
- Handoff narrative vs carving  

**Not allowed until sealed under BENCHMARK_PROTOCOL:**

- General superiority over PhotoRec or peers  
- Guaranteed reconstruction under insufficient evidence  
- “Always fixes corrupt files”  

Preferred comparative phrasing:

> When file carving reaches its limits, Undeletion continues with an auditable reconstruction phase.

## Taglines (pick one, stay consistent)

1. **Pipeline > Model. Decisions > Magic.**  
2. **Evidence-guided reconstruction—after carving ends.**  
3. **Not only recover. Decide—and leave a trail.**  
4. **Forensic reconstruction engine. Local-first. Phase-separated.**  

Avoid leading with: “The AI Engine for undeletion.”

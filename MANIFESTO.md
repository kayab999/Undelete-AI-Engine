# Undeletion Collaborator Manifesto

This project, *Undeletion*, is an **evidence-guided forensic reconstruction engine**. Collaborators are stewards of technical integrity, forensic honesty, and a product boundary that complements—not pretends to replace—classical file carving.

## Core Tenets for Collaborators

1. **Forensic Accuracy is Paramount:** This is not a "magic button." Every reassembly decision must be backed by evidence (entropy, fragment analysis, or validated headers). Never trade accuracy for speed.
2. **Blast Radius Minimization:** Every architectural change must consider the consequences of failure. IPC should be validated, memory must be contained, and I/O must be safe.
3. **Documentation is Code:** A feature without a corresponding ADR or documentation update is incomplete. If it cannot be explained, it should not be implemented.
4. **Resilience over Performance:** While performance is critical, it must never compromise system stability. OOM errors or silent data corruption are unacceptable.
5. **Collaborative Transparency:** When proposing changes, justify them through the lens of forensic requirements. Discuss major design decisions (ADRs) early and openly.
6. **Pipeline > Model:** The product is classify → cluster → reassemble → triage → repair. Models are stages, not the brand. Prefer work that improves evidence and audit over swapping architectures for marketing.
7. **Process over Outcome Lottery:** We promise explicit, auditable decisions—including the decision to stop—not “always reconstruct.” Stopping with a reason is success of process.
8. **Honest Limits:** Do not hide heuristic or generative repair as exact recovery. Do not silently merge Phase 1 and Phase 2. Reject “let the LLM rewrite all corrupt files.” See [WHAT_UNDELETION_IS_NOT](docs/philosophy/WHAT_UNDELETION_IS_NOT.md).
9. **Complement Carvers:** We are the next stage when carving reaches its limits—not “PhotoRec, but better.” See [WHEN_CARVING_ENDS](docs/philosophy/WHEN_CARVING_ENDS.md) and [ADR-006](docs/ADR-006-product-positioning.md).
10. **Capabilities, not Feature Bingo:** Name pipeline stages and decisions in changelogs and reviews.

## How to Contribute
- **Position:** Confirm the change serves reconstruction, audit, or local-first operation under ADR-006.
- **Design:** Before major architectural changes, draft a new ADR in `docs/` and propose it in a PR.
- **Development:** Follow the conventions set in the `DEVELOPMENT_GUIDE.md`.
- **Validation:** Every change must include automated tests that reproduce the failure case or verify the new requirement.
- **Integrity:** Never disable safety checks, type validation, or architectural boundaries.

*By participating in this project, you commit to upholding these standards, ensuring Undeletion remains a trusted reconstruction tool in the forensic community.*

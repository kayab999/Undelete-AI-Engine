# Undeletion AI Collaborator Manifesto

This project, *Undeletion AI*, is built on the foundation of technical integrity, forensic reliability, and open-source collaboration. As a collaborator, you are stewards of this codebase and the data recovery capability it provides.

## Core Tenets for Collaborators

1. **Forensic Accuracy is Paramount:** This is not a "magic button." Every reassembly decision must be backed by evidence (entropy, fragment analysis, or validated headers). Never trade accuracy for speed.
2. **Blast Radius Minimization:** Every architectural change must consider the consequences of failure. IPC should be validated, memory must be contained, and I/O must be safe.
3. **Documentation is Code:** A feature without a corresponding ADR or documentation update is incomplete. If it cannot be explained, it should not be implemented.
4. **Resilience over Performance:** While performance is critical, it must never compromise system stability. OOM errors or silent data corruption are unacceptable.
5. **Collaborative Transparency:** When proposing changes, justify them through the lens of forensic requirements. Discuss major design decisions (ADRs) early and openly.

## How to Contribute
- **Design:** Before major architectural changes, draft a new ADR in `docs/` and propose it in a PR.
- **Development:** Follow the conventions set in the `DEVELOPMENT_GUIDE.md`.
- **Validation:** Every change must include automated tests that reproduce the failure case or verify the new requirement.
- **Integrity:** Never disable safety checks, type validation, or architectural boundaries.

*By participating in this project, you commit to upholding these standards, ensuring that Undeletion AI remains a trusted tool in the forensic community.*

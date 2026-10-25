# Known Limitations — Undeletion `v1.1.0-rc1`

This document is intentional. Explicit limits make the product **serious**, not weak.

Authority: sealed case packs, scale spike, peer-handoff, and `docs/validation/BENCHMARK_PROTOCOL.md`.

---

## Product scope

| Limitation | Detail |
| --- | --- |
| Not a PhotoRec replacement | Locate/extract remains PhotoRec-class first for simple cases |
| Not every format/FS | No “magic undelete for everything” promise |
| Pipeline > Model | Models are replaceable stages; GGUF optional and unbundled |
| Lab / specialist RC | Not consumer GA; not legal authentication of recovered content |

---

## Evidence & protocol

| Limitation | Detail |
| --- | --- |
| Synthetic sealed images | Case packs are miniature / controlled — not multi-GB hostile drives |
| Peer-handoff scope | `peer-handoff-v1` covers named cases only (`txt-header-wipe-contig-v1`, `mixed-noise-v1`) |
| No general superiority | Peer runs do not authorize “better than PhotoRec” claims |
| PhotoRec optional | Not bundled; not a CI dependency |
| Validator-pass ≠ authenticity | Format validators do not equal forensic content authenticity |
| Residual false files | e.g. mixed-noise / dense junk may still emit unmatched outputs; rate is **reported**, not hidden |

---

## Reconstruction behavior

| Limitation | Detail |
| --- | --- |
| Header wipe | Exact SHA-256 match often impossible; similarity / body recovery may still succeed |
| Cluster truncation | `UNDELETE_MAX_FRAGMENTS` default **100** — dense junk clusters truncate (scale spike soft pressure); truncation events are now written to a structured audit artifact. |
| Fragment store caps | `UNDELETE_MAX_FRAGMENT_MB` / optional count cap abort fail-loud when exceeded |
| Fragment writes | Scan fragment store and recovered outputs use atomic writes (GA-005). |
| Phase 2 optional | Rules-only path is first-class; GGUF may be absent |
| Nondeterminism | Worker / model paths can vary secondary artifacts; deterministic flags preferred for protocol tables |

---

## Architecture (maintainability)

| Limitation | Detail |
| --- | --- |
| Manager session bag | Phase services hold `self.m` (full Manager); cross-service private calls couple phases (ADR-007 follow-up / ARCHITECTURE_AUDIT A1-1) |
| Test shims on Manager | `get_validator` remains re-exported for test patching; `services/bridge.py` and cap re-exports are retired (A1-2) |
| Naming | `src/gui/bridge.py` and `src/repair/resurrection_bridge.py` are distinct roles (GUI worker vs repair wrapper); LLM `services/bridge.py` retired — see architecture audit A2-1 |

Full findings and remediation phases: [`reports/audits/ARCHITECTURE_AUDIT_RC2.md`](../../reports/audits/ARCHITECTURE_AUDIT_RC2.md).

---

## Scale & resources (measured)

From `reports/scale_spike_report.md` (`long-scan-fragments-v1`, N=3):

| Observation | Implication |
| --- | --- |
| Checkpoint ~25 KB | No emergency binary checkpoint refactor |
| Scan ≪ reassembly wall time | Soft pressure is reassembly / dense clusters |
| Peak RSS ~2.2 GB class on lab host | Elevated; site-size workers and RAM |
| IPC base64 | Latent cost; deferred until multi-GB spike shows domination |
| Worker deaths / ScanIncomplete | Not observed on that spike |

---

## Active GA readiness leases

| Lease ID | Detail | Lease Expires | Rationale |
| --- | --- | --- | --- |
| **GA-007** | No git remote configured (`git remote -v` empty) | 2026-12-31 | Lab RC distribution via local tags and SBOM; remote push deferred to operator-controlled origin post-GA sign-off |
| **GA-010** | Destructive test suite breadth (4 core destructive tests) | 2026-12-31 | Process-level arena reset/respawn, frame-length rejection, SIGKILL blast radius, and pipeline resilience are covered; SIGKILL mid-reassembly and checkpoint corruption under load remain post-1.0 targets |
| **GA-011** | Services still hold full Manager context (`self.m`) | scheduled | Cross-service private access is blocked by the layer probe; context reduction remains ROADMAP Arch Phase 2 |

---

## Security & ops

| Limitation | Detail |
| --- | --- |
| Dev MCP soft-open | Without release flags, localhost MCP may be soft-open — **not for production** |
| Sandbox paths | Reads/writes constrained; unusual paths need explicit env roots |
| Cleanup | Only scratch/tmp — operators must not assume full wipe of evidence dirs |
| Multi-tenant | Not designed as multi-tenant SaaS without additional isolation |
| License | No root LICENSE or `pyproject.toml` license metadata; operator deferred the legal choice |

---

## What v1.1.0-rc1 still does **not** claim

- General production recovery rates  
- Bit-exact recovery after irreversible wipe  
- Superiority over carvers outside protocol tables  
- That `all_success_criteria_met` on synthetic packs equals field performance  

---

## When to reopen deferred work

| Deferred item | Trigger |
| --- | --- |
| Binary / compact checkpoint | Checkpoint size or load time becomes material |
| IPC shared-memory / raw payload | Multi-GB spike shows IPC/RSS domination |
| Cluster policy hardening | Legitimate multi-fragment GT harmed by cap, or wall time unacceptable |
| Broader peer-handoff cases | New **corruption class** evidence needed — not format-count expansion |

---

## Related

- [`RELEASE_NOTES_v1.1.0-rc1.md`](RELEASE_NOTES_v1.1.0-rc1.md)
- [`DEPLOY_CHECKLIST.md`](DEPLOY_CHECKLIST.md)
- [`../validation/TECHNICAL_AUDIT.md`](../validation/TECHNICAL_AUDIT.md)
- [`../philosophy/WHAT_UNDELETION_IS_NOT.md`](../philosophy/WHAT_UNDELETION_IS_NOT.md)

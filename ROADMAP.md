# Undeletion — Long-Term Roadmap

Trajectory from research prototype to production **forensic reconstruction** tool.  
Product boundary: [ADR-006](docs/ADR-006-product-positioning.md) · [What we are not](docs/philosophy/WHAT_UNDELETION_IS_NOT.md).

## Current Status
- **Positioning:** Evidence-guided reconstruction engine; complementary to PhotoRec-class carving (not a replacement war).
- **Core Engine & Data Flow:** Stable — 122 tests, E2E txt recovery + sealed case pack protocol verified.
- **Two-Phase Pipeline:** Recover/reconstruct → Resurrect (ADR-005) with CLI/MCP parity.
- **Intelligence & Reassembly:** Heuristic classifier + contiguous disk-order fast path; beam search for non-contiguous clusters.
- **Local-First Repair:** Rule layer (jpeg/png/zip/docx/text) + optional external GGUF; API escalation disabled by default.
- **Reliability & Scaling:** Robust distributed pipeline and memory management.

## Roadmap: Post-Session Objectives

### High Priority
- [x] **Spatial Locality in Reassembly:** Contiguous fragments reassemble in disk block order (2026-06).
- [x] **Heuristic Block Classification:** Magic-byte + ASCII refinement before CNN grouping (2026-06).
- [x] **Product Positioning Docs:** ADR-006 (decision pipeline, Pipeline > Model), value prop, philosophy (2026-07).
- [x] **Benchmark protocol:** [docs/validation/BENCHMARK_PROTOCOL.md](docs/validation/BENCHMARK_PROTOCOL.md) — measure before claim (2026-07).
- [x] **First sealed case pack:** `txt-header-wipe-contig-v1` + seal/run scripts + protocol health tests (Undeletion-only; no peer claims).
- [x] **Repository freeze:** Commit/tag `v0.1.0-rc1` (2026-07-13).
- [ ] **Peer tool slot:** Optional PhotoRec (or peer) runs under the same case pack—still no general superiority narrative.
- [ ] **Case pack expansion:** non-contiguous fragments; JPEG/PNG header wipe; ZIP structure damage.
- [ ] **Dependency Modernization:** Ensure `python-magic` / libmagic baseline is solid in Docker and docs.
- [ ] **Prompt Engineering:** Fine-tune local LLM prompts for complex ZIP/MP4 structure repair to minimize header hallucination (Phase 2 only).

### Medium Priority
- [ ] **Advanced Forensic Reporting:** JSON/PDF export of reconstruction decisions suitable for legal/forensic documentation (audit is product, not garnish).
- [ ] **Format Plugins:** Modular format support for third-party parsers without core rewrites—plugins must feed evidence/triage, not only signatures.
- [ ] **Interactive Triage:** GUI marking/discarding of blocks before reassembly (operator evidence, not black-box).

### Long Term
- [ ] **Filesystem metadata (NTFS/APFS/ext4):** Supplement fragment reconstruction with metadata evidence—not a stealth carver rebrand.
- [ ] **Remove Cloud API Layer:** Drop `escalate_repair` once local rules + GGUF cover production cases.

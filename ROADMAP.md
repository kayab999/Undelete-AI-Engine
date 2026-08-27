# Undeletion — Long-Term Roadmap

Trajectory from research prototype to production **forensic reconstruction** tool.  
Product boundary: [ADR-006](docs/ADR-006-product-positioning.md) · [What we are not](docs/philosophy/WHAT_UNDELETION_IS_NOT.md).

## Current Status
- **Positioning:** Evidence-guided reconstruction engine; complementary to PhotoRec-class carving (not a replacement war).
- **Version:** **`v0.1.0-rc2`** — release consolidation (deploy checklist, SBOM, pip-audit, known limitations).
- **Core Engine & Data Flow:** Stable — protocol multi-case suite + GUI lifecycle + integrity locks.
- **Two-Phase Pipeline:** Recover/reconstruct → Resurrect (ADR-005) with CLI/MCP parity.
- **Evidence:** mixed-noise, junk decision forensics, scale spike, peer-handoff-v1 under protocol.
- **Local-First Repair:** Rule layer (jpeg/png/zip/docx/text) + optional external GGUF; API escalation disabled by default.

## Roadmap: Post-Session Objectives

### High Priority
- [x] **Spatial Locality in Reassembly:** Contiguous fragments reassemble in disk block order (2026-06).
- [x] **Heuristic Block Classification:** Magic-byte + ASCII refinement before CNN grouping (2026-06).
- [x] **Product Positioning Docs:** ADR-006 (decision pipeline, Pipeline > Model), value prop, philosophy (2026-07).
- [x] **Benchmark protocol:** [docs/validation/BENCHMARK_PROTOCOL.md](docs/validation/BENCHMARK_PROTOCOL.md) — measure before claim (2026-07).
- [x] **First sealed case pack:** `txt-header-wipe-contig-v1` + seal/run scripts + protocol health tests (Undeletion-only; no peer claims).
- [x] **Repository freeze:** Commit/tag `v0.1.0-rc1` (2026-07-13).
- [x] **Peer tool slot:** `peer-handoff-v1` under BENCHMARK_PROTOCOL — optional PhotoRec + Undeletion decision trail; no general superiority narrative (`reports/peer_handoff_report.md`).
- [x] **Case pack expansion (v0.2 evidence):** jpeg-noncontig, png-header-corrupt, zip-truncated, mixed-noise, long-scan-fragments.
- [x] **RC2 release consolidation:** notes, deploy checklist, known limitations, SBOM, pip-audit workflow, `scripts/verify_release.py` (2026-07-30).
- [x] **Tag `v0.1.0-rc2`:** `fbb7b9c` tagged 2026-07-30 — `python3 scripts/verify_release.py` 19/19 PASS (lab RC, not consumer GA).
- [x] **Dependency Modernization:** `python-magic` / `libmagic1` baseline solid in `Dockerfile` + `docker-compose.yml` + docs (RC2).
- [ ] **Prompt Engineering:** Fine-tune local LLM prompts for complex ZIP/MP4 structure repair to minimize header hallucination (Phase 2 only).

### Medium Priority
- [x] **Architecture audit (RC2):** [`reports/audits/ARCHITECTURE_AUDIT_RC2.md`](reports/audits/ARCHITECTURE_AUDIT_RC2.md) — session bag, cycles, layer rules (2026-07-30).
- [x] **Arch Phase 1 — dependency hygiene:** move LLM backends out of `services/bridge.py`; break validators↔registry cycle; lazy registry (no `sys.path` mutation) — **done on `arch/phase1-hygiene@030cf87`, not yet merged to `main`**.
- [ ] **Arch Phase 2 — RecoverySession:** services take session context, not full Manager; FragmentStore/ArtifactStore ports; retire monkeypatch re-exports.
- [ ] **Arch Phase 3 — integrity consistency:** atomic `.fragments` writes; structured cluster-truncation audit artifact.
- [ ] **Advanced Forensic Reporting:** JSON/PDF export of reconstruction decisions suitable for legal/forensic documentation (audit is product, not garnish).
- [ ] **Format Plugins:** Modular format support for third-party parsers without core rewrites—plugins must feed evidence/triage, not only signatures.
- [ ] **Interactive Triage:** GUI marking/discarding of blocks before reassembly (operator evidence, not black-box).

### Long Term
- [ ] **Filesystem metadata (NTFS/APFS/ext4):** Supplement fragment reconstruction with metadata evidence—not a stealth carver rebrand.
- [ ] **Remove Cloud API Layer:** Drop `escalate_repair` once local rules + GGUF cover production cases.

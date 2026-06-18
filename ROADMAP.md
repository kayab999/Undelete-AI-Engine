# Undeletion AI Engine — Long-Term Roadmap

This roadmap outlines the future development trajectory of the Undeletion AI engine, transitioning from a research prototype to a production-grade forensic tool.

## Current Status
- **Core Engine & Data Flow:** Stable and battle-tested.
- **Intelligence & Reassembly:** Functional, with advanced heuristic reassembly.
- **Reliability & Scaling:** Robust distributed pipeline and memory management.

## Roadmap: Post-Session Objectives

### High Priority
- [ ] **Spatial Locality in Clustering:** Enhance reassembly by weighting contiguous physical blocks higher than isolated ones in the sequencing algorithm.
- [ ] **Dependency Modernization:** Integrate `python-magic` into the `Dockerfile` for improved file-type identification baseline.
- [ ] **Prompt Engineering:** Fine-tune LLM prompts specifically for complex ZIP and MP4 structure reconstruction to minimize header hallucination errors.

### Medium Priority
- [ ] **Advanced Forensic Reporting:** Implement a JSON/PDF export feature for reassembly reports suitable for legal/forensic documentation.
- [ ] **Format Plugins:** Modularize format support to allow third-party developers to plug in new file format parsers without modifying the core engine.
- [ ] **Interactive Triage:** Enhance the GUI to allow manual marking/discarding of blocks before reassembly starts, reducing compute load.

### Long Term
- [ ] **Cross-Platform Support:** Expand support to NTFS/APFS/ext4 metadata parsing to supplement fragment-based recovery.
- [ ] **Cloud-Edge Hybrid:** Implement an edge-heavy mode to do preliminary classification on local hardware and cloud-based reassembly for complex, heavily corrupted files.

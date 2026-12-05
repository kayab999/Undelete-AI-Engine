# Status & Claims

**Last verified:** 2026-12-05 on `main` (see `git log -1` for the exact commit).  
**Authority:** this file, `reports/audits/ga_debt_ledger.toml`, and CI. Hand-written
release prose in `README.md` / `HANDOVER.md` is subordinate.

This page exists to keep public claims aligned with evidence. Until task 0.3b lands,
it is updated manually; after that, CI generates the “Verified facts” block.

---

## Verified facts

| Check | Result | Command / source |
|---|---|---|
| Test suite | **249 passed** | `QT_QPA_PLATFORM=offscreen pytest tests/ -q` |
| `def test_` functions | 238 (45 class methods; 249 collected) | `pytest --collect-only -q` |
| Ruff | clean with the current narrow rule set (`F,E4,E7,E9`) | `ruff check src/ tests/` |
| Bandit | 0 medium/high; 23 low | `bandit -c bandit.yaml -r src/ -ll` |
| Layer probe | clean | `python3 scripts/check_layering.py` |
| CI (Tribunal) | **green** on `main` | GitHub Actions run 47495030194 |
| Dependency audit | **97 advisories in 12 packages** (snapshot) | `pip-audit -r requirements.lock` |
| `torch` / `torchvision` | not auditable by pip-audit | CPU wheels from the PyTorch index |
| mypy | **27 errors** (`--ignore-missing-imports`), **32** default; not a gate | `mypy src` |
| Remote tags | **0** | `git ls-remote --tags origin` |
| Local tags | 5 annotated, **unsigned** | `git tag` |
| GitHub releases | **0** | `gh release list` |
| AppImage | build script + AppDir recipe exist; **not built in CI, not released** | `packaging/build_appimage.sh` |
| MCP default | **stdio**, no token or port; HTTP is opt-in with Bearer auth; `auth_token` is deprecated and ignored | `src/mcp_server.py::run_server`; `tests/test_mcp_transport.py` |
| Worker isolation | RLIMITs (AS/CPU/CORE/NOFILE/NPROC) + image/ZIP decompression caps; no network/syscall/filesystem isolation | `src/utils/pipeline.py`, `src/utils/validators.py`, `tests/test_resource_caps.py` |
| Forensic manifest | no per-file SHA-256, no config/model snapshot, no UTC, not signed | `src/utils/reporter.py` |

## Allowed claims today

- “Decision pipeline over fragmented evidence: classify → cluster → reassemble →
  triage → optional repair.”
- “Local-first by default; no cloud or network required for the default path.”
- “Rules-only resurrection works airgapped.”
- “249 tests pass on the current commit.”
- “Models are optional stages; heuristics-only degraded mode exists.”
- “MCP runs over stdio with no token by default; HTTP is opt-in with Bearer auth.”
- “Not a PhotoRec replacement; it is the next stage after carving.”

## Claims forbidden until the named gate closes

| Claim | Blocker |
|---|---|
| “Enterprise RC” / “enterprise-grade” | 0.1, 1.1, 1.2, 1.3, 1.4, 1.7 |
| “Forensically auditable” / “chain of custody” | 1.1 (per-file hashes, config, signing) |
| “Reproducible build” (bit-identical) | Use “attested build” after 1.4; bit-identical is not a realistic target with torch/Qt |
| “No known vulnerabilities” | 0.1 (currently open advisories) |
| “Sandboxed / isolated parsing” | 1.7 (no OS isolation yet) |
| “Superior to PhotoRec/Scalpel” | 2.4 (no peer benchmark with confidence intervals) |
| “Windows/macOS support” | 2.5 / M5 |
| “3B model is commercially usable” | 3B-Instruct is `qwen-research`; use 1.5B Apache or explicit acceptance |

## Current maturity

**Lab-grade RC.** Functional pipeline, tests, CI and honest limitations exist; the
product is not yet release-integrity-complete or enterprise-ready. See
[`docs/security/THREAT_MODEL.md`](security/THREAT_MODEL.md) and
[`docs/ADR-010-mcp-transport.md`](ADR-010-mcp-transport.md).

## Open blockers by gate

- **M0:** dependency re-lock + PR audit gate; claims truth pass; STRIDE review.
- **M1:** explicit read/write sandbox; stdio default without token; worker isolation
  ([design](security/WORKER_ISOLATION.md)); early scale spike.
- **M2:** manifest v2 + `--deterministic`; signed tags/releases + attestations;
  container hardening; model license policy.
- **M3:** mutation/property gates; preregistered benchmark; fuzzing; third-party notices.

## Update procedure

1. Run the commands above on a clean tree.
2. Update this file in the same commit as any claim change in `README.md` or
   `HANDOVER.md`.
3. Do not mark a gate green without a linked evidence artifact (test output, audit JSON,
   benchmark run, or release checksum).

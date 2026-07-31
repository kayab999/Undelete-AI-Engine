# Release Notes — Undeletion `v0.1.0-rc2`

**Status:** Release Candidate 2 (lab / specialist distribution)  
**Date:** 2026-07-30  
**Prior freeze:** `v0.1.0-rc1` (2026-07-13)

RC2 consolidates the post-RC1 hardening, integrity, evidence, scale, and peer-handoff work into a **distributable, documented** candidate. It is not consumer GA.

### Release-readiness supersession

| Snapshot | Tests / gate | Use for ship? |
| --- | ---: | --- |
| RC1 technical audit (historical) | **128 passed** | No — archive only |
| RC2 `verify_release.py` | **183 passed** · **19/19 PASS** | **Yes** |

```text
RC1 technical audit baseline: 128 passed.
RC2 release verification: 183 tests passing, verify_release 19/19 PASS.
This RC2 consolidation supersedes the RC1 audit snapshot for release-readiness.
```

Also verified at RC2 close: ruff clean · bandit medium+ clean · SBOM generated · MCP fail-closed in release mode.

---

## What changed since RC1

### Security hardening

- MCP fail-closed when `UNDELETE_RELEASE=1`, frozen binary, or `UNDELETE_MCP_REQUIRE_TOKEN=1`
- Cleanup scoped to `.scratch` / `.tmp` only (no wipe of triage outputs)
- Fragment store caps + free-space precheck
- GUI pause budget under worker idle timeout
- Tray close dialog (no silent ghost when possible)

### Data integrity

- Unified output lock (`src/utils/output_lock.py`)
- Atomic recovered / manifest / audit writes (`src/utils/io_atomic.py`)

### Release engineering

- Pinned `requirements.lock` (CPU torch) + `requirements-dev.lock`
- Bandit medium+ CI gate (no `|| true`)
- SBOM artifact under `sbom/`
- Scheduled / manual `pip-audit` workflow
- Packaging verification script (`scripts/verify_release.py`)
- Deploy checklist (`docs/release/DEPLOY_CHECKLIST.md`)

### Architecture & product

- Manager facade + phase services (ADR-007)
- GUI lifecycle e2e suite (`QT_QPA_PLATFORM=offscreen`)
- Candidate min-evidence gates + `candidate_rejections.json`
- Scale spike measured — IPC/checkpoint refactor **deferred**
- Peer-handoff-v1 under `BENCHMARK_PROTOCOL` — PhotoRec optional, **not** in CI

### Benchmark evidence

| Pack / report | Role |
| --- | --- |
| `txt-header-wipe-contig-v1` | Contiguous header-wipe baseline |
| `mixed-noise-v1` | Decision quality under junk/noise |
| `long-scan-fragments-v1` + `reports/scale_spike_report.md` | Resource governance |
| `peer-handoff-v1` + `reports/peer_handoff_report.md` | Carving → reconstruction handoff |

---

## Allowed claims (RC2)

Use only claims that match sealed evidence and protocol language:

- Undeletion is a **decision pipeline** (classify → cluster → reassemble → triage → [resurrect]) with phase separation.
- Phase 1 does not silently auto-repair (`phase_violation_count = 0` on sealed protocol runs).
- On named sealed cases under `peer-handoff-v1`, PhotoRec produced a **candidate set**; Undeletion produced a **phase-separated decision trail**.
- Canonical positioning sentence:

  > When file carving reaches its limits, Undeletion continues with an auditable reconstruction phase.

- Classical carving remains an appropriate **first line** for simple contiguous / signature-rich cases.

---

## Forbidden claims (RC2)

Do **not** ship or market these without broader protocol peer evidence:

- “Undeletion is better than PhotoRec” (any general scope)
- “Undeletion recovers more files in general”
- “Use Undeletion instead of PhotoRec”
- File count as the sole headline recovery metric
- Guaranteed bit-exact recovery after header wipe / heavy overwrite
- “Works for every format and filesystem”
- Validator-pass as forensic authenticity of content

See: `docs/philosophy/WHAT_UNDELETION_IS_NOT.md`, `docs/validation/BENCHMARK_PROTOCOL.md`.

---

## Install (reproducible)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -U pip
pip install -r requirements.lock
# optional dev tools:
pip install -r requirements-dev.lock
export PYTHONPATH=$(pwd)
python3 -c "from src.version import __version__; print(__version__)"
```

GGUF repair models are **not** bundled. PhotoRec is **not** bundled.

---

## Verification

```bash
export PYTHONPATH=$(pwd)
export QT_QPA_PLATFORM=offscreen
python3 scripts/verify_release.py
# or step-by-step:
ruff check src/ tests/
bandit -c bandit.yaml -r src/ -ll
python3 -m pytest tests/ --ignore=tests/destructive -q
```

---

## Known limitations

See full list: [`docs/release/KNOWN_LIMITATIONS.md`](KNOWN_LIMITATIONS.md).

Highlights:

- Residual `false_file_rate` possible under junk-dense packs
- `UNDELETE_MAX_FRAGMENTS=100` cluster truncation is explicit soft pressure
- Checkpoint JSON / IPC base64 deferred (scale spike did not justify emergency refactor)
- Peer-handoff limited to named sealed cases; PhotoRec optional
- Lab / specialist RC — not consumer GA

---

## Deploy

Follow [`docs/release/DEPLOY_CHECKLIST.md`](DEPLOY_CHECKLIST.md) before any non-dev MCP or packaged install.

Minimum release env:

```bash
export UNDELETE_RELEASE=1
export UNDELETE_MCP_REQUIRE_TOKEN=1
export UNDELETE_MCP_TOKEN='…'   # strong secret
export UNDELETE_MCP_HOST=127.0.0.1
```

---

## Tag (manual — not automatic)

Do **not** create `v0.1.0-rc2` as a side-effect of the release commit.

1. Clean host  
2. `python3 scripts/verify_release.py` (19/19)  
3. Follow [`TAG_CHECKLIST_v0.1.0-rc2.md`](TAG_CHECKLIST_v0.1.0-rc2.md)  
4. `git tag -a v0.1.0-rc2 -F docs/release/TAG_MESSAGE_v0.1.0-rc2.txt`  
5. Push `main` and the tag explicitly after review  

## Related

| Doc | Role |
| --- | --- |
| [`DEPLOY_CHECKLIST.md`](DEPLOY_CHECKLIST.md) | Operator deploy gate |
| [`KNOWN_LIMITATIONS.md`](KNOWN_LIMITATIONS.md) | Explicit limits |
| [`TAG_CHECKLIST_v0.1.0-rc2.md`](TAG_CHECKLIST_v0.1.0-rc2.md) | Pre-tag / push checklist |
| [`TAG_MESSAGE_v0.1.0-rc2.txt`](TAG_MESSAGE_v0.1.0-rc2.txt) | Annotated tag body |
| [`COMMIT_MESSAGE_v0.1.0-rc2.txt`](COMMIT_MESSAGE_v0.1.0-rc2.txt) | Release commit body |
| [`../validation/TECHNICAL_AUDIT.md`](../validation/TECHNICAL_AUDIT.md) | Audit index |
| [`../../reports/peer_handoff_report.md`](../../reports/peer_handoff_report.md) | Handoff evidence |
| [`../../reports/scale_spike_report.md`](../../reports/scale_spike_report.md) | Scale decision |
| [`../../sbom/`](../../sbom/) | SBOM artifacts |

# Checkpoint: Undeletion — Release Candidate 2 (RC2)

**Date:** 2026-07-30  
**Status:** **RC2 CONSOLIDATION** — version `v0.1.0-rc2` (`src/version.py`)  
**Prior freeze:** `v0.1.0-rc1` (2026-07-13)

## What RC2 is

RC2 is not a feature explosion. It is the point where post-RC1 work becomes **distributable with guarantees**:

| Area | Artifact |
| --- | --- |
| Version | `src/version.py` → `0.1.0-rc2` |
| Release notes + claims | `docs/release/RELEASE_NOTES_v0.1.0-rc2.md` |
| Deploy gate | `docs/release/DEPLOY_CHECKLIST.md` |
| Known limits | `docs/release/KNOWN_LIMITATIONS.md` |
| SBOM | `sbom/cyclonedx.json`, `sbom/spdx.json` |
| Dependency audit | `.github/workflows/pip-audit.yml` |
| Local verify | `scripts/verify_release.py` |
| Peer narrative | `reports/peer_handoff_report.md` |
| Scale decision | `reports/scale_spike_report.md` |

## Closed since RC1 (summary)

- P0 resource lifecycle + MCP fail-closed  
- P2 output lock + atomic writes  
- Pinned locks + Bandit CI gate  
- Manager phase services (ADR-007)  
- GUI lifecycle suite  
- mixed-noise + junk decision forensics  
- Scale spike (no emergency IPC/checkpoint)  
- peer-handoff-v1 under protocol  

## Verify

```bash
source .venv/bin/activate
export PYTHONPATH=$(pwd)
export QT_QPA_PLATFORM=offscreen
python3 scripts/verify_release.py
```

## Tag (when ready)

```bash
# after verify_release is green and release notes reviewed
git tag -a v0.1.0-rc2 -m "Undeletion RC2: consolidation + evidence + deploy checklist"
```

## Cold start

1. [HANDOVER.md](HANDOVER.md) (historical RC1 context still useful)  
2. [docs/release/RELEASE_NOTES_v0.1.0-rc2.md](docs/release/RELEASE_NOTES_v0.1.0-rc2.md)  
3. [docs/ADR-006-product-positioning.md](docs/ADR-006-product-positioning.md)  
4. [docs/validation/TECHNICAL_AUDIT.md](docs/validation/TECHNICAL_AUDIT.md)  

# Software Bill of Materials (SBOM)

Generated from pinned lockfiles for **Undeletion `1.1.0-rc1`** (103 components; license metadata is best-effort).

| File | Format |
| --- | --- |
| `cyclonedx.json` | CycloneDX 1.5 |
| `spdx.json` | SPDX 2.3 (package list) |
| `sbom_meta.json` | Generation metadata |

## Regenerate

```bash
export PYTHONPATH=$(pwd)
python3 scripts/generate_sbom.py
# include dev tools:
python3 scripts/generate_sbom.py --include-dev
```

## Notes

- Source of truth is `requirements.lock` (runtime). Dev tools are optional via `--include-dev`.
- PhotoRec / GGUF models are **not** product dependencies and do not appear here.
- Re-run after any lockfile change before tagging a release. CI verifies the committed component name/version set is reproducible; license metadata is best-effort from installed package metadata.

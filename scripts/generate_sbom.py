#!/usr/bin/env python3
"""
Generate CycloneDX SBOM from requirements.lock (and optionally requirements-dev.lock).

Does not require cyclonedx-bom at runtime: pure parser of pip-compile style locks.
Optional: if cyclonedx-py is installed, can also emit via that tool (--tool cyclonedx).

Usage:
  python3 scripts/generate_sbom.py
  python3 scripts/generate_sbom.py --include-dev
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SBOM_DIR = ROOT / "sbom"

_REQ_LINE = re.compile(
    r"^(?P<name>[A-Za-z0-9_.\-]+)==(?P<version>[^\s\\#;]+)",
)


def _git_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
    except Exception:
        return "unknown"


def _product_version() -> str:
    try:
        sys.path.insert(0, str(ROOT))
        from src.version import __version__

        return __version__
    except Exception:
        return "0.0.0"


def parse_lock(path: Path) -> list[dict[str, str]]:
    comps: list[dict[str, str]] = []
    if not path.is_file():
        return comps
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("-"):
            continue
        # strip trailing comments
        line = line.split("#", 1)[0].strip().rstrip("\\").strip()
        m = _REQ_LINE.match(line)
        if not m:
            continue
        comps.append({"name": m.group("name"), "version": m.group("version")})
    # de-dupe by name (last wins)
    by_name: dict[str, dict[str, str]] = {c["name"].lower(): c for c in comps}
    return sorted(by_name.values(), key=lambda c: c["name"].lower())


def _license_for(name: str) -> str | None:
    """Best-effort SPDX-ish license from installed metadata (never invented)."""
    try:
        from importlib.metadata import metadata

        md = metadata(name)
    except Exception:
        return None
    raw = (md.get("License-Expression") or "").strip()
    if raw:
        return raw
    raw = (md.get("License") or "").strip()
    if raw and "\n" not in raw and len(raw) <= 120 and raw.upper() != "UNKNOWN":
        return raw
    for classifier in md.get_all("Classifier") or []:
        if classifier.startswith("License :: "):
            value = classifier.rsplit(" :: ", 1)[-1].strip()
            if value and value.lower() not in ("unknown", "other/proprietary license"):
                return value
    return None


def build_cyclonedx(components: list[dict[str, str]], *, include_dev: bool) -> dict:
    version = _product_version()
    commit = _git_commit()
    bom_ref = f"pkg:generic/undeletion@{version}"
    comps_out = []
    for c in components:
        purl = f"pkg:pypi/{c['name']}@{c['version']}"
        item = {
            "type": "library",
            "name": c["name"],
            "version": c["version"],
            "bom-ref": purl,
            "purl": purl,
        }
        lic = _license_for(c["name"])
        if lic:
            item["licenses"] = [{"license": {"name": lic}}]
        comps_out.append(item)
    doc = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": f"urn:uuid:{hashlib.sha256((version + commit).encode()).hexdigest()[:32]}",
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "tools": {
                "components": [
                    {
                        "type": "application",
                        "name": "undeletion-generate_sbom",
                        "version": version,
                    }
                ]
            },
            "component": {
                "type": "application",
                "name": "undeletion",
                "version": version,
                "bom-ref": bom_ref,
                "description": "Evidence-guided reconstruction engine (local-first decision pipeline)",
                "properties": [
                    {"name": "undeletion:git_commit", "value": commit},
                    {"name": "undeletion:include_dev", "value": str(include_dev).lower()},
                    {"name": "undeletion:release_label", "value": f"v{version}"},
                ],
            },
        },
        "components": comps_out,
    }
    return doc


def write_spdx_stub(components: list[dict[str, str]], out: Path, version: str) -> None:
    """Minimal SPDX 2.3 JSON document (package list only)."""
    pkgs = [
        {
            "SPDXID": "SPDXRef-Package-undeletion",
            "name": "undeletion",
            "downloadLocation": "NOASSERTION",
            "filesAnalyzed": False,
            "versionInfo": version,
        }
    ]
    for i, c in enumerate(components):
        lic = _license_for(c["name"])
        pkgs.append(
            {
                "SPDXID": f"SPDXRef-Package-{i}-{c['name']}",
                "name": c["name"],
                "downloadLocation": "NOASSERTION",
                "filesAnalyzed": False,
                "versionInfo": c["version"],
                "licenseConcluded": "NOASSERTION",
                "licenseDeclared": lic or "NOASSERTION",
            }
        )
    doc = {
        "spdxVersion": "SPDX-2.3",
        "dataLicense": "CC0-1.0",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": f"undeletion-{version}",
        "documentNamespace": f"https://undeletion.local/spdx/{version}",
        "creationInfo": {
            "created": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "creators": ["Tool: undeletion-generate_sbom"],
        },
        "packages": pkgs,
    }
    out.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate SBOM from lockfiles")
    parser.add_argument("--include-dev", action="store_true")
    parser.add_argument("--out-dir", type=Path, default=SBOM_DIR)
    args = parser.parse_args()

    runtime = parse_lock(ROOT / "requirements.lock")
    comps = list(runtime)
    if args.include_dev:
        # merge dev without dropping runtime
        seen = {c["name"].lower() for c in comps}
        for c in parse_lock(ROOT / "requirements-dev.lock"):
            if c["name"].lower() not in seen:
                comps.append(c)
                seen.add(c["name"].lower())
        comps = sorted(comps, key=lambda c: c["name"].lower())

    if not comps:
        print("No components parsed from lockfiles", file=sys.stderr)
        return 2

    args.out_dir.mkdir(parents=True, exist_ok=True)
    cdx = build_cyclonedx(comps, include_dev=args.include_dev)
    cdx_path = args.out_dir / "cyclonedx.json"
    cdx_path.write_text(json.dumps(cdx, indent=2) + "\n", encoding="utf-8")
    write_spdx_stub(comps, args.out_dir / "spdx.json", _product_version())

    meta = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "product_version": _product_version(),
        "git_commit": _git_commit(),
        "component_count": len(comps),
        "include_dev": args.include_dev,
        "sources": ["requirements.lock"]
        + (["requirements-dev.lock"] if args.include_dev else []),
        "artifacts": ["cyclonedx.json", "spdx.json"],
    }
    (args.out_dir / "sbom_meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(f"Wrote {cdx_path} ({len(comps)} components)")
    print(f"Wrote {args.out_dir / 'spdx.json'}")
    print(f"Wrote {args.out_dir / 'sbom_meta.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

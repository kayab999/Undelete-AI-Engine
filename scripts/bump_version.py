#!/usr/bin/env python3
"""
Bump version references atomically to avoid UND-Q03 drift.

Updates:
- src/version.py (__version__, __release_name__, __release_label__)
- HANDOVER.md (freeze status, maturity, version module, next ship)
- README.md (current candidate)
- docs/release/RELEASE_NOTES_*.md (if present, not required)
- sbom/ will be regenerated via generate_sbom.py (run separately)

Usage:
  python3 scripts/bump_version.py 0.1.0-rc5
  python3 scripts/bump_version.py 1.0.0
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

def update_version_py(new_version: str):
    p = ROOT / "src/version.py"
    text = p.read_text(encoding="utf-8")
    # Derive release name/label
    # e.g., 0.1.0-rc5 -> RC5, v0.1.0-rc5
    m = re.match(r"(\d+\.\d+\.\d+)(?:-rc(\d+))?", new_version)
    if m and m.group(2):
        release_name = f"RC{m.group(2)}"
    elif new_version == "1.0.0":
        release_name = "GA"
    else:
        release_name = new_version
    release_label = f"v{new_version}"
    text = re.sub(r'__version__ = ".*?"', f'__version__ = "{new_version}"', text)
    text = re.sub(r'__release_name__ = ".*?"', f'__release_name__ = "{release_name}"', text)
    text = re.sub(r'__release_label__ = ".*?"', f'__release_label__ = "{release_label}"', text)
    p.write_text(text, encoding="utf-8")
    print(f"Updated {p} to {new_version} / {release_name} / {release_label}")

def update_handover(new_version: str):
    p = ROOT / "HANDOVER.md"
    if not p.is_file():
        return
    text = p.read_text(encoding="utf-8")
    # Replace freeze status line and maturity/version module
    # This is best-effort: replace any v0.1.0-rc* with new_version
    # Keep tag info but update version references
    text = re.sub(r"v0\.1\.0-rc\d+", f"v{new_version}", text)
    text = re.sub(r"0\.1\.0-rc\d+", new_version, text)
    p.write_text(text, encoding="utf-8")
    print(f"Updated {p}")

def update_readme(new_version: str):
    p = ROOT / "README.md"
    if not p.is_file():
        return
    text = p.read_text(encoding="utf-8")
    text = re.sub(r"v0\.1\.0-rc\d+", f"v{new_version}", text)
    text = re.sub(r"0\.1\.0-rc\d+", new_version, text)
    p.write_text(text, encoding="utf-8")
    print(f"Updated {p}")

def main():
    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <new_version>  e.g., 0.1.0-rc5 or 1.0.0", file=sys.stderr)
        return 2
    new_version = sys.argv[1].strip().lstrip("v")
    if not re.match(r"^\d+\.\d+\.\d+(-rc\d+)?$", new_version):
        print(f"Invalid version: {new_version}", file=sys.stderr)
        return 2
    update_version_py(new_version)
    update_handover(new_version)
    update_readme(new_version)
    print("Done. Regenerate SBOM: python3 scripts/generate_sbom.py")
    print("Then verify: python3 scripts/verify_release.py")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())

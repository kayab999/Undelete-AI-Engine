#!/usr/bin/env python3
"""
RC2 packaging / release verification (local or CI).

Checks:
  - version module
  - lockfiles + SBOM presence
  - ruff, bandit
  - pytest (core, no destructive by default)
  - CLI smoke
  - MCP fail-closed under release env (import-level policy)
  - release docs present

Does NOT install PhotoRec, GGUF, or PyInstaller artifacts.
Does NOT require network beyond what pytest needs.

Usage:
  python3 scripts/verify_release.py
  python3 scripts/verify_release.py --skip-tests
  python3 scripts/verify_release.py --quick
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _run(cmd: list[str], *, env: dict | None = None, timeout: int = 600) -> subprocess.CompletedProcess:
    e = os.environ.copy()
    e["PYTHONPATH"] = str(ROOT) + os.pathsep + e.get("PYTHONPATH", "")
    e.setdefault("QT_QPA_PLATFORM", "offscreen")
    if env:
        e.update(env)
    return subprocess.run(
        cmd,
        cwd=ROOT,
        env=e,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def check(name: str, ok: bool, detail: str = "") -> bool:
    status = "PASS" if ok else "FAIL"
    print(f"[{status}] {name}" + (f" — {detail}" if detail else ""))
    return ok


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Undeletion RC release readiness")
    parser.add_argument("--skip-tests", action="store_true")
    parser.add_argument("--quick", action="store_true", help="Skip pytest + bandit")
    parser.add_argument("--with-destructive", action="store_true")
    args = parser.parse_args()

    results: list[bool] = []

    # --- version ---
    sys.path.insert(0, str(ROOT))
    from src.version import __version__, __release_label__

    results.append(check("version is declared", bool(__version__) and __version__ != "0.0.0", __version__))
    results.append(
        check(
            "release label matches version",
            __release_label__ == f"v{__version__}",
            f"{__release_label__} vs v{__version__}",
        )
    )

    # --- artifacts ---
    for path in (
        "requirements.lock",
        "requirements-dev.lock",
        "bandit.yaml",
        f"docs/release/RELEASE_NOTES_{__release_label__}.md",
        "docs/release/DEPLOY_CHECKLIST.md",
        "docs/release/KNOWN_LIMITATIONS.md",
        "sbom/cyclonedx.json",
        "sbom/spdx.json",
    ):
        p = ROOT / path
        results.append(check(f"artifact {path}", p.is_file()))

    # --- SBOM sanity ---
    cdx_path = ROOT / "sbom" / "cyclonedx.json"
    if cdx_path.is_file():
        cdx = json.loads(cdx_path.read_text(encoding="utf-8"))
        results.append(check("SBOM bomFormat", cdx.get("bomFormat") == "CycloneDX"))
        results.append(check("SBOM has components", len(cdx.get("components") or []) > 0))
        meta_ver = (cdx.get("metadata") or {}).get("component", {}).get("version")
        results.append(check("SBOM product version", meta_ver == __version__, str(meta_ver)))

    # --- ruff ---
    r = _run([sys.executable, "-m", "ruff", "check", "src/", "tests/"])
    results.append(check("ruff", r.returncode == 0, (r.stdout or r.stderr)[-200:]))

    if not args.quick:
        # --- bandit ---
        r = _run([sys.executable, "-m", "bandit", "-c", "bandit.yaml", "-r", "src/", "-ll"])
        results.append(check("bandit medium+", r.returncode == 0, (r.stdout or r.stderr)[-300:]))

        if not args.skip_tests:
            cmd = [sys.executable, "-m", "pytest", "tests/", "-q", "--tb=line"]
            if not args.with_destructive:
                cmd.extend(["--ignore=tests/destructive"])
            r = _run(cmd, timeout=900)
            results.append(
                check(
                    "pytest",
                    r.returncode == 0,
                    (r.stdout or "")[-400:] or (r.stderr or "")[-200:],
                )
            )

    # --- CLI smoke ---
    r = _run([sys.executable, "src/cli.py", "--help"])
    results.append(check("CLI --help", r.returncode == 0))

    # --- MCP policy under release ---
    r = _run(
        [
            sys.executable,
            "-c",
            "import os; os.environ['UNDELETE_RELEASE']='1'; "
            "os.environ.pop('UNDELETE_MCP_REQUIRE_TOKEN', None); "
            "import importlib; import src.config as c; importlib.reload(c); "
            "assert c.MCP_REQUIRE_TOKEN is True, c.MCP_REQUIRE_TOKEN; print('ok')",
        ]
    )
    results.append(check("MCP fail-closed under UNDELETE_RELEASE=1", r.returncode == 0, r.stdout.strip()))

    # --- lock module version ---
    from src.utils.output_lock import LockMetadata

    results.append(
        check(
            "LockMetadata uses product version",
            LockMetadata(1, "t", "now").version == __version__,
            LockMetadata(1, "t", "now").version,
        )
    )

    failed = sum(1 for x in results if not x)
    total = len(results)
    print(f"\n{total - failed}/{total} checks passed")
    if failed:
        print("Release verification FAILED", file=sys.stderr)
        return 1
    print(f"Release verification OK — {__release_label__}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

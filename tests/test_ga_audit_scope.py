"""Partial gate runs must never be emitted or reported as full GA evidence."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_scoped_gate_run_does_not_claim_ga_ready():
    proc = subprocess.run(
        [
            sys.executable,
            "scripts/audit_ga_readiness.py",
            "--gate",
            "G8",
            "--no-verify-closed",
            "--no-emit",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "SCOPED_RUN=gate:G8" in proc.stdout
    assert "SCOPE_GREEN=true" in proc.stdout
    assert "GA_READY=true" not in proc.stdout
    assert "Evidence:" not in proc.stdout

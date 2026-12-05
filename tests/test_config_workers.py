"""Config must not crash when the platform cannot report a CPU count."""

from __future__ import annotations

import os
import subprocess
import sys

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _read_num_workers(env_overrides: dict[str, str]) -> str:
    code = (
        "import os\n"
        "os.cpu_count = lambda: None\n"
        "import src.config as config\n"
        "print(config.NUM_WORKERS)\n"
    )
    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT)}
    env.pop("UNDELETE_NUM_WORKERS", None)
    env.update(env_overrides)
    return subprocess.check_output(
        [sys.executable, "-c", code],
        cwd=REPO_ROOT,
        env=env,
        text=True,
    ).strip()


def test_num_workers_falls_back_when_cpu_count_is_none():
    assert _read_num_workers({}) == "1"


def test_num_workers_env_override_wins():
    assert _read_num_workers({"UNDELETE_NUM_WORKERS": "4"}) == "4"

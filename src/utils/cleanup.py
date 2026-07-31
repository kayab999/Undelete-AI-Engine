"""
Scratch cleanup — only ephemeral directories under an output root.

Never touches triage buckets (healthy/corrupted/...), manifests, audits, or .fragments
unless those paths are explicitly named as scratch roots.
"""

import shutil
import time
from pathlib import Path

from src.utils.logger import logger

# Only these names under an output root are eligible for age-based deletion.
SCRATCH_DIR_NAMES = frozenset({".scratch", ".tmp"})


def cleanup_scratch_directory(directory: str, max_age_seconds: int = 3600) -> int:
    """
    Remove stale items only inside ``directory/.scratch`` and ``directory/.tmp``.

    If ``directory`` itself is named ``.scratch`` or ``.tmp``, clean that directory
    directly. Never walks or deletes sibling recovery artifacts.

    Returns:
        Number of top-level items removed.
    """
    dir_path = Path(directory)
    if not dir_path.exists():
        return 0

    targets: list[Path] = []
    if dir_path.name in SCRATCH_DIR_NAMES:
        targets.append(dir_path)
    else:
        for name in sorted(SCRATCH_DIR_NAMES):
            candidate = dir_path / name
            if candidate.is_dir():
                targets.append(candidate)

    if not targets:
        logger.debug(
            "Scratch cleanup: no %s under %s — nothing to clean",
            sorted(SCRATCH_DIR_NAMES),
            directory,
        )
        return 0

    now = time.time()
    removed = 0
    for root in targets:
        logger.info("Starting scratch cleanup of: %s (max_age=%ss)", root, max_age_seconds)
        for item in root.iterdir():
            try:
                mtime = item.stat().st_mtime
                if now - mtime <= max_age_seconds:
                    continue
                if item.is_file() or item.is_symlink():
                    item.unlink(missing_ok=True)
                elif item.is_dir():
                    shutil.rmtree(item)
                else:
                    continue
                logger.warning("Removed stale scratch item: %s", item)
                removed += 1
            except OSError as e:
                logger.error("Failed to remove scratch item %s: %s", item, e)

    logger.info("Scratch cleanup finished. Removed %s item(s).", removed)
    return removed

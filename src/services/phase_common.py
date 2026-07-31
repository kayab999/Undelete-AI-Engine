"""Shared constants and helpers for phase services (lock nesting, artifact names)."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from src.utils.output_lock import holding_output_lock

MANIFEST_FILENAME = "corruption_manifest.json"
RECOVER_RESPONSE_FILENAME = "recover_response.json"

# Block label → logical type (must stay aligned with CNN/heuristic labels)
CLASS_MAP = {1: "jpeg", 2: "png", 3: "text", 4: "zip", 5: "docx", 6: "mp4"}


@contextmanager
def optional_output_lock(
    output_dir: str,
    operation: str,
    lock_held: bool,
) -> Iterator[None]:
    """Acquire unified output lock unless the caller already holds it (nested phases)."""
    if lock_held:
        yield
        return
    with holding_output_lock(output_dir, operation):
        yield

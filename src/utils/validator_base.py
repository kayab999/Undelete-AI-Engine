"""Base validator type — no registry dependency (breaks validators↔registry cycle)."""

from __future__ import annotations

import os

import magic

# libmagic only needs a header; never hand it an unbounded recovered blob.
_MAGIC_PROBE_BYTES = int(os.getenv("UNDELETE_MAGIC_PROBE_BYTES", str(1024 * 1024)))


class FileValidator:
    """Base class for format-specific validation."""

    def __init__(self, target_mime: str | None = None):
        self.target_mime = target_mime
        self.magic_checker = magic.Magic(mime=True)

    def validate_magic(self, data: bytes) -> float:
        """Fast magic-byte check."""
        if not data or not self.target_mime:
            return 0.0
        try:
            detected = self.magic_checker.from_buffer(data[:_MAGIC_PROBE_BYTES])
            return 0.5 if self.target_mime in detected else 0.0
        except Exception:
            return 0.0

    def validate(self, data: bytes) -> float:
        """Returns a score from 0.0 to 1.0 (1.0 = perfect match to spec)."""
        return 0.0

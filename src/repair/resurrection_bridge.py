"""Layer 1: offset-aware GGUF patch synthesis for header/marker repair."""

from __future__ import annotations

import re
from typing import Optional

from src.services.bridge import ModelBackend, RepairBridge
from src.utils.validators import get_validator
from src.utils.logger import logger


class ResurrectionBridge:
    """Apply GGUF-generated patches at specific offsets with validator gating."""

    def __init__(self, backend: ModelBackend, max_patch_size: int = 512):
        self.repair_bridge = RepairBridge(backend, max_header_size=max_patch_size)
        self.max_patch_size = max_patch_size
        self.hex_pattern = re.compile(r"^[0-9a-fA-F]+$")

    def synthesize_patch(
        self,
        file_type: str,
        data: bytes,
        offset: int = 0,
        pre_bytes: int = 256,
        post_bytes: int = 64,
        damage_hints: Optional[list[str]] = None,
    ) -> str:
        """Request a hex patch from the local model for the damaged region."""
        pre = data[offset : offset + pre_bytes]
        post = data[offset + len(pre) : offset + len(pre) + post_bytes]
        hints = ", ".join(damage_hints or [])
        fragment_hex = pre.hex()
        prompt_context = f"offset={offset}, hints=[{hints}], post_hex={post.hex()[:128]}"
        logger.debug(f"GGUF patch request for {file_type}: {prompt_context}")
        return self.repair_bridge.repair_header(fragment_hex, file_type)

    def apply_patch(self, data: bytes, offset: int, patch_hex: str, patch_len: int) -> bytes | None:
        """
        Splice patch at offset, replacing exactly patch_len original bytes.

        If the model returns a different length hex blob, clamp/pad to patch_len
        so file layout length is preserved (validator still gates acceptance).
        """
        if not patch_hex or not self.hex_pattern.match(patch_hex):
            return None
        if offset < 0 or offset > len(data):
            return None
        if patch_len < 0:
            return None
        try:
            patch_bytes = bytes.fromhex(patch_hex)
        except ValueError:
            return None
        if len(patch_bytes) > self.max_patch_size:
            patch_bytes = patch_bytes[: self.max_patch_size]
            logger.debug("GGUF patch clamped to max_patch_size=%d", self.max_patch_size)

        # Normalize to declared region length to avoid silent file-size drift
        if len(patch_bytes) > patch_len:
            logger.debug(
                "GGUF patch longer than region (%d > %d); truncating",
                len(patch_bytes),
                patch_len,
            )
            patch_bytes = patch_bytes[:patch_len]
        elif len(patch_bytes) < patch_len:
            # Prefer original bytes as tail fill rather than inventing zeros blindly
            # when the model under-produces relative to the damaged region.
            end = min(offset + patch_len, len(data))
            original_region = data[offset:end]
            fill = original_region[len(patch_bytes) :] if len(original_region) > len(patch_bytes) else b""
            if len(patch_bytes) + len(fill) < patch_len:
                fill = fill + b"\x00" * (patch_len - len(patch_bytes) - len(fill))
            patch_bytes = patch_bytes + fill[: patch_len - len(patch_bytes)]
            logger.debug("GGUF patch shorter than region; padded to %d bytes", patch_len)

        end = offset + patch_len
        if end > len(data):
            # Allow short extension only at EOF header rebuild
            return data[:offset] + patch_bytes
        return data[:offset] + patch_bytes + data[end:]

    def resurrect_at_offset(
        self,
        data: bytes,
        file_type: str,
        offset: int = 0,
        patch_len: int = 16,
        damage_hints: Optional[list[str]] = None,
        min_score: float = 0.3,
    ) -> tuple[bytes, float, str] | None:
        """
        Attempt GGUF patch at offset. Returns (patched_data, score, message) or None.
        Rejects patches that decrease validation score or stay below min_score.
        """
        validator = get_validator(file_type)
        original_score = validator.validate(data) if validator else 0.0

        patch_hex = self.synthesize_patch(file_type, data, offset, damage_hints=damage_hints)
        if not patch_hex:
            return None

        patched = self.apply_patch(data, offset, patch_hex, patch_len)
        if patched is None:
            return None

        new_score = validator.validate(patched) if validator else 0.5
        if new_score < min_score or new_score <= original_score:
            logger.warning(
                f"GGUF patch rejected for {file_type}: score {original_score:.2f} -> {new_score:.2f}"
            )
            return None

        return patched, new_score, f"GGUF patch at offset {offset} (score {original_score:.2f} -> {new_score:.2f})"
"""Format-specific validators. Prefer ``get_validator`` from this module (public API)."""

from __future__ import annotations

import io
import zipfile

from PIL import Image

from src.utils.logger import logger
from src.utils.validator_base import FileValidator

# Re-export base for historical imports: ``from src.utils.validators import FileValidator``
__all__ = [
    "FileValidator",
    "ZIPValidator",
    "DOCXValidator",
    "JPEGValidator",
    "PNGValidator",
    "TextValidator",
    "MP4Validator",
    "get_validator",
]


class ZIPValidator(FileValidator):
    def __init__(self):
        super().__init__("application/zip")

    def validate(self, data: bytes) -> float:
        if len(data) < 100:
            return 0.0

        score = self.validate_magic(data)

        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                if zf.testzip() is None:
                    score += 0.5
                else:
                    score += 0.2
        except Exception as e:
            logger.debug(f"Validation error: {e}")
        return score


class DOCXValidator(FileValidator):
    def __init__(self):
        super().__init__(
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        )

    def validate(self, data: bytes) -> float:
        if not data.startswith(b"PK\x03\x04"):
            return 0.0

        score = self.validate_magic(data)
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                if zf.testzip() is None:
                    score += 0.2
                namelist = zf.namelist()
                if "[Content_Types].xml" in namelist and "word/document.xml" in namelist:
                    score += 0.3
        except Exception as e:
            logger.debug(f"Validation error: {e}")
        return score


class JPEGValidator(FileValidator):
    def __init__(self):
        super().__init__("image/jpeg")

    def validate(self, data: bytes) -> float:
        if len(data) < 100:
            return 0.0

        score = self.validate_magic(data)
        try:
            img = Image.open(io.BytesIO(data))
            img.verify()
            score += 0.5
        except Exception as e:
            logger.debug(f"Validation error: {e}")
        return score


class PNGValidator(FileValidator):
    def __init__(self):
        super().__init__("image/png")

    def validate(self, data: bytes) -> float:
        if len(data) < 100:
            return 0.0

        score = self.validate_magic(data)
        try:
            img = Image.open(io.BytesIO(data))
            img.verify()
            score += 0.5
        except Exception as e:
            logger.debug(f"Validation error: {e}")
        return score


class TextValidator(FileValidator):
    def __init__(self):
        super().__init__("text/plain")

    def validate(self, data: bytes) -> float:
        if not data:
            return 0.0

        score = self.validate_magic(data)
        try:
            text = data.decode("utf-8")
            printable = sum(1 for c in text if c.isprintable() or c.isspace())
            score += (printable / len(text)) * 0.5
        except Exception as e:
            logger.debug(f"Text validation error: {e}")
        return score


class MP4Validator(FileValidator):
    def __init__(self):
        super().__init__("video/mp4")

    def validate(self, data: bytes) -> float:
        if len(data) < 100:
            return 0.0

        score = self.validate_magic(data)
        if b"moov" in data:
            score += 0.25
        if b"mdat" in data:
            score += 0.25
        return score


def get_validator(file_type: str) -> FileValidator:
    """Public lookup; registry is constructed lazily (no import cycle)."""
    from src.utils.validator_registry import get_validator as _get

    return _get(file_type)

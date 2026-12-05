"""Format-specific validators. Prefer ``get_validator`` from this module (public API)."""

from __future__ import annotations

import io
import os
import zipfile

from PIL import Image

from src.utils.logger import logger
from src.utils.validator_base import FileValidator

# Bounds for adversary-controlled input. A recovered fragment can be a
# decompression bomb or a zip bomb; validators must reject before decoding.
_MAX_IMAGE_PIXELS = int(os.getenv("UNDELETE_MAX_IMAGE_PIXELS", "64000000"))
_MAX_ZIP_UNCOMPRESSED_MB = int(os.getenv("UNDELETE_MAX_ZIP_UNCOMPRESSED_MB", "4096"))
_MAX_ZIP_UNCOMPRESSED_BYTES = _MAX_ZIP_UNCOMPRESSED_MB * 1024 * 1024
_MAX_ZIP_RATIO = float(os.getenv("UNDELETE_MAX_ZIP_RATIO", "200"))
_MAX_ZIP_ENTRIES = int(os.getenv("UNDELETE_MAX_ZIP_ENTRIES", "100000"))

# Pillow's own guard: warn above this, raise DecompressionBombError above 2x.
Image.MAX_IMAGE_PIXELS = _MAX_IMAGE_PIXELS


def _open_bounded_image(data: bytes) -> Image.Image:
    """Open an image header-only and reject absurd dimensions before decode."""
    img = Image.open(io.BytesIO(data))
    width, height = img.size
    if width * height > _MAX_IMAGE_PIXELS:
        raise ValueError(
            f"image dimensions {width}x{height} exceed the {_MAX_IMAGE_PIXELS}-pixel limit"
        )
    return img


def _zip_within_limits(zf: zipfile.ZipFile) -> bool:
    """Check declared expansion before ``testzip`` decompresses anything."""
    infos = zf.infolist()
    if len(infos) > _MAX_ZIP_ENTRIES:
        logger.warning(
            "ZIP validation: %d entries exceeds limit %d", len(infos), _MAX_ZIP_ENTRIES
        )
        return False

    total_uncompressed = 0
    total_compressed = 0
    for info in infos:
        if info.flag_bits & 0x1:
            logger.warning("ZIP validation: encrypted entry rejected")
            return False
        total_uncompressed += info.file_size
        total_compressed += info.compress_size
        if total_uncompressed > _MAX_ZIP_UNCOMPRESSED_BYTES:
            logger.warning(
                "ZIP validation: declared size exceeds %d MB", _MAX_ZIP_UNCOMPRESSED_MB
            )
            return False

    if total_compressed and total_uncompressed / total_compressed > _MAX_ZIP_RATIO:
        logger.warning(
            "ZIP validation: compression ratio %.1f exceeds limit %.1f",
            total_uncompressed / total_compressed,
            _MAX_ZIP_RATIO,
        )
        return False
    return True


def _zip_entries_within_limits(zf: zipfile.ZipFile) -> bool | None:
    """Read entries with a hard cap so a lying header cannot expand past it.

    Returns True when every entry was read within the cap, False when the
    actual decompressed data exceeds it, and None when an entry is corrupt.
    Reading to EOF also verifies each entry's CRC.
    """
    total = 0
    try:
        for info in zf.infolist():
            with zf.open(info) as member:
                while chunk := member.read(1024 * 1024):
                    total += len(chunk)
                    if total > _MAX_ZIP_UNCOMPRESSED_BYTES:
                        logger.warning(
                            "ZIP validation: actual data exceeds %d MB",
                            _MAX_ZIP_UNCOMPRESSED_MB,
                        )
                        return False
    except (zipfile.BadZipFile, RuntimeError, OSError) as e:
        logger.debug(f"ZIP entry read failed: {e}")
        return None
    return True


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
                if not _zip_within_limits(zf):
                    return 0.0
                entries_ok = _zip_entries_within_limits(zf)
                if entries_ok is False:
                    return 0.0
                score += 0.5 if entries_ok else 0.2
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
                if not _zip_within_limits(zf):
                    return 0.0
                entries_ok = _zip_entries_within_limits(zf)
                if entries_ok is False:
                    return 0.0
                if entries_ok:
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
            img = _open_bounded_image(data)
            img.verify()
            score += 0.5
        except (Image.DecompressionBombError, ValueError) as e:
            logger.warning(f"Image validation rejected: {e}")
            return 0.0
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
            img = _open_bounded_image(data)
            img.verify()
            score += 0.5
        except (Image.DecompressionBombError, ValueError) as e:
            logger.warning(f"Image validation rejected: {e}")
            return 0.0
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

"""JPEG header rule repair."""

JPEG_SOI = b"\xff\xd8\xff"


def repair_jpeg(data: bytes) -> tuple[bytes, str] | None:
    if len(data) < 3:
        return JPEG_SOI + b"\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00" + data, "Prepended JPEG SOI + minimal JFIF APP0"

    if data[:3] == JPEG_SOI:
        return None

    # Replace corrupted header prefix with valid SOI
    patched = JPEG_SOI + data[3:]
    return patched, "Replaced corrupt JPEG SOI marker at offset 0"
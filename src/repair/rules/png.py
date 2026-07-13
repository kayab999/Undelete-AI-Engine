"""PNG signature rule repair."""

PNG_SIG = b"\x89PNG\r\n\x1a\n"


def repair_png(data: bytes) -> tuple[bytes, str] | None:
    if len(data) < 8:
        return PNG_SIG + data, "Prepended PNG signature"

    if data[:8] == PNG_SIG:
        return None

    patched = PNG_SIG + data[8:]
    return patched, "Replaced corrupt PNG signature at offset 0"
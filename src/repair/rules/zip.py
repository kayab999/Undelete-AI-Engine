"""ZIP local file header rule repair."""

ZIP_LFH = b"PK\x03\x04"


def repair_zip(data: bytes) -> tuple[bytes, str] | None:
    if len(data) < 4:
        return ZIP_LFH + b"\x14\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00" + data, "Prepended minimal ZIP LFH"

    if data[:4] == ZIP_LFH:
        return None

    patched = ZIP_LFH + data[4:]
    return patched, "Replaced corrupt ZIP PK header at offset 0"
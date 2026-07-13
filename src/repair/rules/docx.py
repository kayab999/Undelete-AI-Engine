"""DOCX (OOXML ZIP container) rule repair — same PK header as ZIP."""

from src.repair.rules.zip import repair_zip


def repair_docx(data: bytes) -> tuple[bytes, str] | None:
    result = repair_zip(data)
    if result:
        patched, _ = result
        return patched, "Replaced corrupt DOCX/ZIP container header at offset 0"
    return None
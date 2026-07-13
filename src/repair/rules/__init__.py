"""Format-specific rule-based repair (Layer 0)."""

from src.repair.rules.jpeg import repair_jpeg
from src.repair.rules.png import repair_png
from src.repair.rules.zip import repair_zip
from src.repair.rules.docx import repair_docx
from src.repair.rules.text import repair_text

RULE_REPAIRERS = {
    "jpeg": repair_jpeg,
    "png": repair_png,
    "zip": repair_zip,
    "docx": repair_docx,
    "text": repair_text,
}


def apply_rule_repair(file_type: str, data: bytes) -> tuple[bytes, str] | None:
    """Apply deterministic rule repair. Returns (patched_data, description) or None."""
    repairer = RULE_REPAIRERS.get(file_type)
    if not repairer:
        return None
    return repairer(data)
"""Plain-text rule repair: strip leading null/garbage prefix."""

from src.utils.heuristic_classifier import content_sample, is_text_like, strip_leading_nulls


def repair_text(data: bytes) -> tuple[bytes, str] | None:
    if not data:
        return None

    stripped = strip_leading_nulls(data)
    if stripped == data:
        return None
    if not is_text_like(data, min_printable=0.70):
        return None

    core = content_sample(data)
    removed = len(data) - len(core)
    return core, f"Stripped {removed} leading/trailing padding byte(s) from text"
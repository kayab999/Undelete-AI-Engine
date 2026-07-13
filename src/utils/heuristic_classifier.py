"""Fast magic-byte and ASCII heuristics to refine CNN block labels."""

from __future__ import annotations

LABEL_JPEG = 1
LABEL_PNG = 2
LABEL_TEXT = 3
LABEL_ZIP = 4
LABEL_DOCX = 5
LABEL_MP4 = 6

LABEL_TO_TYPE = {
    LABEL_JPEG: "jpeg",
    LABEL_PNG: "png",
    LABEL_TEXT: "text",
    LABEL_ZIP: "zip",
    LABEL_DOCX: "docx",
    LABEL_MP4: "mp4",
}

TYPE_TO_LABEL = {v: k for k, v in LABEL_TO_TYPE.items()}

_TEXT_MIN_LEN = 8
_TEXT_PRINTABLE_MIN = 0.75


def strip_leading_nulls(data: bytes) -> bytes:
    idx = 0
    while idx < len(data) and data[idx] == 0:
        idx += 1
    return data[idx:]


def strip_trailing_nulls(data: bytes) -> bytes:
    idx = len(data)
    while idx > 0 and data[idx - 1] == 0:
        idx -= 1
    return data[:idx]


def content_sample(block: bytes) -> bytes:
    """Non-padding core of a disk block (trim leading/trailing nulls)."""
    return strip_trailing_nulls(strip_leading_nulls(block))


def printable_ratio(data: bytes) -> float:
    if not data:
        return 0.0
    printable = sum(1 for b in data if 32 <= b <= 126 or b in (9, 10, 13))
    return printable / len(data)


def magic_label(block: bytes) -> int | None:
    """Return a class label when magic bytes are unambiguous."""
    sample = strip_leading_nulls(block)
    if len(sample) < 4:
        return None

    if sample.startswith(b"\xff\xd8\xff"):
        return LABEL_JPEG
    if sample.startswith(b"\x89PNG\r\n\x1a\n"):
        return LABEL_PNG
    if sample.startswith(b"PK\x03\x04"):
        if b"word/" in sample[:512]:
            return LABEL_DOCX
        return LABEL_ZIP
    if len(sample) >= 8 and sample[4:8] == b"ftyp":
        return LABEL_MP4
    return None


def is_text_like(block: bytes, min_printable: float = _TEXT_PRINTABLE_MIN) -> bool:
    """True when block content is predominantly printable ASCII."""
    sample = content_sample(block)
    if len(sample) < _TEXT_MIN_LEN:
        return False
    if magic_label(sample) is not None:
        return False
    try:
        sample.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return printable_ratio(sample) >= min_printable


def refine_label(block: bytes, cnn_label: int) -> int:
    """Prefer magic/text heuristics over CNN when signals are strong."""
    for probe in (block, content_sample(block)):
        label = magic_label(probe)
        if label is not None:
            return label
    if is_text_like(block):
        return LABEL_TEXT
    if cnn_label in LABEL_TO_TYPE:
        return cnn_label
    return 0


def detect_label(block: bytes) -> int:
    """Classify a block without CNN (degraded / triage-only mode)."""
    return refine_label(block, cnn_label=0)


def infer_file_type(data: bytes) -> str | None:
    """Infer file type from assembled bytes (post-reassembly scoring)."""
    for probe in (data, content_sample(data)):
        label = magic_label(probe)
        if label is not None:
            return LABEL_TO_TYPE[label]
    if is_text_like(data):
        return "text"
    return None
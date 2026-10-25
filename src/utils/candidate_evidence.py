"""
Minimum-evidence gates for recovered candidates.

Philosophy: do not write recovered files without enough format/body evidence.
Rejecting weak junk is stop-correctness, not metric gaming.

Each decision returns a structured reason for audit / false-file forensics.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.utils.heuristic_classifier import content_sample, printable_ratio


@dataclass(frozen=True)
class EvidenceDecision:
    write: bool
    reason: str
    suspected_stage: str
    junk_like: bool
    format_hint: str


def _nonzero_ratio(data: bytes) -> float:
    if not data:
        return 0.0
    return sum(1 for b in data if b != 0) / len(data)


def assess_candidate(data: bytes, class_name: str) -> EvidenceDecision:
    """
    Decide whether assembled ``data`` should be written as a recovered file.

    Input: assembled candidate bytes + pipeline type label.
    Output: EvidenceDecision (write/reason/stage).
    """
    fmt = (class_name or "unknown").lower()
    if not data:
        return EvidenceDecision(False, "empty_payload", "reassemble", True, fmt)

    sample = content_sample(data)
    if not sample:
        return EvidenceDecision(False, "null_only_payload", "reassemble", True, fmt)

    if fmt == "jpeg":
        return _assess_jpeg(data, sample)
    if fmt == "png":
        return _assess_png(data, sample)
    if fmt in ("zip", "docx"):
        return _assess_zip(data, sample, fmt)
    if fmt == "text":
        return _assess_text(data, sample)
    if fmt == "mp4":
        return _assess_mp4(data, sample)
    return _assess_generic(data, sample, fmt)


def _assess_jpeg(data: bytes, sample: bytes) -> EvidenceDecision:
    if not sample.startswith(b"\xff\xd8\xff"):
        # Mis-bucketed; still require non-trivial body
        if len(sample) < 32 or _nonzero_ratio(sample) < 0.15:
            return EvidenceDecision(False, "jpeg_label_without_soi_or_body", "classify", True, "jpeg")
        return EvidenceDecision(True, "jpeg_label_body_present", "triage", False, "jpeg")

    # SOI present: need Start-Of-Scan or substantial non-null body beyond marker
    has_sos = b"\xff\xda" in data
    body = sample[3:] if len(sample) > 3 else b""
    body_nonzero = _nonzero_ratio(body) if body else 0.0
    if has_sos and len(sample) >= 64:
        return EvidenceDecision(True, "jpeg_soi_and_sos", "reassemble", False, "jpeg")
    if len(sample) >= 128 and body_nonzero >= 0.25:
        return EvidenceDecision(True, "jpeg_soi_and_body", "reassemble", False, "jpeg")
    # Partial SOI bait: FFD8FF + zeros/noise without structure
    return EvidenceDecision(
        False,
        "jpeg_partial_soi_insufficient_body",
        "cluster/reassemble",
        True,
        "jpeg",
    )


def _assess_png(data: bytes, sample: bytes) -> EvidenceDecision:
    sig = b"\x89PNG\r\n\x1a\n"
    if not sample.startswith(sig):
        # A CNN/legacy label alone is not evidence. Header-wiped PNGs still
        # carry chunk structure (IHDR/IDAT/IEND); unlabeled noise does not.
        has_chunk_structure = (
            b"IHDR" in data[:128]
            or b"IDAT" in data
            or b"IEND" in data
        )
        if len(sample) >= 32 and has_chunk_structure:
            return EvidenceDecision(True, "png_chunk_body_present", "triage", False, "png")
        return EvidenceDecision(
            False,
            "png_label_without_signature_or_chunks",
            "classify",
            True,
            "png",
        )

    # Signature alone (8 bytes) + zeros is bait
    rest = sample[8:]
    has_ihdr = b"IHDR" in data[:64] or (len(data) >= 16 and data[12:16] == b"IHDR")
    if has_ihdr and len(sample) >= 33:
        return EvidenceDecision(True, "png_sig_and_ihdr", "reassemble", False, "png")
    if len(rest) >= 64 and _nonzero_ratio(rest) >= 0.2:
        return EvidenceDecision(True, "png_sig_and_body", "reassemble", False, "png")
    return EvidenceDecision(
        False,
        "png_partial_signature_insufficient_body",
        "cluster/reassemble",
        True,
        "png",
    )


def _assess_zip(data: bytes, sample: bytes, fmt: str) -> EvidenceDecision:
    if not sample.startswith(b"PK"):
        if len(sample) < 32:
            return EvidenceDecision(False, "zip_label_without_pk", "classify", True, fmt)
        return EvidenceDecision(True, "zip_label_body_present", "triage", False, fmt)

    has_eocd = b"PK\x05\x06" in data
    has_local = sample.startswith(b"PK\x03\x04")
    if has_local and (has_eocd or len(sample) >= 64):
        return EvidenceDecision(True, "zip_local_header_present", "reassemble", False, fmt)
    if has_eocd:
        return EvidenceDecision(True, "zip_eocd_present", "reassemble", False, fmt)
    if len(sample) < 32 or _nonzero_ratio(sample) < 0.15:
        return EvidenceDecision(False, "zip_pk_insufficient_structure", "reassemble", True, fmt)
    return EvidenceDecision(True, "zip_pk_partial_body", "triage", False, fmt)


def _assess_text(data: bytes, sample: bytes) -> EvidenceDecision:
    # Minimum coherent text length (not a short orphan pad)
    if len(sample) < 64:
        return EvidenceDecision(False, "text_too_short_for_file", "classify/triage", True, "text")
    if printable_ratio(sample) < 0.75:
        return EvidenceDecision(False, "text_low_printable_ratio", "classify", True, "text")
    # Highly repetitive body after a short prefix → orphan-style bait
    tail = sample[24:]
    if tail and max(tail.count(bytes([b])) for b in set(tail)) / len(tail) > 0.85:
        return EvidenceDecision(False, "text_highly_repetitive_orphan", "triage", True, "text")
    return EvidenceDecision(True, "text_printable_body", "reassemble", False, "text")


def _assess_mp4(data: bytes, sample: bytes) -> EvidenceDecision:
    if b"ftyp" not in sample[:64] and b"moov" not in data and b"mdat" not in data:
        return EvidenceDecision(False, "mp4_insufficient_boxes", "classify", True, "mp4")
    return EvidenceDecision(True, "mp4_boxes_present", "reassemble", False, "mp4")


def _assess_generic(data: bytes, sample: bytes, fmt: str) -> EvidenceDecision:
    if len(sample) < 32 or _nonzero_ratio(sample) < 0.1:
        return EvidenceDecision(False, "generic_insufficient_body", "reassemble", True, fmt)
    return EvidenceDecision(True, "generic_body_present", "reassemble", False, fmt)

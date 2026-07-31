"""Minimum-evidence gates for recovered candidates (junk decision hardening)."""

from src.utils.candidate_evidence import assess_candidate


def test_reject_partial_jpeg_soi_bait():
    data = b"\xff\xd8\xff" + b"\x00" * 509
    d = assess_candidate(data, "jpeg")
    assert d.write is False
    assert d.junk_like is True
    assert "soi" in d.reason or "insufficient" in d.reason


def test_accept_jpeg_with_sos():
    # Minimal structure: SOI + SOS marker + body
    data = b"\xff\xd8\xff\xe0" + b"\x00" * 20 + b"\xff\xda" + b"\x01" * 80
    d = assess_candidate(data, "jpeg")
    assert d.write is True


def test_reject_partial_png_signature_only():
    data = b"\x89PNG\r\n\x1a\n" + b"\x00" * 504
    d = assess_candidate(data, "png")
    assert d.write is False
    assert "png" in d.reason


def test_accept_png_with_ihdr():
    # Signature + IHDR type at standard offset-ish (simplified)
    data = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + b"\x01" * 100
    d = assess_candidate(data, "png")
    assert d.write is True


def test_reject_short_orphan_text():
    data = b"ORPHAN_NO_GT_MARKER\n" + b"x" * 40
    d = assess_candidate(data, "text")
    # either too short after sample or highly repetitive
    assert d.write is False or d.junk_like is True


def test_reject_highly_repetitive_orphan_text():
    data = b"ORPHAN_NO_GT_MARKER\n" + b"x" * 200
    d = assess_candidate(data, "text")
    assert d.write is False
    assert "orphan" in d.reason or "repetitive" in d.reason or "short" in d.reason


def test_accept_coherent_text():
    body = ("UNDELETION_MIXED_TXT_MARKER\nClean contiguous text for healthy triage baseline.\n") * 8
    d = assess_candidate(body.encode(), "text")
    assert d.write is True


def test_empty_rejected():
    d = assess_candidate(b"", "jpeg")
    assert d.write is False

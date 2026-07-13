"""Tests for block-level magic and text heuristics."""

from src.utils.heuristic_classifier import (
    detect_label,
    infer_file_type,
    is_text_like,
    magic_label,
    refine_label,
    strip_leading_nulls,
    LABEL_JPEG,
    LABEL_PNG,
    LABEL_TEXT,
    LABEL_ZIP,
)

MARKER = b"UNDELETION_E2E_AUDIT_MARKER\nThe quick brown fox.\n"


def test_strip_leading_nulls():
    assert strip_leading_nulls(b"\x00\x00hello") == b"hello"


def test_magic_label_jpeg():
    assert magic_label(b"\xff\xd8\xff\xe0" + b"\x00" * 20) == LABEL_JPEG


def test_magic_label_png():
    assert magic_label(b"\x89PNG\r\n\x1a\n" + b"\x00" * 20) == LABEL_PNG


def test_magic_label_zip():
    assert magic_label(b"PK\x03\x04" + b"\x00" * 20) == LABEL_ZIP


def test_is_text_like_with_null_prefix():
    block = b"\x00" * 8 + MARKER + b"\x00" * (512 - 8 - len(MARKER))
    assert is_text_like(block) is True


def test_refine_label_overrides_png_cnn_for_text():
    block = b"\x00" * 8 + MARKER + b"\x00" * (512 - 8 - len(MARKER))
    assert refine_label(block, cnn_label=2) == LABEL_TEXT


def test_detect_label_wiped_jpeg_header():
    block = b"\x00" * 3 + b"\xff\xd8\xff\xe0" + b"\x00" * 500
    assert detect_label(block) == LABEL_JPEG


def test_infer_file_type_on_assembled_text():
    data = b"\x00" * 12 + MARKER * 5
    assert infer_file_type(data) == "text"
"""Tests for rule-based file resurrection."""

import os
import tempfile
import shutil
from unittest.mock import MagicMock, patch

import pytest

from src.repair.rules import apply_rule_repair
from src.repair.rules.jpeg import repair_jpeg
from src.repair.rules.png import repair_png
from src.repair.rules.text import repair_text
from src.services.manager import UndeletionManager


@pytest.fixture
def tmp_dir():
    d = tempfile.mkdtemp()
    yield d
    if os.path.exists(d):
        shutil.rmtree(d)


def test_jpeg_rule_repair_fixes_soi():
    data = b"\x00" * 3 + b"rest of jpeg data" * 10
    result = repair_jpeg(data)
    assert result is not None
    patched, desc = result
    assert patched[:3] == b"\xff\xd8\xff"
    assert "SOI" in desc


def test_png_rule_repair_fixes_signature():
    data = b"\x00" * 8 + b"PNG rest" * 20
    result = repair_png(data)
    assert result is not None
    patched, _ = result
    assert patched[:8] == b"\x89PNG\r\n\x1a\n"


def test_gguf_apply_patch_normalizes_length():
    from src.repair.resurrection_bridge import ResurrectionBridge
    from src.repair.backends import ModelBackend

    class Dummy(ModelBackend):
        def complete(self, prompt: str, max_tokens: int = 128) -> str:
            return ""

    bridge = ResurrectionBridge(Dummy(), max_patch_size=64)
    data = b"ABCDEFGHIJKLMNOP" + b"\x00" * 16
    # Longer than region → truncate
    long_hex = b"\xff\xd8\xff\x00\x11\x22".hex()
    out = bridge.apply_patch(data, 0, long_hex, patch_len=3)
    assert out is not None
    assert out[:3] == b"\xff\xd8\xff"
    assert len(out) == len(data)
    # Shorter than region → pad from original
    short_hex = b"\xff\xd8".hex()
    out2 = bridge.apply_patch(data, 0, short_hex, patch_len=4)
    assert out2 is not None
    assert out2[:2] == b"\xff\xd8"
    assert len(out2) == len(data)


def test_text_rule_repair_strips_null_prefix():
    payload = b"Hello forensic recovery test\n" * 5
    data = b"\x00" * 16 + payload
    result = repair_text(data)
    assert result is not None
    patched, desc = result
    assert patched == payload
    assert "padding" in desc.lower()


def test_apply_rule_repair_unknown_type():
    assert apply_rule_repair("mp4", b"\x00" * 100) is None


def test_resurrect_file_rules_only(tmp_dir):
    corrupted = os.path.join(tmp_dir, "corrupted")
    os.makedirs(corrupted)
    path = os.path.join(corrupted, "broken.jpg")
    with open(path, "wb") as f:
        f.write(b"\x00" * 3 + b"\xff" * 200)

    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    mock_validator = MagicMock()
    mock_validator.validate.side_effect = [0.4, 0.5, 0.9]
    with patch("src.services.manager.get_validator", return_value=mock_validator):
        result = manager.resurrect_file(path, "jpeg", tmp_dir, rules_only=True, integrity_threshold=0.85)

    assert result.success is True
    assert result.output_path
    assert os.path.exists(result.output_path)
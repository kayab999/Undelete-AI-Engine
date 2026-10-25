"""Checkpoint resume must be bound, validated, and fail closed."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from src.services.manager import UndeletionManager
from src.services.scan_service import ScanService
from src.utils.reporter import (
    ScanReporter,
    map_from_checkpoint,
    map_to_checkpoint,
)


TEXT_BLOCK = b"UNDELETION_CHECKPOINT_MARKER\n" + b"A" * (512 - 29)


@pytest.fixture
def image_and_out(tmp_path, monkeypatch):
    monkeypatch.setenv("UNDELETE_IMAGE_ROOTS", str(tmp_path))
    img = tmp_path / "disk.img"
    img.write_bytes(TEXT_BLOCK * 12)
    out = tmp_path / "out"
    out.mkdir()
    return img, out


def _manager() -> UndeletionManager:
    return UndeletionManager(
        classifier_path="missing.pth", sequencer_path="missing.pth"
    )


def _scan(img: Path, out: Path, ckpt: Path, reporter=None):
    mgr = _manager()
    ScanService(mgr).run_scan(
        str(img),
        output_dir=str(out),
        checkpoint_path=str(ckpt),
        reporter=reporter,
    )
    return mgr


def _load(ckpt: Path) -> dict:
    return json.loads(ckpt.read_text(encoding="utf-8"))


def _write(data: dict, ckpt: Path) -> None:
    ckpt.write_text(json.dumps(data), encoding="utf-8")


def test_complete_checkpoint_skips_pipeline_and_restores_evidence(
    image_and_out, tmp_path
):
    img, out = image_and_out
    ckpt = tmp_path / "checkpoint.json"
    reporter = ScanReporter(img.stat().st_size // 512)
    first = _scan(img, out, ckpt, reporter)

    state = _load(ckpt)
    assert state["version"] == 2
    assert state["complete"] is True
    assert state["next_block"] == state["total_blocks"]
    assert "seen_blocks" not in state
    assert state["active_groups"]["text"]
    assert isinstance(state["reporter"]["map_data"], list)

    restored = ScanReporter(img.stat().st_size // 512)
    with patch(
        "src.services.scan_service.ProcessingPipeline.run",
        side_effect=AssertionError("complete checkpoint must not rescan"),
    ) as run:
        second = _scan(img, out, ckpt, restored)
    run.assert_not_called()

    assert second.active_groups == first.active_groups
    assert restored.map_data[0] == reporter.map_data[0]


def test_complete_checkpoint_with_missing_fragment_is_rejected(image_and_out, tmp_path):
    img, out = image_and_out
    ckpt = tmp_path / "checkpoint.json"
    _scan(img, out, ckpt)
    state = _load(ckpt)
    class_name, indices = next(
        (name, idxs) for name, idxs in state["active_groups"].items() if idxs
    )
    (out / ".fragments" / class_name / f"{indices[0]}.bin").unlink()

    with pytest.raises(IOError, match="fragment store incomplete"):
        _scan(img, out, ckpt)


def test_checkpoint_without_image_hash_is_rejected(image_and_out, tmp_path):
    img, out = image_and_out
    ckpt = tmp_path / "checkpoint.json"
    _scan(img, out, ckpt)
    state = _load(ckpt)
    del state["image_sha256"]
    _write(state, ckpt)

    with pytest.raises(IOError, match="missing image_sha256"):
        _scan(img, out, ckpt)


def test_checkpoint_invalid_class_and_bounds_are_rejected(image_and_out, tmp_path):
    img, out = image_and_out
    ckpt = tmp_path / "checkpoint.json"
    _scan(img, out, ckpt)

    state = _load(ckpt)
    state["active_groups"] = {"../evil": [0]}
    _write(state, ckpt)
    with pytest.raises(IOError, match="invalid fragment class"):
        _scan(img, out, ckpt)

    state = _load(ckpt)
    state["active_groups"] = {"text": [state["total_blocks"] + 50]}
    _write(state, ckpt)
    with pytest.raises(IOError, match="outside image bounds"):
        _scan(img, out, ckpt)


def test_false_complete_claim_is_rejected(image_and_out, tmp_path):
    img, out = image_and_out
    ckpt = tmp_path / "checkpoint.json"
    _scan(img, out, ckpt)
    state = _load(ckpt)
    state["complete"] = True
    state["next_block"] = max(0, state["total_blocks"] - 1)
    _write(state, ckpt)

    with pytest.raises(IOError, match="claims complete"):
        _scan(img, out, ckpt)


def test_checkpoint_final_symlink_is_rejected(image_and_out, tmp_path):
    img, out = image_and_out
    target = tmp_path / "real.json"
    target.write_text("{}", encoding="utf-8")
    link = tmp_path / "link.json"
    link.symlink_to(target)

    with pytest.raises(Exception):
        _scan(img, out, link)


def test_fragment_path_and_load_fail_closed(tmp_path):
    scan = ScanService(SimpleNamespace(output_dir=str(tmp_path), class_map={"text": "text"}))
    assert scan._get_fragment_path("text", "7") == tmp_path / ".fragments" / "text" / "7.bin"
    with pytest.raises(ValueError):
        scan._get_fragment_path("../text", 1)
    with pytest.raises(ValueError):
        scan._get_fragment_path("text", "../1")
    with pytest.raises(ValueError):
        scan._get_fragment_path("text", True)

    with pytest.raises(IOError, match="Missing fragment"):
        scan._load_fragment("text", 1)


def test_large_reporter_map_is_compressed_but_small_map_is_inline():
    small = bytearray(100)
    small[5] = 1
    payload = map_to_checkpoint(small)
    assert isinstance(payload["map_data"], list)
    assert "map_data_b64" not in payload
    assert bytes(map_from_checkpoint(payload)) == bytes(small)

    large = bytearray(100_001)
    large[100_000] = 3
    packed = map_to_checkpoint(large)
    assert "map_data" not in packed
    assert packed["map_encoding"] == "zlib+base64"
    restored = map_from_checkpoint(packed)
    assert len(restored) == len(large)
    assert restored[0] == 0
    assert restored[100_000] == 3

"""Integration test: inject txt into disk image, recover, resurrect."""

import os
import shutil
import tempfile

import pytest

from src.config import CLASSIFIER_PATH, SEQUENCER_PATH
from src.data.corruptor import DiskCorruptor
from src.models.ipc_contracts import ResurrectBatchRequest
from src.services.manager import UndeletionManager

MARKER = "UNDELETION_E2E_AUDIT_MARKER\n"
ORIGINAL = (MARKER + "The quick brown fox jumps over the lazy dog.\n" + "END_OF_FILE\n") * 10


@pytest.fixture
def e2e_env(monkeypatch):
    tmp_dir = tempfile.mkdtemp(prefix="undeletion_txt_e2e_")
    monkeypatch.setenv("UNDELETE_IMAGE_ROOTS", f"{tmp_dir}{os.pathsep}/tmp{os.pathsep}/var/tmp")
    yield tmp_dir
    if os.path.exists(tmp_dir):
        shutil.rmtree(tmp_dir)


@pytest.mark.integration
def test_txt_injection_recover_and_resurrect(e2e_env):
    img_path = os.path.join(e2e_env, "disk.img")
    out_dir = os.path.join(e2e_env, "out")
    src = os.path.join(e2e_env, "source.txt")
    with open(src, "w", encoding="utf-8") as f:
        f.write(ORIGINAL)

    # Deterministic noise: the recovery claim must not depend on a lucky RNG.
    corruptor = DiskCorruptor(img_path, disk_size_mb=2, seed=42)
    corruptor.create_empty_disk(fill_byte=0x00)
    start_block = corruptor.inject_file(src, start_block=20)
    corruptor.wipe_header(start_block, bytes_to_wipe=8)
    corruptor.add_noise(intensity=0.02)

    manager = UndeletionManager(
        classifier_path=str(CLASSIFIER_PATH),
        sequencer_path=str(SEQUENCER_PATH),
    )
    recover = manager.run_full_recovery(img_path, out_dir)

    text_files = [f for f in recover.files if f.type == "text"]
    assert text_files, f"expected text recovery, got: {recover.files}"

    manager2 = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    resurrect = manager2.resurrect_batch(
        ResurrectBatchRequest(output_dir=out_dir, rules_only=True)
    )
    assert resurrect.attempted >= 1

    original_bytes = ORIGINAL.encode("utf-8")
    candidates = []
    for bucket in ("healthy", "corrupted", "resurrected"):
        bucket_dir = os.path.join(out_dir, bucket)
        if not os.path.isdir(bucket_dir):
            continue
        for name in os.listdir(bucket_dir):
            path = os.path.join(bucket_dir, name)
            if not os.path.isfile(path):
                continue
            data = open(path, "rb").read()
            if MARKER.encode() in data:
                candidates.append(data)

    assert candidates, "marker not found in any output bucket"
    best = max(candidates, key=lambda d: sum(1 for a, b in zip(d, original_bytes) if a == b) / len(original_bytes))
    similarity = sum(1 for a, b in zip(best, original_bytes) if a == b) / len(original_bytes)
    assert similarity >= 0.90, f"low similarity {similarity:.2%}"
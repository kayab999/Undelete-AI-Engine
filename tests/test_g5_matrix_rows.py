import os
import shutil
import tempfile
import pytest
from pathlib import Path
from unittest.mock import patch
from src.services.manager import UndeletionManager
from src.services.scan_service import ScanService
from src.services.reassembly_service import ReassemblyService
from src.services.resurrection_service import ResurrectionService


def test_g5_free_disk_below_floor_refuses_scan_and_reassembly(tmp_path):
    """G5 Row 4: Free disk below MIN_FREE_DISK_MB must raise IOError naming output dir."""
    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    out_dir = str(tmp_path / "output")

    # Fake low disk space (1 MB free < 100 MB floor)
    low_usage = shutil._ntuple_diskusage(total=100000000, used=99000000, free=1000000)

    # 1. ScanService disk check
    scan_svc = ScanService(manager)
    with patch("shutil.disk_usage", return_value=low_usage):
        with pytest.raises(IOError, match="Insufficient disk space"):
            scan_svc.run_scan("data/case_packs/jpeg-noncontig-v1/disk.img", output_dir=out_dir)

    # 2. ReassemblyService disk check
    reassembly_svc = ReassemblyService(manager)
    with patch("shutil.disk_usage", return_value=low_usage):
        with pytest.raises(IOError, match="Insufficient disk space"):
            reassembly_svc.run_reassembly(out_dir)


def test_g5_corrupt_checkpoint_refuses_resume_cleanly(tmp_path):
    """G5 Row 9: Corrupt/truncated checkpoint raises explicit IOError naming path."""
    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    out_dir = str(tmp_path / "output")
    os.makedirs(out_dir, exist_ok=True)
    ckpt_path = str(tmp_path / "corrupt.json")

    # Write truncated / invalid JSON
    Path(ckpt_path).write_text("{corrupt json payload...", encoding="utf-8")

    scan_svc = ScanService(manager)
    with pytest.raises(IOError, match="Checkpoint corrupt or unparseable") as exc_info:
        scan_svc.run_scan(
            "data/case_packs/jpeg-noncontig-v1/disk.img",
            checkpoint_path=ckpt_path,
            output_dir=out_dir,
        )

    assert str(ckpt_path) in str(exc_info.value)
    assert exc_info.value.__cause__ is not None


def test_g5_resurrect_rerun_is_idempotent_overwrite(tmp_path):
    """G5 Row 10: Resurrect re-run on existing output dir overwrites cleanly without crash."""
    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    res_svc = ResurrectionService(manager)

    # Create dummy broken sample
    sample = tmp_path / "sample.jpg"
    sample.write_bytes(b"\x00" * 64)
    out_dir = str(tmp_path / "out")

    # Run 1: initial resurrection
    res1 = res_svc.resurrect_file(str(sample), "jpeg", out_dir)
    assert res1.output_path is not None
    out_file = Path(res1.output_path)
    assert out_file.exists()
    mtime1 = out_file.stat().st_mtime_ns

    # Run 2: re-run resurrection on same path
    res2 = res_svc.resurrect_file(str(sample), "jpeg", out_dir)
    assert res2.success == res1.success
    assert res2.output_path == res1.output_path
    assert Path(res2.output_path).exists()


def test_g5_gguf_missing_defaults_to_rules_only_lease_doc(tmp_path):
    """G5 Row 6: Lease-documentation test for GA-008.

    When resurrection_bridge is None (no GGUF model), resurrect_batch defaults to rules_only
    without crashing, producing degraded rule-repaired output.
    Pins current behavior until GA-008 adds actionable routing message.
    """
    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    assert manager.resurrection_bridge is None

    res_svc = ResurrectionService(manager)

    # Setup corruption manifest and sample file in corrupted/
    out_dir = tmp_path / "out"
    corr_dir = out_dir / "corrupted"
    corr_dir.mkdir(parents=True)
    sample = corr_dir / "test.jpg"
    sample.write_bytes(b"\xff\xd8" + b"\x00" * 30)

    from src.models.ipc_contracts import ResurrectBatchRequest
    req = ResurrectBatchRequest(output_dir=str(out_dir))

    resp = res_svc.resurrect_batch(req)
    assert resp.attempted == 1
    # Degraded rules-only executed without GGUF bridge
    assert len(resp.results) == 1

import os
import shutil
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
    """G5 Row 10: Resurrect re-run on partial output dir is idempotent under --rules-only.

    Strong form: Partial state / previous run output -> re-run -> final output == clean run state.
    Note: Scope is rules-only path; GGUF idempotency is undefined due to temperature.
    """
    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    res_svc = ResurrectionService(manager)

    # 1. Clean run
    clean_dir = tmp_path / "clean_out"
    sample_clean = clean_dir / "sample.jpg"
    sample_clean.parent.mkdir(parents=True)
    sample_clean.write_bytes(b"\xff\xd8" + b"\x00" * 30)

    res_clean = res_svc.resurrect_file(str(sample_clean), "jpeg", str(clean_dir), rules_only=True)
    assert res_clean.output_path is not None
    clean_file = Path(res_clean.output_path)
    assert clean_file.exists()
    clean_content = clean_file.read_bytes()

    # 2. Partial state run (simulating interrupted / stale prior run output)
    rerun_dir = tmp_path / "rerun_out"
    sample_rerun = rerun_dir / "sample.jpg"
    sample_rerun.parent.mkdir(parents=True)
    sample_rerun.write_bytes(b"\xff\xd8" + b"\x00" * 30)

    stale_resurrected = rerun_dir / "resurrected"
    stale_resurrected.mkdir(parents=True)
    (stale_resurrected / "sample.jpg").write_bytes(b"stale_garbage_content")

    res_rerun = res_svc.resurrect_file(str(sample_rerun), "jpeg", str(rerun_dir), rules_only=True)
    assert res_rerun.output_path is not None
    rerun_file = Path(res_rerun.output_path)
    assert rerun_file.exists()
    assert rerun_file.read_bytes() == clean_content


def test_g5_gguf_missing_defaults_to_rules_only_lease_doc(tmp_path, caplog):
    """G5 Row 6: Missing GGUF model degrades to rules-only execution (GA-008).

    When resurrection_bridge is None (no GGUF model), resurrect_batch defaults to rules_only
    without crashing, producing degraded rule-repaired output. The degradation is surfaced by
    enable_ai_repair with an actionable routing message naming expected paths and --rules-only.
    """
    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    assert manager.resurrection_bridge is None

    res_svc = ResurrectionService(manager)

    # enable_ai_repair with a missing model must emit the actionable GGUF-missing message
    from src.config import REPAIRER_PATH, REPAIRER_FALLBACK_PATH
    missing = str(tmp_path / "no_such_model.gguf")
    with caplog.at_level("WARNING", logger="undelete_ai"):
        assert res_svc.enable_ai_repair(missing) is False
    joined = "\n".join(rec.message for rec in caplog.records)
    assert str(REPAIRER_FALLBACK_PATH) in joined
    assert "UNDELETE_REPAIRER_PATH" in joined
    assert "--rules-only" in joined
    assert str(REPAIRER_PATH) in joined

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


def test_gguf_missing_actionable_routing_message(tmp_path, caplog):
    """GA-008 verify: GGUF-missing must produce an actionable routing message.

    enable_ai_repair with a model path that does not exist returns False and logs a warning
    naming the expected REPAIRER_PATH, the REPAIRER_FALLBACK_PATH, the UNDELETE_REPAIRER_PATH
    env var, and the --rules-only flag, so the operator is routed to airgap mode explicitly.
    """
    from src.config import REPAIRER_PATH, REPAIRER_FALLBACK_PATH
    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    res_svc = ResurrectionService(manager)
    missing = str(tmp_path / "definitely_missing.gguf")

    with caplog.at_level("WARNING", logger="undelete_ai"):
        result = res_svc.enable_ai_repair(missing)

    assert result is False
    assert manager.resurrection_bridge is None
    joined = "\n".join(rec.message for rec in caplog.records)
    assert missing in joined
    assert str(REPAIRER_PATH) in joined
    assert str(REPAIRER_FALLBACK_PATH) in joined
    assert "UNDELETE_REPAIRER_PATH" in joined
    assert "--rules-only" in joined

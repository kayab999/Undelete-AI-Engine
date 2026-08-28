import os
import pytest
import tempfile
import shutil
from pathlib import Path
from src.services.manager import UndeletionManager

@pytest.fixture
def output_dir():
    tmp_dir = tempfile.mkdtemp()
    yield tmp_dir
    if os.path.exists(tmp_dir):
        shutil.rmtree(tmp_dir)

def test_manager_initialization():
    # Test with non-existent models (should enter degraded mode)
    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    assert manager.degraded_mode is True


def test_cnn_weights_missing_error_surface(caplog):
    """G5 Row 5: CNN weights missing sets degraded_mode=True and logs explicit warning naming expected model paths."""
    import logging
    with caplog.at_level(logging.WARNING):
        manager = UndeletionManager(classifier_path="models/missing_clf.pth", sequencer_path="models/missing_seq.pth")
    assert manager.degraded_mode is True
    assert manager.reassembler is None
    assert any("AI models not found at models/missing_clf.pth or models/missing_seq.pth" in record.message for record in caplog.records)

def test_lock_mechanism(output_dir):
    # We need to simulate a long running operation or just manually check the lock
    lock_path = Path(output_dir) / ".undeletion.lock"
    
    # Mocking run_full_recovery or parts of it
    # We'll just test the locking logic specifically
    
    import fcntl
    lock_file1 = open(lock_path, "a+")
    fcntl.flock(lock_file1, fcntl.LOCK_EX | fcntl.LOCK_NB)
    
    # Attempting to lock again from another "process" (simulated by another flock call)
    lock_file2 = open(lock_path, "a+")
    with pytest.raises(BlockingIOError):
        fcntl.flock(lock_file2, fcntl.LOCK_EX | fcntl.LOCK_NB)
    
    lock_file1.close()
    lock_file2.close()

def test_degraded_mode_flag():
    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    assert manager.degraded_mode is True
    assert manager.reassembler is None


def test_degraded_reassembly_does_not_crash(tmp_path):
    """Degraded mode must not crash when clusters are formed."""
    from unittest.mock import MagicMock

    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    out_dir = str(tmp_path)
    manager.output_dir = out_dir
    manager.clusterer = MagicMock()
    manager.clusterer.cluster.return_value = {1: [0, 1]}

    frag_dir = tmp_path / ".fragments" / "jpeg"
    frag_dir.mkdir(parents=True)
    for i in range(2):
        (frag_dir / f"{i}.bin").write_bytes(b"\xff\xd8" + b"\x00" * 510)
    manager.active_groups = {"jpeg": [0, 1]}

    response = manager.run_reassembly(out_dir)
    assert response.healthy_count + response.corrupted_count + response.unrecoverable_count >= 0
    assert isinstance(response.files, list)


def test_repair_header_delegates_to_resurrect(tmp_path):
    """Legacy repair_header_for_file must delegate to resurrect_file."""
    from unittest.mock import MagicMock, patch

    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    sample = tmp_path / "broken.jpg"
    sample.write_bytes(b"\x00" * 64)

    mock_validator = MagicMock()
    mock_validator.validate.return_value = 0.85
    with patch("src.services.manager.get_validator", return_value=mock_validator):
        msg = manager.repair_header_for_file(str(sample), "jpeg")

    assert "Successfully repaired header" in msg
    assert "score: 0.85" in msg
    assert (tmp_path / "resurrected" / "broken.jpg").exists()

import os
import pytest
import tempfile
import shutil
from pathlib import Path
from src.services.manager import UndeletionManager
from src.utils.output_lock import acquire_output_lock, OutputLockedError, lock_path_for

@pytest.fixture
def tmp_dir():
    d = tempfile.mkdtemp()
    yield d
    if os.path.exists(d):
        shutil.rmtree(d)

def test_lock_contention_with_live_holder(tmp_dir, monkeypatch):
    """Held output lock must block concurrent full recovery with OutputLockedError."""
    monkeypatch.setenv("UNDELETE_IMAGE_ROOTS", tmp_dir)
    manager = UndeletionManager()
    held = acquire_output_lock(tmp_dir, "scan")

    dummy_img = os.path.join(tmp_dir, "test.img")
    with open(dummy_img, "wb") as f:
        f.write(b"\0" * 1024)

    try:
        with pytest.raises(OutputLockedError):
            manager.run_full_recovery(dummy_img, tmp_dir)
    finally:
        held.release()

    assert not lock_path_for(tmp_dir).exists()

def test_path_traversal_prevention():
    manager = UndeletionManager()
    dummy_img = tempfile.NamedTemporaryFile().name
    Path(dummy_img).touch()
    
    # Test forbidden path (/etc is not whitelisted)
    with pytest.raises(ValueError) as excinfo:
        manager.run_full_recovery(dummy_img, "/etc")
    
    assert "Security:" in str(excinfo.value)
    
    # Test root-level path
    with pytest.raises(ValueError) as excinfo:
        manager.run_full_recovery(dummy_img, "/new_folder")
    
    assert "Security:" in str(excinfo.value)
    
    if os.path.exists(dummy_img):
        os.remove(dummy_img)

def test_whitelist_allows_home_subdir():
    """Whitelist should allow ~/undeletion_output."""
    from src.utils.security import validate_output_path
    home = os.path.expanduser("~")
    allowed = os.path.join(home, "undeletion_output", "test_run")
    result = validate_output_path(allowed)
    assert result == os.path.abspath(allowed)

def test_whitelist_allows_tmp():
    """Whitelist should allow /tmp subdirectories."""
    from src.utils.security import validate_output_path
    result = validate_output_path("/tmp/undeletion_test")
    assert result == "/tmp/undeletion_test"

def test_whitelist_blocks_var():
    """Whitelist should block /var/other."""
    from src.utils.security import validate_output_path
    with pytest.raises(ValueError) as excinfo:
        validate_output_path("/var/other/path")
    assert "Security:" in str(excinfo.value)


def test_writable_file_path_blocks_system_dirs():
    from src.utils.security import validate_writable_file_path
    with pytest.raises(ValueError) as excinfo:
        validate_writable_file_path("/etc/passwd")
    assert "Security:" in str(excinfo.value)


def test_repair_header_blocks_non_sandbox_path(tmp_path):
    from unittest.mock import MagicMock

    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    manager.repair_bridge = MagicMock()
    manager.repair_bridge.repair_header.return_value = "ffd8ffe0"

    msg = manager.repair_header_for_file("/etc/hosts", "text")
    assert "Security:" in msg


def test_run_reassembly_blocks_non_sandbox_path():
    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    with pytest.raises(ValueError) as excinfo:
        manager.run_reassembly("/etc")
    assert "Security:" in str(excinfo.value)

def test_stale_lock_overwriting(tmp_dir):
    manager = UndeletionManager()
    lock_path = Path(tmp_dir) / ".undeletion.lock"
    
    # 1. Create a STALE lock file (not actually locked by any process)
    with open(lock_path, "w") as f:
        f.write("PID: 12345\n")
    
    # 2. run_full_recovery should SUCCEED because flock won't block
    dummy_img = os.path.join(tmp_dir, "test.img")
    with open(dummy_img, "wb") as f:
        f.write(b"\0" * 1024)
    
    def mock_run_scan(*args, **kwargs):
        # The lock should be held right now and have the CURRENT PID
        with open(lock_path, "r") as f:
            content = f.read()
            assert f"PID: {os.getpid()}" in content
        return None

    manager.run_scan = mock_run_scan
    manager.run_reassembly = lambda *args, **kwargs: []
    
    results = manager.run_full_recovery(dummy_img, tmp_dir)
    assert results == []
    
    # After completion, the file is removed, so we don't check it here.

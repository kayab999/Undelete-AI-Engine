from src.services.manager import UndeletionManager

def test_stale_lock_file_cleanup(tmp_path):
    """Verify that a lock file existing without an actual lock is cleaned up."""
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    lock_path = output_dir / ".undeletion.lock"

    # Create stale lock file
    with open(lock_path, "w") as f:
        f.write("PID: 12345\n")

    # Initialize manager
    manager = UndeletionManager()

    # Create dummy disk image
    disk_image = tmp_path / "test.img"
    with open(disk_image, "wb") as f:
        f.write(b"0" * 1024)

    # This should trigger the cleanup logic in run_full_recovery
    try:
        manager.run_full_recovery(str(disk_image), str(output_dir))
    except Exception:
        # We expect it might fail later because we don't have a real disk 
        # (DiskImageReader validation), but the lock cleanup happens *before* that.
        pass

    assert not lock_path.exists(), "Stale lock file should have been cleaned up."
import os

from src.services.manager import UndeletionManager
from src.utils.output_lock import lock_path_for, holding_output_lock


def test_stale_lock_file_cleanup(tmp_path, monkeypatch):
    """Stale lock (dead PID, no advisory holder) must not block a new acquisition."""
    monkeypatch.setenv("UNDELETE_IMAGE_ROOTS", str(tmp_path))
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    lock_path = lock_path_for(output_dir)
    lock_path.write_text("PID: 12345\n")

    manager = UndeletionManager()
    disk_image = tmp_path / "test.img"
    disk_image.write_bytes(b"0" * 1024)

    try:
        manager.run_full_recovery(str(disk_image), str(output_dir))
    except Exception:
        # May fail later (security/image); lock must still be released/cleaned
        pass

    assert not lock_path.exists(), "Stale lock file should have been cleaned up after attempt."


def test_holding_lock_clears_stale_then_releases(tmp_path):
    out = tmp_path / "o"
    out.mkdir()
    lp = lock_path_for(out)
    lp.write_text("PID: 1\n")
    with holding_output_lock(out, "scan"):
        assert lp.exists()
        assert str(os.getpid()) in lp.read_text()
    assert not lp.exists()
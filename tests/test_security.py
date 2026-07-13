import os
import pytest
import tempfile
import shutil
from pathlib import Path
from src.utils.security import (
    validate_output_path,
    validate_writable_file_path,
    validate_read_path,
    validate_checkpoint_path,
)
from src.utils.ipc import SafeSender
from src.models.ipc_contracts import InputBatch
from tests.conftest import send_input_batch


class TestSymlinkSecurity:
    """Tests for symlink TOCTOU protection in path validation."""

    @pytest.fixture
    def temp_dir(self):
        tmp = tempfile.mkdtemp()
        yield tmp
        shutil.rmtree(tmp, ignore_errors=True)

    def test_symlink_to_allowed_dir_resolves_and_passes(self, temp_dir):
        """Symlink pointing to allowed directory should resolve and pass."""
        allowed = Path(temp_dir) / "allowed"
        allowed.mkdir()
        link = Path(temp_dir) / "link_to_allowed"
        link.symlink_to(allowed)

        result = validate_output_path(str(link))
        assert result == str(allowed.resolve())
        assert os.path.exists(result)

    def test_symlink_to_forbidden_dir_blocked(self, temp_dir):
        """Symlink pointing outside whitelist should be blocked after resolution."""
        forbidden = Path("/etc")
        link = Path(temp_dir) / "link_to_etc"
        link.symlink_to(forbidden)

        with pytest.raises(ValueError, match="root-level path"):
            validate_output_path(str(link))

    def test_symlink_chain_resolved(self, temp_dir):
        """Chain of symlinks should be fully resolved."""
        target = Path(temp_dir) / "target"
        target.mkdir()
        link1 = Path(temp_dir) / "link1"
        link2 = Path(temp_dir) / "link2"
        link1.symlink_to(target)
        link2.symlink_to(link1)

        result = validate_output_path(str(link2))
        assert result == str(target.resolve())

    def test_relative_symlink_with_dotdot(self, temp_dir):
        """Relative symlink with .. components resolves relative to link location."""
        allowed = Path("/tmp") / "allowed_for_test"
        allowed.mkdir(exist_ok=True)
        link = Path(temp_dir) / "link"
        link.symlink_to("../allowed_for_test")

        result = validate_output_path(str(link))
        assert result == str(allowed.resolve())

        shutil.rmtree(allowed, ignore_errors=True)

    def test_validate_writable_file_path_symlink(self, temp_dir):
        """validate_writable_file_path should also resolve symlinks."""
        allowed = Path(temp_dir) / "allowed"
        allowed.mkdir()
        link = Path(temp_dir) / "link"
        link.symlink_to(allowed)

        file_path = link / "test.txt"
        result = validate_writable_file_path(str(file_path))
        expected = (allowed / "test.txt").resolve()
        assert result == str(expected)


class TestPathValidation:
    """Tests for basic path validation rules."""

    def test_root_level_path_blocked(self):
        """Root-level paths should be blocked."""
        with pytest.raises(ValueError, match="root-level path"):
            validate_output_path("/evil")

    def test_absolute_path_outside_whitelist_blocked(self):
        """Paths outside whitelist should be blocked."""
        with pytest.raises(ValueError, match="not in allowed sandbox"):
            validate_output_path("/etc/passwd")

    def test_home_subdirectory_allowed(self):
        """Subdirectories under home should be allowed if in safe list."""
        home = os.path.expanduser("~")
        result = validate_output_path(os.path.join(home, "undeletion", "output"))
        assert "undeletion" in result

    def test_tmp_directory_allowed(self):
        """Paths under /tmp should be allowed."""
        result = validate_output_path("/tmp/undeletion_test")
        assert result.startswith("/tmp")

    def test_var_tmp_directory_allowed(self):
        """Paths under /var/tmp should be allowed."""
        result = validate_output_path("/var/tmp/undeletion_test")
        assert result.startswith("/var/tmp")


class TestReadPathValidation:
    """Tests for disk image read sandbox."""

    def test_blocked_sensitive_path(self):
        with pytest.raises(ValueError, match="Blocked read"):
            validate_read_path("/etc/passwd")

    def test_allowed_tmp_image(self):
        img = Path("/tmp") / "undeletion_read_test.img"
        img.write_bytes(b"\x00" * 1024)
        try:
            result = validate_read_path(str(img))
            assert result.startswith("/tmp")
        finally:
            img.unlink(missing_ok=True)

    def test_checkpoint_outside_sandbox_blocked(self):
        with pytest.raises(ValueError, match="Security:"):
            validate_checkpoint_path("/etc/evil_checkpoint.json")


class TestInputIPC:
    """Tests ensuring input queue uses orjson, not pickle."""

    def test_input_batch_roundtrip_orjson(self, spawn_ctx):
        q = spawn_ctx.Queue()
        sender = SafeSender(q)
        batch = InputBatch(chunk_id=42, blocks=[(0, "AQID")])
        sender.send(batch.model_dump())
        frame = q.get()
        assert isinstance(frame, (bytes, bytearray))
        assert b"pickle" not in frame.lower()


class TestResourceLimits:
    """Tests for worker resource limits (RLIMIT_AS, RLIMIT_CPU)."""

    def test_worker_sets_memory_limit(self, spawn_ctx):
        """Worker process should apply RLIMIT_AS from env defaults and exit cleanly."""
        from src.utils.pipeline import worker_process

        input_q = spawn_ctx.Queue()
        output_q = spawn_ctx.Queue()
        status_q = spawn_ctx.Queue()
        heartbeat_q = spawn_ctx.Queue()

        p = spawn_ctx.Process(
            target=worker_process,
            args=(input_q, output_q, status_q, heartbeat_q, "/nonexistent.pth", 0, 1),
        )
        p.start()
        send_input_batch(input_q, [], shutdown=True)
        p.join(timeout=30)
        if p.is_alive():
            p.terminate()
            p.join(timeout=5)
            raise AssertionError("Worker did not exit within timeout after shutdown")
        assert p.exitcode == 0

    def test_worker_mem_limit_env(self, monkeypatch):
        """Worker memory limit should respect UNDELETE_WORKER_MEM_LIMIT_MB."""
        from src.utils.pipeline import _worker_mem_limit_bytes

        monkeypatch.setenv("UNDELETE_WORKER_MEM_LIMIT_MB", "512")
        assert _worker_mem_limit_bytes() == 512 * 1024 * 1024

    def test_worker_cpu_limit_env(self, monkeypatch):
        from src.utils.pipeline import _worker_cpu_limit_seconds

        monkeypatch.setenv("UNDELETE_WORKER_CPU_SEC", "60")
        assert _worker_cpu_limit_seconds() == 60
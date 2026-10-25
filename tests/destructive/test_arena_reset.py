import os
import tempfile

from src.utils.disk_ops import DiskImageReader
from src.utils.pipeline import ProcessingPipeline


def test_worker_arena_reset_respawns_clean_process(monkeypatch):
    """A worker exits cleanly at the arena interval and the pipeline respawns it."""
    monkeypatch.setenv("UNDELETE_ARENA_RESET_INTERVAL", "2")
    with tempfile.NamedTemporaryFile(suffix=".img", delete=False) as tmp:
        tmp.write(b"\x00" * 1024 * 512)
        image_path = tmp.name

    try:
        with DiskImageReader(image_path) as reader:
            expected_blocks = reader.total_blocks

        pipeline = ProcessingPipeline(
            image_path, "models/nonexistent.pth", num_workers=1, chunk_size=256
        )
        gen = pipeline.run()
        next(gen)
        first_pid = pipeline._workers[0].pid
        results = list(gen)

        # next(gen) already consumed block 0; the rest must be contiguous.
        assert len(results) == expected_blocks - 1
        assert results[0][0] == 1
        assert results[-1][0] == expected_blocks - 1
        assert pipeline._workers[0].pid != first_pid
    finally:
        if os.path.exists(image_path):
            os.remove(image_path)

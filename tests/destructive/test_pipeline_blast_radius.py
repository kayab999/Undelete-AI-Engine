import os
import signal
import tempfile
import pytest
from src.utils.pipeline import ProcessingPipeline, ScanIncompleteError


def test_pipeline_worker_sigkill_blast_radius():
    """
    Destructive Test: Terminate a pipeline worker abruptly with SIGKILL.
    Verify the main process detects failure and halts with SCAN_INCOMPLETE.
    """
    with tempfile.NamedTemporaryFile(suffix=".img", delete=False) as tmp:
        tmp.write(b"0" * 1024 * 512 * 4)
        image_path = tmp.name

    classifier_path = "models/nonexistent.pth"
    pipeline = ProcessingPipeline(image_path, classifier_path, num_workers=1, chunk_size=64)
    pipeline_gen = pipeline.run()

    try:
        next(pipeline_gen)

        assert pipeline._workers and pipeline._workers[0].is_alive()
        os.kill(pipeline._workers[0].pid, signal.SIGKILL)
        pipeline._workers[0].join(timeout=2)

        with pytest.raises(ScanIncompleteError, match="SCAN_INCOMPLETE"):
            for _ in pipeline_gen:
                pass
    finally:
        if os.path.exists(image_path):
            os.remove(image_path)
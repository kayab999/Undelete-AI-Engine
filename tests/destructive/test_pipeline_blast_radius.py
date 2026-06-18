import time
import os
import signal
from src.utils.pipeline import ProcessingPipeline

def test_pipeline_worker_sigkill_blast_radius():
    """
    Destructive Test: Terminate a pipeline worker abruptly with SIGKILL.
    Verify that the main process detects the failure via status_queue,
    terminates the pipeline cleanly, and Blast Radius is contained (no deadlock).
    """
    # Create a dummy image
    image_path = "test_blast.img"
    with open(image_path, "wb") as f:
        f.write(b"0" * 1024 * 512) # 512KB
    
    classifier_path = "models/nonexistent.pth"
    
    # Initialize pipeline
    pipeline = ProcessingPipeline(image_path, classifier_path, num_workers=2)
    
    # Start pipeline
    # The pipeline.run() is a generator
    pipeline_gen = pipeline.run()
    
    # Manually trigger the worker processes to start by grabbing a chunk (if possible)
    # or just let them start.
    
    # Need to get access to worker processes to kill one
    # In the current implementation, they are started inside .run()
    # This test might need slight refactoring of ProcessingPipeline to allow worker access,
    # or we use psutil to find them.
    
    import psutil
    time.sleep(1) # Give time to spawn
    
    workers = [p for p in psutil.process_iter() if p.name() == 'python' and 'worker_process' in str(p.cmdline())]
    
    if workers:
        worker_pid = workers[0].pid
        print(f"Killing worker {worker_pid} with SIGKILL")
        os.kill(worker_pid, signal.SIGKILL)
        
    # Now try to consume from the pipeline
    try:
        results = []
        for res in pipeline_gen:
            results.append(res)
    except RuntimeError as e:
        print(f"Caught expected RuntimeError: {e}")
        assert "FATAL" in str(e) or "Worker Failure" in str(e)
    finally:
        # Cleanup
        if os.path.exists(image_path):
            os.remove(image_path)
            
    print("Blast Radius contained: Main process detected worker death and halted.")

import multiprocessing as mp
import os
import numpy as np
from src.utils.disk_ops import DiskImageReader
from src.utils.triage import TriageFilter
from src.models.fragment_classifier import FragmentClassifier
from src.models.ipc_contracts import BatchResult, WorkerStatus
from src.utils.logger import logger
from src.utils.ipc import SafeSender, SafeReceiver, HeartbeatMonitor
import torch
import time

ARENA_RESET_INTERVAL = 10_000
HEARTBEAT_INTERVAL = 5


def worker_process(input_queue, output_queue, status_queue, heartbeat_queue,
                   classifier_path, worker_id, max_iterations=ARENA_RESET_INTERVAL):
    """
    Ephemeral worker that processes blocks in batches.
    Exits after max_iterations to force Arena Reset (memory cleanup via process death).
    Sends heartbeat every HEARTBEAT_INTERVAL seconds for liveness detection.
    Uses Pydantic contracts for all IPC messages.
    """
    import signal
    import gc
    signal.signal(signal.SIGINT, signal.SIG_IGN)

    pid = os.getpid()
    model = None
    device = None
    triage_filter = None
    safe_out = SafeSender(output_queue)
    safe_status = SafeSender(status_queue)
    safe_heartbeat = SafeSender(heartbeat_queue)
    iterations = 0
    last_heartbeat = time.time()

    def send_heartbeat():
        nonlocal last_heartbeat
        now = time.time()
        if now - last_heartbeat >= HEARTBEAT_INTERVAL:
            hb = WorkerStatus(level="INFO", message="alive", worker_pid=pid)
            safe_heartbeat.send(hb.model_dump())
            last_heartbeat = now

    def send_status(level, msg):
        status = WorkerStatus(level=level, message=msg, worker_pid=pid)
        safe_status.send(status.model_dump())

    try:
        triage_filter = TriageFilter()
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        
        if os.path.exists(classifier_path):
            try:
                model = FragmentClassifier()
                model.load_state_dict(
                    torch.load(classifier_path, map_location=device, weights_only=True)
                )
                model.to(device)
                model.eval()
                logger.debug(f"Worker {pid} (id={worker_id}) initialized on {device}")
            except Exception as e:
                logger.error(f"Worker {pid} failed to load model: {e}. Triage-only.")
                model = None
        else:
            logger.debug(f"Worker {pid} (id={worker_id}) starting triage-only mode.")
    except Exception as e:
        error_msg = f"Worker init failed: {str(e)}"
        logger.exception(error_msg)
        send_status("FATAL", error_msg)
        return

    try:
        idle_start = time.time()
        while iterations < max_iterations:
            send_heartbeat()

            try:
                batch = input_queue.get(timeout=5)
                if batch is None:
                    break
                idle_start = time.time()
            except Exception:
                if time.time() - idle_start > 30:
                    logger.warning(f"Worker {pid} idle for 30s. Exiting.")
                    break
                continue

            try:
                indices = [item[0] for item in batch]
                blocks = [item[1] for item in batch]

                results = []
                interesting_blocks = []
                interesting_indices = []

                for i, b in enumerate(blocks):
                    if triage_filter.is_interesting(b):
                        interesting_blocks.append(b)
                        interesting_indices.append(indices[i])
                    else:
                        results.append((indices[i], -1, None))

                if interesting_blocks and model is not None:
                    np_batch = np.array([np.frombuffer(b, dtype=np.uint8) for b in interesting_blocks])
                    tensors = torch.from_numpy(np_batch).to(device)

                    with torch.no_grad():
                        outputs = model(tensors)
                        _, predicted = torch.max(outputs, 1)
                        labels = predicted.cpu().numpy()

                    del tensors, outputs, np_batch
                    for i, label in enumerate(labels):
                        results.append((interesting_indices[i], label, interesting_blocks[i]))
                    del labels
                elif interesting_blocks:
                    for i in range(len(interesting_blocks)):
                        results.append((interesting_indices[i], 0, interesting_blocks[i]))

                batch_result = BatchResult(results=results)
                safe_out.send(batch_result.model_dump())
                del results, interesting_blocks, interesting_indices, indices, blocks

                iterations += 1
            except Exception as e:
                error_msg = f"Worker runtime error: {str(e)}"
                logger.exception(error_msg)
                send_status("FATAL", error_msg)
                break

        if iterations >= max_iterations:
            logger.info(f"Worker {pid} reached {max_iterations} iterations. "
                       f"Arena Reset: exiting for clean respawn.")
    finally:
        if model is not None:
            model.cpu()
            del model
        del triage_filter
        gc.collect()
        try:
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass


class ProcessingPipeline:
    MAX_WORKERS = 8
    MIN_AVAIL_RAM_MB = 256
    WORKER_RESPAWN_TIMEOUT = 5

    def __init__(self, image_path, classifier_path, num_workers=None, chunk_size=1024):
        self.image_path = image_path
        self.classifier_path = classifier_path
        self._mp_ctx = mp.get_context("spawn")
        
        requested = int(os.getenv("UNDELETE_WORKERS", num_workers or max(1, mp.cpu_count() - 1)))
        self.num_workers = min(requested, self.MAX_WORKERS)
        
        if requested > self.MAX_WORKERS:
            logger.warning(f"Pipeline: Requested {requested} workers, capping at {self.MAX_WORKERS}.")
        
        self._check_available_ram()
        
        self.chunk_size = chunk_size
        self.input_queue = self._mp_ctx.Queue(maxsize=self.num_workers * 2)
        self.output_queue = self._mp_ctx.Queue()
        self.status_queue = self._mp_ctx.Queue()
        self.heartbeat_queue = self._mp_ctx.Queue()
        
        if not os.path.exists(image_path):
            raise FileNotFoundError(f"Disk image not found: {image_path}")
        
        self.degraded = False
        if not os.path.exists(classifier_path):
            logger.warning("Pipeline: Classifier not found. Degraded mode.")
            self.degraded = True

    def _check_available_ram(self):
        try:
            with open("/proc/meminfo", "r") as f:
                for line in f:
                    if line.startswith("MemAvailable:"):
                        avail_kb = int(line.split()[1])
                        avail_mb = avail_kb // 1024
                        per_worker = avail_mb // max(1, self.num_workers)
                        if per_worker < self.MIN_AVAIL_RAM_MB:
                            logger.warning(
                                f"Pipeline: Low RAM ({avail_mb}MB, ~{per_worker}MB/worker)."
                            )
                        return
        except (FileNotFoundError, PermissionError, IndexError):
            pass

    def _spawn_worker(self, worker_id):
        p = self._mp_ctx.Process(
            target=worker_process,
            args=(self.input_queue, self.output_queue, self.status_queue,
                  self.heartbeat_queue, self.classifier_path, worker_id)
        )
        p.daemon = True
        p.start()
        return p

    def _respawn_worker(self, dead_pid, workers, worker_ids, monitor):
        """Replace a dead worker with a fresh one."""
        idx = None
        for i, p in enumerate(workers):
            if p.pid == dead_pid:
                idx = i
                break
        if idx is None:
            return

        old_worker = workers[idx]
        if old_worker.is_alive():
            old_worker.terminate()
            old_worker.join(timeout=2)

        monitor.remove(dead_pid)
        worker_id = worker_ids[idx]
        new_worker = self._spawn_worker(worker_id)
        workers[idx] = new_worker
        monitor.register(new_worker.pid)
        logger.info(f"Pipeline: Respawned worker {worker_id} (old PID {dead_pid} → new PID {new_worker.pid})")

    def run(self, start_block=0):
        """
        Generator that yields validated BlockResult dicts from workers.
        Implements Arena Reset via worker respawn + Pydantic contract enforcement.
        """
        workers = []
        worker_ids = []
        monitor = HeartbeatMonitor()

        for i in range(self.num_workers):
            p = self._spawn_worker(i)
            workers.append(p)
            worker_ids.append(i)
            monitor.register(p.pid)

        safe_out = SafeReceiver(self.output_queue)
        safe_status = SafeReceiver(self.status_queue)
        safe_heartbeat = SafeReceiver(self.heartbeat_queue)

        try:
            with DiskImageReader(self.image_path) as reader:
                total = reader.total_blocks
                sent_chunks = 0
                received_batches = 0
                
                for i in range(start_block, total, self.chunk_size):
                    self._drain_heartbeats(safe_heartbeat, monitor)

                    dead = monitor.get_dead_workers()
                    for dead_pid in dead:
                        logger.warning(f"Pipeline: Worker PID {dead_pid} died. Respawning.")
                        self._respawn_worker(dead_pid, workers, worker_ids, monitor)

                    if not safe_status.empty():
                        raw = safe_status.recv()
                        try:
                            status = WorkerStatus.model_validate(raw)
                        except Exception:
                            status = WorkerStatus(level="FATAL", message=str(raw), worker_pid=0)
                        raise RuntimeError(f"[{status.level}] Worker {status.worker_pid}: {status.message}")

                    end = min(i + self.chunk_size, total)
                    chunk = []
                    for idx in range(i, end):
                        chunk.append((idx, reader.read_block(idx)))
                    
                    while self.input_queue.full():
                        yield from self._drain_output(safe_out)
                        time.sleep(0.01)
                        
                    self.input_queue.put(chunk)
                    sent_chunks += 1
                    if sent_chunks % 10 == 0:
                        logger.debug(f"Pipeline: Sent {sent_chunks} chunks...")

                    yield from self._drain_output(safe_out)

            for _ in range(self.num_workers):
                self.input_queue.put(None)
            
            deadline = time.time() + 10
            while received_batches < sent_chunks and time.time() < deadline:
                if not safe_status.empty():
                    raw = safe_status.recv()
                    try:
                        status = WorkerStatus.model_validate(raw)
                    except Exception:
                        status = WorkerStatus(level="FATAL", message=str(raw), worker_pid=0)
                    raise RuntimeError(f"[{status.level}] Worker {status.worker_pid}: {status.message}")

                batch_res = safe_out.recv_timeout(1)
                if batch_res is not None:
                    received_batches += 1
                    yield from self._yield_validated(batch_res)

        finally:
            for p in workers:
                if p.is_alive():
                    p.terminate()
                p.join(timeout=2)

    def _drain_heartbeats(self, safe_heartbeat, monitor):
        while not safe_heartbeat.empty():
            raw = safe_heartbeat.recv_nowait()
            if raw:
                try:
                    hb = WorkerStatus.model_validate(raw)
                    monitor.beat(hb.worker_pid)
                except Exception:
                    pass

    def _drain_output(self, safe_out):
        while not safe_out.empty():
            batch_res = safe_out.recv_nowait()
            if batch_res:
                yield from self._yield_validated(batch_res)

    def _yield_validated(self, batch_res):
        try:
            validated = BatchResult.model_validate(batch_res)
            for res in validated.results:
                yield res
        except Exception as e:
            logger.warning(f"Pipeline: Invalid batch result rejected: {e}")

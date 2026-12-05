import multiprocessing as mp
import os
import sys
import numpy as np
import base64
import queue
from src.utils.disk_ops import DiskImageReader
from src.utils.triage import TriageFilter
from src.models.fragment_classifier import FragmentClassifier
from src.models.ipc_contracts import BatchResult, WorkerStatus, InputBatch
from src.utils.logger import logger
from src.utils.ipc import SafeSender, SafeReceiver, HeartbeatMonitor
import torch
import time

ARENA_RESET_INTERVAL = 10_000
HEARTBEAT_INTERVAL = int(os.getenv("UNDELETE_HEARTBEAT_INTERVAL_SEC", "5"))
WORKER_IDLE_TIMEOUT = int(os.getenv("UNDELETE_WORKER_IDLE_SEC", "30"))
INPUT_POLL_INTERVAL = float(os.getenv("UNDELETE_INPUT_POLL_SEC", "1"))


class ScanIncompleteError(RuntimeError):
    """Raised when the pipeline cannot guarantee forensic scan completeness."""


def _worker_mem_limit_bytes() -> int:
    mb = int(os.getenv("UNDELETE_WORKER_MEM_LIMIT_MB", "8192"))
    return mb * 1024 * 1024


def _worker_cpu_limit_seconds() -> int:
    return int(os.getenv("UNDELETE_WORKER_CPU_SEC", "1800"))


def _worker_nofile_limit() -> int:
    return int(os.getenv("UNDELETE_WORKER_NOFILE", "256"))


def _worker_nproc_limit() -> int:
    return int(os.getenv("UNDELETE_WORKER_NPROC", "4096"))


def _apply_worker_rlimits() -> None:
    """Bound what a compromised worker can consume or spawn.

    RLIMIT_AS/RLIMIT_CPU are hard requirements. RLIMIT_CORE/NOFILE/NPROC are
    best-effort: an unusual host limit must not stop a recovery, but a failure
    is logged. Both the soft and hard limit are set so the worker cannot raise
    them back.
    """
    import resource

    mem_limit = _worker_mem_limit_bytes()
    cpu_limit = _worker_cpu_limit_seconds()
    resource.setrlimit(resource.RLIMIT_AS, (mem_limit, mem_limit))
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_limit, cpu_limit))

    for name, value in (
        ("RLIMIT_CORE", 0),
        ("RLIMIT_NOFILE", _worker_nofile_limit()),
        ("RLIMIT_NPROC", _worker_nproc_limit()),
    ):
        limit = getattr(resource, name, None)
        if limit is None:
            continue
        try:
            _, hard = resource.getrlimit(limit)
            if hard != resource.RLIM_INFINITY:
                value = min(value, hard)
            resource.setrlimit(limit, (value, value))
        except (OSError, ValueError) as e:
            logger.warning("Worker: could not apply %s: %s", name, e)


def _arena_reset_interval() -> int:
    return int(os.getenv("UNDELETE_ARENA_RESET_INTERVAL", str(ARENA_RESET_INTERVAL)))


def worker_process(
    input_queue,
    output_queue,
    status_queue,
    heartbeat_queue,
    classifier_path,
    worker_id,
    max_iterations=None,
):
    """
    Ephemeral worker that processes blocks in batches.
    Exits after max_iterations to force Arena Reset (memory cleanup via process death).
    Sends heartbeat every HEARTBEAT_INTERVAL seconds for liveness detection.
    Uses Pydantic contracts for all IPC messages.
    """
    import signal
    import gc

    if max_iterations is None:
        max_iterations = _arena_reset_interval()
    signal.signal(signal.SIGINT, signal.SIG_IGN)

    _apply_worker_rlimits()

    pid = os.getpid()
    model = None
    device = None
    triage_filter = None
    safe_in = SafeReceiver(input_queue)
    safe_out = SafeSender(output_queue)
    safe_status = SafeSender(status_queue)
    safe_heartbeat = SafeSender(heartbeat_queue)
    iterations = 0
    last_heartbeat = time.time()

    def send_heartbeat(force: bool = False):
        nonlocal last_heartbeat
        now = time.time()
        if force or (now - last_heartbeat >= HEARTBEAT_INTERVAL):
            hb = WorkerStatus(level="INFO", message="alive", worker_pid=pid)
            safe_heartbeat.send(hb.model_dump())
            last_heartbeat = now

    def send_status(level, msg):
        status = WorkerStatus(level=level, message=str(msg)[:4096], worker_pid=pid)
        safe_status.send(status.model_dump())

    try:
        triage_filter = TriageFilter()
        from src.config import gpu_enabled

        device = torch.device(
            "cuda" if gpu_enabled() and torch.cuda.is_available() else "cpu"
        )

        if os.path.exists(classifier_path):
            try:
                model = FragmentClassifier()
                model.load_state_dict(torch.load(classifier_path, map_location=device, weights_only=True))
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
        try:
            send_status("FATAL", error_msg)
        except Exception:
            pass
        sys.exit(1)

    try:
        # Immediate liveness signal so monitors/tests do not race HEARTBEAT_INTERVAL.
        send_heartbeat(force=True)
        idle_start = time.time()
        while iterations < max_iterations:
            send_heartbeat()

            try:
                raw = safe_in.recv_timeout(INPUT_POLL_INTERVAL)
                if raw is None:
                    if time.time() - idle_start > WORKER_IDLE_TIMEOUT:
                        logger.warning(f"Worker {pid} idle for {WORKER_IDLE_TIMEOUT}s. Exiting.")
                        break
                    continue
                idle_start = time.time()
            except queue.Empty:
                if time.time() - idle_start > WORKER_IDLE_TIMEOUT:
                    logger.warning(f"Worker {pid} idle for {WORKER_IDLE_TIMEOUT}s. Exiting.")
                    break
                continue
            except ValueError as e:
                # Malformed framed payload on input channel
                try:
                    send_status("FATAL", f"Invalid IPC frame on input: {e}")
                except Exception:
                    pass
                sys.exit(1)

            try:
                work = InputBatch.model_validate(raw)
            except Exception as e:
                try:
                    send_status("FATAL", f"Invalid input batch: {e}")
                except Exception:
                    pass
                sys.exit(1)

            if work.shutdown:
                break

            try:
                indices = [item[0] for item in work.blocks]
                blocks = [base64.b64decode(item[1]) for item in work.blocks]

                results = []
                interesting_blocks = []
                interesting_indices = []

                for i, b in enumerate(blocks):
                    if triage_filter.is_interesting(b):
                        interesting_blocks.append(b)
                        interesting_indices.append(indices[i])
                    else:
                        results.append((indices[i], -1, None))

                if interesting_blocks:
                    from src.utils.heuristic_classifier import detect_label, refine_label

                    if model is not None:
                        np_batch = np.array(
                            [np.frombuffer(b, dtype=np.uint8).copy() for b in interesting_blocks]
                        )
                        tensors = torch.from_numpy(np_batch).to(device)

                        with torch.no_grad():
                            outputs = model(tensors)
                            _, predicted = torch.max(outputs, 1)
                            labels = predicted.cpu().numpy()

                        del tensors, outputs, np_batch
                        for i, cnn_label in enumerate(labels):
                            label = refine_label(interesting_blocks[i], int(cnn_label))
                            b64 = base64.b64encode(interesting_blocks[i]).decode("ascii")
                            results.append((interesting_indices[i], label, b64))
                        del labels
                    else:
                        for i in range(len(interesting_blocks)):
                            label = detect_label(interesting_blocks[i])
                            b64 = base64.b64encode(interesting_blocks[i]).decode("ascii")
                            results.append((interesting_indices[i], label, b64))

                batch_result = BatchResult(results=results)
                safe_out.send(batch_result.model_dump())
                del results, interesting_blocks, interesting_indices, indices, blocks

                iterations += 1
            except Exception as e:
                error_msg = f"Worker runtime error: {str(e)}"
                logger.exception(error_msg)
                try:
                    send_status("FATAL", error_msg)
                except Exception:
                    pass
                sys.exit(1)

        if iterations >= max_iterations:
            logger.info(f"Worker {pid} reached {max_iterations} iterations. Arena Reset: exiting for clean respawn.")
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

        # Honor documented UNDELETE_NUM_WORKERS / UNDELETE_CHUNK_SIZE, keep UNDELETE_WORKERS alias (P2-11)
        env_workers = os.getenv("UNDELETE_NUM_WORKERS")
        if env_workers is None:
            env_workers = os.getenv("UNDELETE_WORKERS")
        if env_workers is not None:
            try:
                requested = int(env_workers)
            except ValueError:
                requested = max(1, mp.cpu_count() - 1)
        elif num_workers is not None:
            requested = int(num_workers)
        else:
            requested = max(1, mp.cpu_count() - 1)
        self.num_workers = min(requested, self.MAX_WORKERS)

        env_chunk = os.getenv("UNDELETE_CHUNK_SIZE")
        if env_chunk is not None:
            try:
                chunk_size = int(env_chunk)
            except ValueError:
                pass

        if requested > self.MAX_WORKERS:
            logger.warning(f"Pipeline: Requested {requested} workers, capping at {self.MAX_WORKERS}.")

        self._check_available_ram()

        self.chunk_size = chunk_size
        # Symmetric backpressure: bound output so pause/slow consumers cannot OOM (SF-3)
        self.input_queue = self._mp_ctx.Queue(maxsize=self.num_workers * 2)
        self.output_queue = self._mp_ctx.Queue(maxsize=self.num_workers * 4)
        self.status_queue = self._mp_ctx.Queue(maxsize=self.num_workers * 8)
        self.heartbeat_queue = self._mp_ctx.Queue(maxsize=self.num_workers * 8)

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
                            reduced = max(1, avail_mb // self.MIN_AVAIL_RAM_MB)
                            logger.warning(
                                f"Pipeline: Low RAM ({avail_mb}MB, ~{per_worker}MB/worker). "
                                f"Reducing workers {self.num_workers} → {reduced}."
                            )
                            self.num_workers = min(self.num_workers, reduced)
                        return
        except (FileNotFoundError, PermissionError, IndexError):
            pass

    def _spawn_worker(self, worker_id):
        p = self._mp_ctx.Process(
            target=worker_process,
            args=(
                self.input_queue,
                self.output_queue,
                self.status_queue,
                self.heartbeat_queue,
                self.classifier_path,
                worker_id,
            ),
        )
        p.daemon = True
        p.start()
        return p

    def _check_worker_status(self, safe_status):
        """Drain status queue; only FATAL aborts the scan (WARNING/INFO are logged)."""
        while not safe_status.empty():
            raw = safe_status.recv_nowait()
            if raw is None:
                break
            try:
                status = WorkerStatus.model_validate(raw)
            except Exception:
                logger.error("Pipeline: invalid worker status frame: %r", raw)
                raise ScanIncompleteError("SCAN_INCOMPLETE: invalid worker status payload")
            if status.level == "FATAL":
                raise RuntimeError(f"[FATAL] Worker {status.worker_pid}: {status.message}")
            logger.warning(
                "Pipeline: worker status %s pid=%s: %s",
                status.level,
                status.worker_pid,
                status.message,
            )

    def run(self, start_block=0):
        """
        Generator that yields validated BlockResult dicts from workers.
        Implements Arena Reset via worker respawn + Pydantic contract enforcement.
        """
        workers = []
        worker_ids = []
        monitor = HeartbeatMonitor()
        self._workers = workers

        for i in range(self.num_workers):
            p = self._spawn_worker(i)
            workers.append(p)
            worker_ids.append(i)
            monitor.register(p.pid)

        safe_in = SafeSender(self.input_queue)
        safe_out = SafeReceiver(self.output_queue)
        safe_status = SafeReceiver(self.status_queue)
        safe_heartbeat = SafeReceiver(self.heartbeat_queue)
        received_batches = 0
        pending_blocks: dict[int, tuple[int, int, bytes | None]] = {}
        next_yield = start_block
        total_seen = 0

        def _ordered(batch_res) -> list[tuple[int, int, bytes | None]]:
            """Validate a batch and release it only in ascending block order."""
            nonlocal next_yield
            for block_index, label, block_bytes in self._yield_validated(batch_res):
                if block_index < start_block or block_index >= total_seen:
                    raise ScanIncompleteError(
                        f"SCAN_INCOMPLETE: block index {block_index} outside scan range "
                        f"[{start_block}, {total_seen})"
                    )
                pending_blocks[block_index] = (block_index, label, block_bytes)
            out = []
            while next_yield in pending_blocks:
                out.append(pending_blocks.pop(next_yield))
                next_yield += 1
            return out

        def drain_output():
            nonlocal received_batches
            while not safe_out.empty():
                batch_res = safe_out.recv_nowait()
                if batch_res is None:
                    # Poisoned/empty frame — logged in SafeReceiver; avoid tight spin
                    break
                received_batches += 1
                yield from _ordered(batch_res)

        def check_workers():
            """Respawn clean arena-reset exits; fail loud on any other worker death."""
            for wi, p in enumerate(workers):
                if p.is_alive():
                    continue
                # Exit code 0 = intentional arena reset (ADR-002); respawn clean worker.
                if p.exitcode == 0:
                    old_pid = p.pid
                    monitor.remove(old_pid)
                    p.join(timeout=1)
                    new_p = self._spawn_worker(worker_ids[wi])
                    workers[wi] = new_p
                    monitor.register(new_p.pid)
                    logger.info(
                        f"Pipeline: Arena reset respawn worker_id={worker_ids[wi]} "
                        f"(old_pid={old_pid} → new_pid={new_p.pid})"
                    )
                    continue
                raise ScanIncompleteError(
                    f"SCAN_INCOMPLETE: Worker PID {p.pid} exited (code {p.exitcode}). "
                    "Forensic integrity cannot be guaranteed."
                )

            dead = monitor.get_dead_workers()
            if dead:
                # Ignore PIDs that were replaced during arena reset
                live_pids = {p.pid for p in workers if p.is_alive()}
                truly_dead = dead - live_pids
                if truly_dead:
                    raise ScanIncompleteError(
                        f"SCAN_INCOMPLETE: Worker(s) {truly_dead} died during scan. "
                        "Forensic integrity cannot be guaranteed."
                    )

        try:
            with DiskImageReader(self.image_path) as reader:
                total = reader.total_blocks
                total_seen = total
                sent_chunks = 0

                for i in range(start_block, total, self.chunk_size):
                    self._drain_heartbeats(safe_heartbeat, monitor)
                    self._check_worker_status(safe_status)
                    check_workers()

                    end = min(i + self.chunk_size, total)
                    encoded_blocks = [
                        (idx, base64.b64encode(reader.read_block(idx)).decode("ascii"))
                        for idx in range(i, end)
                    ]
                    work_batch = InputBatch(chunk_id=sent_chunks, blocks=encoded_blocks)

                    # P1-3: bounded sends keep liveness checks running even when
                    # an arena-reset worker exits while the queue is full.
                    backpressure_deadline = time.time() + 30
                    payload = work_batch.model_dump()
                    while not safe_in.send_timeout(payload, timeout=0.5):
                        yield from drain_output()
                        self._drain_heartbeats(safe_heartbeat, monitor)
                        self._check_worker_status(safe_status)
                        check_workers()
                        if time.time() > backpressure_deadline:
                            raise ScanIncompleteError(
                                "SCAN_INCOMPLETE: input queue full for 30s with no progress. Forensic integrity cannot be guaranteed."
                            )
                        time.sleep(0.01)
                    sent_chunks += 1
                    if sent_chunks % 10 == 0:
                        logger.debug(f"Pipeline: Sent {sent_chunks} chunks...")

                    yield from drain_output()

            shutdown_payload = InputBatch(
                chunk_id=0, blocks=[], shutdown=True
            ).model_dump()
            for _ in range(self.num_workers):
                shutdown_deadline = time.time() + 30
                while not safe_in.send_timeout(shutdown_payload, timeout=0.5):
                    yield from drain_output()
                    self._drain_heartbeats(safe_heartbeat, monitor)
                    self._check_worker_status(safe_status)
                    check_workers()
                    if time.time() > shutdown_deadline:
                        raise ScanIncompleteError(
                            "SCAN_INCOMPLETE: unable to deliver worker shutdown after 30s. "
                            "Forensic integrity cannot be guaranteed."
                        )
                    time.sleep(0.01)

            deadline = time.time() + 30
            while received_batches < sent_chunks and time.time() < deadline:
                self._check_worker_status(safe_status)
                try:
                    batch_res = safe_out.recv_timeout(1)
                except ValueError as e:
                    raise ScanIncompleteError(
                        f"SCAN_INCOMPLETE: invalid IPC frame on output: {e}"
                    ) from e
                if batch_res is not None:
                    received_batches += 1
                    yield from _ordered(batch_res)

            if received_batches < sent_chunks:
                raise ScanIncompleteError(
                    f"SCAN_INCOMPLETE: Received {received_batches}/{sent_chunks} batches. "
                    "Scan data may be incomplete."
                )
            # Strict completeness: every block in the requested range must be
            # produced exactly once (IPC loss must never look like a short scan).
            if next_yield != total:
                missing = [idx for idx in range(next_yield, min(next_yield + 10, total))]
                raise ScanIncompleteError(
                    f"SCAN_INCOMPLETE: missing block result(s) after {next_yield}/{total}: {missing}"
                )

        finally:
            for p in workers:
                if p.is_alive():
                    p.terminate()
                p.join(timeout=2)
            for q in (
                self.input_queue,
                self.output_queue,
                self.status_queue,
                self.heartbeat_queue,
            ):
                try:
                    q.cancel_join_thread()
                except Exception:
                    pass

    def _drain_heartbeats(self, safe_heartbeat, monitor):
        while not safe_heartbeat.empty():
            raw = safe_heartbeat.recv_nowait()
            if raw is None:
                # Invalid frame already logged by SafeReceiver; stop spinning
                break
            try:
                hb = WorkerStatus.model_validate(raw)
                monitor.beat(hb.worker_pid)
            except Exception as e:
                logger.warning("Pipeline: ignoring invalid heartbeat payload: %s", e)

    def _yield_validated(self, batch_res):
        try:
            validated = BatchResult.model_validate(batch_res)
        except Exception as e:
            raise ScanIncompleteError(f"Invalid batch result rejected: {e}") from e
        for block_index, label, data_b64 in validated.results:
            block_bytes = base64.b64decode(data_b64) if data_b64 else None
            yield (block_index, label, block_bytes)
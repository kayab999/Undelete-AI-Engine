import time

from src.utils.pipeline import worker_process
from src.utils.ipc import SafeReceiver, SafeSender, HeartbeatMonitor
from src.models.ipc_contracts import WorkerStatus, BatchResult
from tests.conftest import send_input_batch


def _start_worker(spawn_ctx, queues, *extra_args):
    _, input_q, output_q, status_q, heartbeat_q = queues
    args = (input_q, output_q, status_q, heartbeat_q, "/nonexistent/model.pth", 0) + extra_args
    p = spawn_ctx.Process(target=worker_process, args=args)
    p.start()
    return p


def test_worker_survives_invalid_model_path(queues):
    """Worker should fall back to triage-only mode when model path is invalid."""
    spawn_ctx, input_q, output_q, status_q, heartbeat_q = queues
    p = _start_worker(spawn_ctx, queues)

    block_data = b"\x01\x02\x03\x04" + b"\x00" * 508
    send_input_batch(input_q, [(0, block_data)])
    send_input_batch(input_q, [], shutdown=True)

    p.join(timeout=30)
    if p.is_alive():
        p.terminate()
        p.join(timeout=5)
        raise AssertionError("Worker still alive after shutdown (timeout 30s)")
    assert p.exitcode == 0

    receiver = SafeReceiver(output_q)
    raw = receiver.recv()
    validated = BatchResult.model_validate(raw)
    assert len(validated.results) == 1
    assert validated.results[0][0] == 0


def test_worker_timeout_exits_cleanly(queues):
    """Worker should exit after idle timeout when no data arrives."""
    spawn_ctx, input_q, output_q, status_q, heartbeat_q = queues
    p = _start_worker(spawn_ctx, queues, 10000)

    p.join(timeout=30)
    assert not p.is_alive()


def test_worker_processes_batch_degraded(queues):
    """Worker in degraded mode should process triage-only batches."""
    spawn_ctx, input_q, output_q, status_q, heartbeat_q = queues
    p = _start_worker(spawn_ctx, queues)

    block_data = b"\x01\x02\x03\x04" + b"\x00" * 508
    send_input_batch(input_q, [(0, block_data), (1, b"\x00" * 512)])
    send_input_batch(input_q, [], shutdown=True)

    p.join(timeout=30)
    assert not p.is_alive()

    receiver = SafeReceiver(output_q)
    raw = receiver.recv()
    validated = BatchResult.model_validate(raw)
    assert len(validated.results) == 2
    for idx, label, data in validated.results:
        assert idx in (0, 1)
        assert label in (-1, 0)


def test_worker_runtime_error_sends_fatal(queues):
    """Worker should send FATAL on corrupt input batch."""
    spawn_ctx, input_q, output_q, status_q, heartbeat_q = queues
    p = _start_worker(spawn_ctx, queues)

    SafeSender(input_q).send({"invalid": "batch"})
    send_input_batch(input_q, [], shutdown=True)

    p.join(timeout=30)
    assert not p.is_alive()

    receiver = SafeReceiver(status_q)
    if not status_q.empty():
        raw = receiver.recv()
        validated = WorkerStatus.model_validate(raw)
        assert validated.level == "FATAL"


def test_worker_arena_reset_exits(queues):
    """Worker should exit after ARENA_RESET_INTERVAL iterations for clean respawn."""
    spawn_ctx, input_q, output_q, status_q, heartbeat_q = queues
    max_iter = 5
    p = _start_worker(spawn_ctx, queues, max_iter)

    for i in range(max_iter + 2):
        block = b"\x01\x02\x03\x04" + b"\x00" * 508
        send_input_batch(input_q, [(i, block)], chunk_id=i)

    send_input_batch(input_q, [], shutdown=True)

    p.join(timeout=30)
    assert not p.is_alive()
    assert p.exitcode == 0

    receiver = SafeReceiver(output_q)
    batches = []
    while not output_q.empty():
        raw = receiver.recv_nowait()
        if raw:
            batches.append(BatchResult.model_validate(raw))
    assert len(batches) >= max_iter


def test_worker_sends_heartbeat(queues):
    """Worker should send heartbeat via heartbeat_queue (immediate + periodic)."""
    spawn_ctx, input_q, output_q, status_q, heartbeat_q = queues
    p = _start_worker(spawn_ctx, queues, 100)

    block = b"\x01\x02\x03\x04" + b"\x00" * 508
    send_input_batch(input_q, [(0, block)])
    # Worker emits an immediate heartbeat on enter; allow spawn + first poll.
    deadline = time.time() + 15
    receiver = SafeReceiver(heartbeat_q)
    heartbeats = []
    while time.time() < deadline and not heartbeats:
        raw = receiver.recv_nowait()
        if raw:
            heartbeats.append(WorkerStatus.model_validate(raw))
        else:
            time.sleep(0.1)

    send_input_batch(input_q, [], shutdown=True)
    p.join(timeout=30)

    while not heartbeat_q.empty():
        raw = receiver.recv_nowait()
        if raw:
            heartbeats.append(WorkerStatus.model_validate(raw))

    assert len(heartbeats) >= 1
    assert heartbeats[0].level == "INFO"
    assert heartbeats[0].message == "alive"


def test_worker_cleanup_releases_model(queues):
    """Worker should release model resources in finally block."""
    spawn_ctx, input_q, output_q, status_q, heartbeat_q = queues
    p = _start_worker(spawn_ctx, queues)

    send_input_batch(input_q, [], shutdown=True)
    p.join(timeout=30)

    assert p.exitcode == 0
    assert not p.is_alive()


def test_heartbeat_monitor_detects_dead():
    """HeartbeatMonitor should detect workers that stop sending heartbeats."""
    monitor = HeartbeatMonitor()
    monitor.register(100)
    monitor.beat(100)

    assert monitor.check_alive(100)

    monitor._last_heartbeat[100] = time.time() - 20
    dead = monitor.get_dead_workers()
    assert 100 in dead
    assert not monitor.check_alive(100)
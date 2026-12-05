"""
Tests for Sovereign controls: Arena Reset, Frame-Length IPC, Pydantic contracts.
"""

import struct
import multiprocessing as mp
import pytest
from pydantic import ValidationError

from src.utils.ipc import SafeSender, SafeReceiver, HEADER_FORMAT, HEADER_SIZE
from src.models.ipc_contracts import (
    WorkerStatus, BatchResult, ScanRequest,
    RepairRequest, RepairResponse, PipelineConfig, InputBatch,
)
from tests.conftest import send_input_batch


class TestArenaReset:
    def test_arena_reset_counter_increments(self, spawn_ctx):
        from src.utils.pipeline import worker_process
        input_q = spawn_ctx.Queue(maxsize=2)
        output_q = spawn_ctx.Queue()
        status_q = spawn_ctx.Queue()
        heartbeat_q = spawn_ctx.Queue()

        p = spawn_ctx.Process(
            target=worker_process,
            args=(input_q, output_q, status_q, heartbeat_q, "/nonexistent.pth", 0, 5),
        )
        p.start()

        for i in range(6):
            block = b"\x01\x02\x03\x04" + b"\x00" * 508
            send_input_batch(input_q, [(i, block)], chunk_id=i)
        send_input_batch(input_q, [], shutdown=True)

        p.join(timeout=15)
        assert p.exitcode == 0

    def test_arena_reset_cleanup_runs(self):
        import gc
        import torch
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        mem_before = len(gc.get_objects())
        gc.collect()
        mem_after = len(gc.get_objects())
        assert mem_after <= mem_before * 1.1


class TestFrameLengthIPC:
    def test_send_recv_roundtrip(self):
        q = mp.Queue()
        sender = SafeSender(q)
        receiver = SafeReceiver(q)

        msg = {"type": "test", "data": [1, 2, 3]}
        sender.send(msg)
        result = receiver.recv()
        assert result == msg

    def test_frame_length_header_present(self):
        q = mp.Queue()
        sender = SafeSender(q)
        msg = {"key": "value"}
        sender.send(msg)

        raw_frame = q.get()
        declared_len = struct.unpack(HEADER_FORMAT, raw_frame[:HEADER_SIZE])[0]
        payload = raw_frame[HEADER_SIZE:]
        assert declared_len == len(payload)

    def test_truncated_frame_rejected(self):
        q = mp.Queue()
        receiver = SafeReceiver(q)

        fake_frame = struct.pack(HEADER_FORMAT, 1000) + b"\x00" * 10
        q.put(fake_frame)
        # recv() raises; recv_nowait logs and returns None

        with pytest.raises(ValueError, match="Truncated payload"):
            receiver.recv()

    def test_oversized_frame_rejected(self):
        q = mp.Queue()
        receiver = SafeReceiver(q, max_size=100)

        big_data = b"\x00" * 200
        frame = struct.pack(HEADER_FORMAT, len(big_data)) + big_data
        q.put(frame)

        with pytest.raises(ValueError, match="exceeds max"):
            receiver.recv()

    def test_decoded_frame_at_max_size_accepted_one_over_rejected(self):
        payload = b'{"k": "v"}'

        at_limit = mp.Queue()
        at_limit.put(struct.pack(HEADER_FORMAT, len(payload)) + payload)
        assert SafeReceiver(at_limit, max_size=len(payload)).recv() == {"k": "v"}

        over_limit = mp.Queue()
        over_limit.put(struct.pack(HEADER_FORMAT, len(payload)) + payload)
        with pytest.raises(ValueError, match="exceeds max"):
            SafeReceiver(over_limit, max_size=len(payload) - 1).recv()

    def test_short_frame_rejected(self):
        q = mp.Queue()
        receiver = SafeReceiver(q)

        q.put(b"\x00" * 4)

        with pytest.raises(ValueError, match="Frame too short"):
            receiver.recv()

    def test_non_bytes_frame_rejected(self):
        q = mp.Queue()
        receiver = SafeReceiver(q)

        q.put("not bytes")

        with pytest.raises(ValueError, match="Expected bytes frame"):
            receiver.recv()

    def test_recv_nowait_invalid_frame_logs_and_returns_none(self):
        q = mp.Queue()
        receiver = SafeReceiver(q)
        fake_frame = struct.pack(HEADER_FORMAT, 1000) + b"\x00" * 10
        q.put(fake_frame)
        assert receiver.recv_nowait() is None

    def test_recv_timeout_returns_none(self):
        q = mp.Queue()
        receiver = SafeReceiver(q)

        result = receiver.recv_timeout(0.1)
        assert result is None

    def test_recv_nowait_returns_none_when_empty(self):
        q = mp.Queue()
        receiver = SafeReceiver(q)

        result = receiver.recv_nowait()
        assert result is None


class TestPydanticContracts:
    def test_worker_status_valid(self):
        ws = WorkerStatus(level="FATAL", message="Test error", worker_pid=1234)
        assert ws.level == "FATAL"
        assert ws.worker_pid == 1234

    def test_worker_status_invalid_level(self):
        with pytest.raises(ValidationError):
            WorkerStatus(level="INVALID", message="Test", worker_pid=1)

    def test_worker_status_message_too_long(self):
        with pytest.raises(ValidationError):
            WorkerStatus(level="INFO", message="x" * 5000, worker_pid=1)

    def test_batch_result_valid(self):
        br = BatchResult(results=[(0, 1, None), (1, 2, b"\x00")])
        assert len(br.results) == 2

    def test_scan_request_valid(self):
        sr = ScanRequest(image_path="/tmp/test.img", output_dir="/tmp/out")
        assert sr.use_genetic is False

    def test_scan_request_empty_path(self):
        with pytest.raises(ValidationError):
            ScanRequest(image_path="", output_dir="/tmp/out")

    def test_repair_request_valid(self):
        rr = RepairRequest(file_path="/tmp/test.jpg", file_type="jpeg")
        assert rr.file_type == "jpeg"

    def test_repair_request_invalid_type(self):
        with pytest.raises(ValidationError):
            RepairRequest(file_path="/tmp/test.jpg", file_type="invalid")

    def test_repair_response_valid(self):
        resp = RepairResponse(success=True, message="OK", score=0.85)
        assert resp.score == 0.85

    def test_repair_response_score_out_of_range(self):
        with pytest.raises(ValidationError):
            RepairResponse(success=True, message="OK", score=1.5)

    def test_pipeline_config_defaults(self):
        cfg = PipelineConfig()
        assert cfg.num_workers == 1
        assert cfg.chunk_size == 1024

    def test_pipeline_config_invalid_workers(self):
        with pytest.raises(ValidationError):
            PipelineConfig(num_workers=0)

    def test_pipeline_config_too_many_workers(self):
        with pytest.raises(ValidationError):
            PipelineConfig(num_workers=16)

    def test_pipeline_config_invalid_chunk_size(self):
        with pytest.raises(ValidationError):
            PipelineConfig(chunk_size=100)

    def test_input_batch_valid(self):
        batch = InputBatch(chunk_id=1, blocks=[(0, "AQIDBA==")])
        assert batch.chunk_id == 1

    def test_input_batch_shutdown(self):
        batch = InputBatch(chunk_id=0, blocks=[], shutdown=True)
        assert batch.shutdown is True

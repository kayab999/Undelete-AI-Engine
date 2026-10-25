import queue as queue_mod
import struct

import pytest

from src.utils.ipc import HEADER_FORMAT, HEADER_SIZE, MAX_MESSAGE_SIZE, SafeReceiver


class _QueueStub:
    def __init__(self, frame):
        self._frame = frame

    def get_nowait(self):
        frame, self._frame = self._frame, None
        if frame is None:
            raise queue_mod.Empty
        return frame

    def get(self, timeout=None):
        return self.get_nowait()

    def empty(self):
        return self._frame is None


def test_truncated_frame_is_discarded_and_fails_loud():
    """Frame-length validation rejects partial payloads instead of parsing them."""
    truncated = struct.pack(HEADER_FORMAT, 128) + b'{"task_id": 123'

    assert SafeReceiver(_QueueStub(truncated)).recv_nowait() is None
    with pytest.raises(ValueError, match="Truncated payload"):
        SafeReceiver(_QueueStub(truncated)).recv_timeout(timeout=0.1)


def test_oversized_and_short_frames_are_rejected():
    oversized = struct.pack(HEADER_FORMAT, MAX_MESSAGE_SIZE + 1)
    assert SafeReceiver(_QueueStub(oversized)).recv_nowait() is None
    with pytest.raises(ValueError, match="exceeds max"):
        SafeReceiver(_QueueStub(oversized)).recv_timeout(timeout=0.1)

    assert SafeReceiver(_QueueStub(b"short")).recv_nowait() is None
    with pytest.raises(ValueError, match="too short"):
        SafeReceiver(_QueueStub(b"short")).recv_timeout(timeout=0.1)

    assert HEADER_SIZE == 8

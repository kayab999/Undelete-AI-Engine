"""
Safe IPC wrappers for multiprocessing.Queue with Frame-Length Prefixing.

Prevents silent data corruption from truncated payloads by prefixing each
message with its byte length. Receiver validates length before deserializing.

Security: Uses orjson instead of pickle to prevent RCE from malicious IPC payloads.
All messages must be Pydantic models with validated schemas.
"""

import logging
import orjson
import os
import struct
import time
import multiprocessing as mp
import queue as queue_mod

HEADER_FORMAT = "!Q"
HEADER_SIZE = struct.calcsize(HEADER_FORMAT)
MAX_MESSAGE_SIZE = 64 * 1024 * 1024

logger = logging.getLogger("undelete_ai")


class SafeSender:
    """Wraps a multiprocessing.Queue with frame-length prefixing on send."""

    def __init__(self, queue: mp.Queue):
        self.queue = queue

    def send(self, obj) -> None:
        raw = orjson.dumps(obj)
        frame = struct.pack(HEADER_FORMAT, len(raw)) + raw
        self.queue.put(frame)

    def send_timeout(self, obj, timeout: float) -> bool:
        raw = orjson.dumps(obj)
        frame = struct.pack(HEADER_FORMAT, len(raw)) + raw
        try:
            self.queue.put(frame, timeout=timeout)
            return True
        except queue_mod.Full:
            logger.debug("IPC send_timeout: queue full")
            return False
        except Exception as e:
            logger.warning("IPC send_timeout failed: %s", type(e).__name__)
            return False


class SafeReceiver:
    """Wraps a multiprocessing.Queue with frame-length validation on receive."""

    def __init__(self, queue: mp.Queue, max_size: int = MAX_MESSAGE_SIZE):
        self.queue = queue
        self.max_size = max_size

    def recv(self):
        frame = self.queue.get()
        return self._validate_and_extract(frame)

    def recv_timeout(self, timeout: float):
        """
        Return payload, or None on timeout/empty.
        Re-raises ValueError on invalid frames so callers can fail loud
        (worker treats as FATAL; main pipeline uses nowait drain for poison).
        """
        try:
            frame = self.queue.get(timeout=timeout)
        except queue_mod.Empty:
            return None
        except Exception as e:
            logger.warning("IPC recv_timeout queue error: %s", e)
            return None
        try:
            return self._validate_and_extract(frame)
        except ValueError as e:
            logger.error("IPC: invalid frame (timeout path): %s", e)
            raise

    def recv_nowait(self):
        try:
            frame = self.queue.get_nowait()
        except queue_mod.Empty:
            return None
        except Exception as e:
            logger.warning("IPC recv_nowait queue error: %s", e)
            return None
        try:
            return self._validate_and_extract(frame)
        except ValueError as e:
            logger.error("IPC: invalid frame discarded (nowait path): %s", e)
            return None
        except Exception as e:
            logger.error("IPC: unexpected frame error (nowait path): %s", e)
            return None

    def _validate_and_extract(self, frame):
        if not isinstance(frame, (bytes, bytearray)):
            raise ValueError(f"IPC: Expected bytes frame, got {type(frame).__name__}")
        if len(frame) < HEADER_SIZE:
            raise ValueError(
                f"IPC: Frame too short ({len(frame)} bytes < {HEADER_SIZE} header). "
                "Possible truncated payload detected."
            )
        declared_len = struct.unpack(HEADER_FORMAT, frame[:HEADER_SIZE])[0]
        if declared_len > self.max_size:
            raise ValueError(
                f"IPC: Frame size {declared_len} exceeds max {self.max_size}. Rejecting oversized payload."
            )
        payload = frame[HEADER_SIZE:]
        if len(payload) < declared_len:
            raise ValueError(
                f"IPC: Truncated payload ({len(payload)} bytes received, {declared_len} declared). Discarding."
            )
        if len(payload) > declared_len:
            payload = payload[:declared_len]
        return orjson.loads(payload)

    def empty(self):
        return self.queue.empty()


class HeartbeatMonitor:
    """Monitors worker heartbeats. Detects dead workers in < HEARTBEAT_TIMEOUT."""

    # P2-12: timeout >= 3 * HEARTBEAT_INTERVAL (env-driven, default 5*3=15)
    HEARTBEAT_TIMEOUT = max(15, int(os.getenv("UNDELETE_HEARTBEAT_INTERVAL_SEC", "5")) * 3)

    def __init__(self):
        self._last_heartbeat = {}
        self._dead_workers = set()

    def register(self, pid: int):
        self._last_heartbeat[pid] = time.time()

    def beat(self, pid: int):
        self._last_heartbeat[pid] = time.time()
        self._dead_workers.discard(pid)

    def mark_dead(self, pid: int):
        self._dead_workers.add(pid)

    def check_alive(self, pid: int) -> bool:
        if pid in self._dead_workers:
            return False
        last = self._last_heartbeat.get(pid, 0)
        return (time.time() - last) < self.HEARTBEAT_TIMEOUT

    def get_dead_workers(self) -> set:
        now = time.time()
        dead = set()
        for pid, last in self._last_heartbeat.items():
            if pid not in self._dead_workers and (now - last) >= self.HEARTBEAT_TIMEOUT:
                dead.add(pid)
                self._dead_workers.add(pid)
        return dead

    def remove(self, pid: int):
        self._last_heartbeat.pop(pid, None)
        self._dead_workers.discard(pid)

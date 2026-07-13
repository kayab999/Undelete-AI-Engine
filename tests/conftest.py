"""Shared pytest fixtures."""
import base64
import multiprocessing as mp
import os
import tempfile

import pytest


def pytest_configure(config):
    config.addinivalue_line("markers", "integration: end-to-end tests (slower)")

from src.models.ipc_contracts import InputBatch
from src.utils.ipc import SafeSender


@pytest.fixture(scope="session")
def spawn_ctx():
    return mp.get_context("spawn")


@pytest.fixture(autouse=True)
def _permissive_image_roots(monkeypatch):
    """Allow test images in temp directories during CI."""
    roots = os.pathsep.join(
        [
            tempfile.gettempdir(),
            "/tmp",
            "/var/tmp",
            os.path.join(os.path.dirname(__file__), "..", "data"),
        ]
    )
    monkeypatch.setenv("UNDELETE_IMAGE_ROOTS", roots)
    monkeypatch.setenv("UNDELETE_WORKER_IDLE_SEC", "3")
    monkeypatch.setenv("UNDELETE_HEARTBEAT_INTERVAL_SEC", "2")


@pytest.fixture
def queues(spawn_ctx):
    input_q = spawn_ctx.Queue(maxsize=32)
    output_q = spawn_ctx.Queue()
    status_q = spawn_ctx.Queue()
    heartbeat_q = spawn_ctx.Queue()
    yield spawn_ctx, input_q, output_q, status_q, heartbeat_q
    for q in (input_q, output_q, status_q, heartbeat_q):
        try:
            while not q.empty():
                q.get_nowait()
        except Exception:
            pass


def send_input_batch(input_q, blocks, chunk_id=0, shutdown=False):
    """Send an orjson-safe InputBatch to a worker input queue."""
    sender = SafeSender(input_q)
    if shutdown:
        sender.send(InputBatch(chunk_id=0, blocks=[], shutdown=True).model_dump())
        return
    encoded = [(idx, base64.b64encode(data).decode("ascii")) for idx, data in blocks]
    sender.send(InputBatch(chunk_id=chunk_id, blocks=encoded).model_dump())
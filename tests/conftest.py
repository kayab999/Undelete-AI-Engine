"""Shared pytest fixtures."""
import multiprocessing as mp

import pytest


@pytest.fixture(scope="session")
def spawn_ctx():
    return mp.get_context("spawn")


@pytest.fixture
def queues(spawn_ctx):
    input_q = spawn_ctx.Queue(maxsize=2)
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
"""Tests for triage routing and diagnostic engine."""

import json
import tempfile
import shutil
import os

import pytest

from src.services.triage_router import TriageRouter, TriageBucket
from src.services.diagnostics import DiagnosticEngine
from src.services.manager import UndeletionManager


@pytest.fixture
def tmp_dir():
    d = tempfile.mkdtemp()
    yield d
    if os.path.exists(d):
        shutil.rmtree(d)


def test_triage_router_buckets():
    router = TriageRouter(healthy_threshold=0.85, corrupt_threshold=0.30)
    assert router.classify(0.90) == TriageBucket.HEALTHY
    assert router.classify(0.50) == TriageBucket.CORRUPTED
    assert router.classify(0.10) == TriageBucket.UNRECOVERABLE


def test_diagnostic_engine_detects_bad_jpeg_header(tmp_path):
    bad = tmp_path / "broken.jpg"
    bad.write_bytes(b"\x00" * 128)
    engine = DiagnosticEngine()
    entry = engine.diagnose_file(bad, "jpeg", 0.45)
    assert entry.corrupt_regions
    assert any(r.region_type == "header" for r in entry.corrupt_regions)


def test_build_corruption_manifest(tmp_dir):
    corrupted = os.path.join(tmp_dir, "corrupted")
    os.makedirs(corrupted)
    path = os.path.join(corrupted, "recovered_1.jpeg")
    with open(path, "wb") as f:
        f.write(b"\x00" * 64 + b"\xff\xd8\xff\xe0" + b"\x00" * 100)

    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    manifest = manager.build_corruption_manifest(tmp_dir)
    assert len(manifest.entries) == 1
    manifest_path = os.path.join(tmp_dir, "corruption_manifest.json")
    assert os.path.exists(manifest_path)
    with open(manifest_path) as f:
        data = json.load(f)
    assert data["version"] == "1"
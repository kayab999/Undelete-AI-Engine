"""Tests for post-audit modular fixes."""

import json
import os
import tempfile
import shutil
from unittest.mock import MagicMock, patch

import pytest

from src.services.manager import UndeletionManager, RECOVER_RESPONSE_FILENAME
from src.models.ipc_contracts import RecoverResponse, RecoveredFileEntry
from src.utils.reporter import ForensicReporter


@pytest.fixture
def tmp_dir():
    d = tempfile.mkdtemp()
    yield d
    if os.path.exists(d):
        shutil.rmtree(d)


def test_recover_response_persisted_and_reloadable(tmp_dir):
    corrupted = os.path.join(tmp_dir, "corrupted")
    os.makedirs(corrupted)
    with open(os.path.join(corrupted, "bad.jpg"), "wb") as f:
        f.write(b"\x00" * 64)

    response = RecoverResponse(
        healthy_count=0,
        corrupted_count=1,
        unrecoverable_count=0,
        output_dir=tmp_dir,
        manifest_path=os.path.join(tmp_dir, "corruption_manifest.json"),
        files=[
            RecoveredFileEntry(
                filename="bad.jpg",
                type="jpeg",
                integrity=0.45,
                bucket="corrupted",
                path=os.path.join(corrupted, "bad.jpg"),
            )
        ],
    )

    writer = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    writer._save_recover_response(tmp_dir, response)

    assert os.path.exists(os.path.join(tmp_dir, RECOVER_RESPONSE_FILENAME))

    reader = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    listing = reader.list_recovered_files(tmp_dir)
    assert len(listing.corrupted) == 1
    assert listing.corrupted[0].integrity == 0.45
    assert listing.corrupted[0].file_type == "jpeg"


def test_get_recovery_report_reads_image_sha256(tmp_dir):
    audit = {
        "session": {"image_sha256": "abc123deadbeef"},
        "findings": {"recovered_files": []},
    }
    with open(os.path.join(tmp_dir, "recovery_audit.json"), "w") as f:
        json.dump(audit, f)

    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    report = manager.get_recovery_report(tmp_dir)
    assert report.source_image_hash == "abc123deadbeef"


def test_forensic_reporter_includes_bucket():
    reporter = ForensicReporter("/img.img", "hash", "/out")
    reporter.add_finding("f.jpg", "jpeg", 0.9, 1024, bucket="healthy")
    assert reporter.data["findings"]["recovered_files"][0]["bucket"] == "healthy"
"""Tests for post-audit modular fixes."""

import json
import os
import tempfile
import shutil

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


def test_singleton_noise_fragments_are_emitted(tmp_dir):
    """DBSCAN noise (single-block) must still reassemble; write if evidence passes."""
    manager = UndeletionManager(classifier_path="nonexistent.pth", sequencer_path="nonexistent.pth")
    manager.output_dir = tmp_dir
    frag_dir = os.path.join(tmp_dir, ".fragments", "text")
    os.makedirs(frag_dir)
    # One isolated block — with min_samples=2 this is DBSCAN noise (cid=-1).
    # Varied printable body so candidate_evidence does not treat it as orphan bait.
    payload = (
        b"UNDELETION_SINGLETON_MARKER\n"
        b"The quick brown fox jumps over the lazy dog.\n" * 8
    )
    with open(os.path.join(frag_dir, "42.bin"), "wb") as f:
        f.write(payload[:512].ljust(512, b"\x00"))
    manager.active_groups = {name: [] for name in manager.class_map.values()}
    manager.active_groups["text"] = [42]

    response = manager.run_reassembly(tmp_dir, use_genetic=False)
    written = response.healthy_count + response.corrupted_count + response.unrecoverable_count
    reject_path = os.path.join(tmp_dir, "candidate_rejections.json")
    # Singleton must not vanish silently: either a recovered file or an audited rejection
    assert written >= 1 or os.path.isfile(reject_path)
    if written >= 1:
        names = [e.filename for e in response.files]
        assert any("noise" in n or "text" in n for n in names)
        assert all(n.startswith("recovered_") for n in names)
        assert len(names) == len(set(names))
    else:
        rejections = json.loads(open(reject_path, encoding="utf-8").read())
        assert int(rejections.get("count") or 0) >= 1
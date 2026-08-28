"""GA-003 / GA-005 / GA-006 — real-path tests for ledger closes.

Each test exercises the genuine production code path that the GA item claims,
so a GA-close survives re-verification (no aspirational verify commands).
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from src.utils.clusterer import FragmentClusterer
from src.services.scan_service import ScanService


# ── GA-003: untrained FragmentEmbedder must fall back to physical runs ─────

def test_clusterer_physical_run_fallback_without_weights():
    """No model path → fallback taken (no embedder); contiguous indices grouped, gaps split.

    The contiguity grouping is the observable that distinguishes the fallback path
    from the embedder/DBSCAN path: physical runs group strictly by disk adjacency.
    """
    c = FragmentClusterer(model_path=None)
    assert c._use_embedder is False
    assert c.embedder is None

    blocks = [b"x" * 8 for _ in range(5)]
    runs = c.cluster(blocks, indices=[0, 1, 2, 5, 6])

    # [0,1,2] and [5,6] are two contiguous runs — fallback semantics, not DBSCAN/embedder
    flattened = sorted(i for run in runs.values() for i in run)
    assert flattened == [0, 1, 2, 3, 4]
    assert len(runs) == 2
    # Physical-run marker: gap at index 3 splits into exactly two runs aligned to indices
    assert sorted(sorted(r) for r in runs.values()) == [[0, 1, 2], [3, 4]]


def test_clusterer_physical_run_fallback_invalid_weight_file():
    """A bad/missing weights path must degrade to physical runs, not random Conv1d."""
    c = FragmentClusterer(model_path="/nonexistent/weights.pth")
    assert c._use_embedder is False
    assert c.embedder is None

    runs = c.cluster([b"z" * 8], indices=[0])
    assert runs == {0: [0]}


# ── GA-005: fragment store writes are atomic ───────────────────────────────

class _FragManager:
    def __init__(self, out):
        self.output_dir = str(out)
        self.session = self


def test_scan_fragment_save_is_atomic(tmp_path):
    """_save_fragment writes via atomic helper; no partial/temp residue on normal write."""
    mgr = _FragManager(tmp_path)
    scan = ScanService(mgr)  # type: ignore[arg-type]
    path = tmp_path / ".fragments" / "text" / "3.bin"

    n = scan._save_fragment("text", 3, b"EVIDENCE")
    assert n == len(b"EVIDENCE")
    assert path.read_bytes() == b"EVIDENCE"
    assert list(tmp_path.rglob(".*.tmp")) == []


def test_scan_fragment_save_aborts_on_output_missing(tmp_path):
    """Return 0 (skip) when no output dir is configured — never partial write."""
    mgr = SimpleNamespace(output_dir=None, session=None)
    scan = ScanService(mgr)  # type: ignore[arg-type]
    assert scan._save_fragment("text", 0, b"data") == 0
    assert list(tmp_path.rglob("*.bin")) == []


def test_scan_fragment_failed_writes_preserve_prior_store(tmp_path):
    """A failed fragment write must not destroy already-recovered evidence (GA-005)."""
    from unittest.mock import patch

    mgr = _FragManager(tmp_path)
    scan = ScanService(mgr)  # type: ignore[arg-type]

    # Pre-existing recovered fragment in the store
    prior = tmp_path / ".fragments" / "text" / "1.bin"
    prior.parent.mkdir(parents=True)
    prior.write_bytes(b"PRIOR-EVIDENCE")

    # Simulate replace failure inside the atomic write path
    with patch("src.utils.io_atomic.os.replace", side_effect=OSError("simulated")):
        with pytest.raises(OSError, match="simulated"):
            scan._save_fragment("text", "1", b"NEW")

    # The prior evidence survives; no partial or temp residue anywhere
    assert prior.read_bytes() == b"PRIOR-EVIDENCE"
    assert list(tmp_path.rglob(".*.tmp")) == []
    assert list(tmp_path.rglob("*.bin")) == [prior]


# ── GA-006: structured cluster-truncation audit artifact ───────────────────

def test_reassembly_writes_truncation_audit_artifact(tmp_path, monkeypatch):
    """Truncation during reassembly must persist cluster_truncation_audit.json."""
    import src.services.reassembly_service as rs_mod
    from src.services.reassembly_service import ReassemblyService, RecoverResponse

    monkeypatch.setattr(rs_mod, "MAX_FRAGMENTS", 2)

    out = tmp_path / "out"
    out.mkdir()

    # Minimal but consistent stub manager satisfying _run_reassembly_unlocked.
    class StubRouter:
        def bucket_dir(self, bucket):
            return bucket.value

        def classify(self, score):
            from src.services.triage_router import TriageBucket
            return TriageBucket.HEALTHY

    class StubAudit:
        def _manifest_path(self, output_dir):
            return Path(output_dir) / "recovery_manifest.json"

        def _recover_response_path(self, output_dir):
            return Path(output_dir) / "recover_response.json"

        def build_corruption_manifest(self, *a, **k):
            return None

    manager = SimpleNamespace(
        output_dir=str(out),
        degraded_mode=True,
        reassembler=None,
        active_groups={"text": list(range(5))},
        scan=SimpleNamespace(
            _load_fragment=lambda cls, idx: b"BLOCK%02d" % idx,
        ),
        clusterer=MagicMock(cluster=lambda blocks, indices=None: {-1: list(range(len(blocks)))}),
        triage_router=StubRouter(),
        audit=StubAudit(),
        forensic_reporter=MagicMock(),
        session=SimpleNamespace(_last_recover_response=None),
    )
    manager.triage_router = StubRouter()

    svc = ReassemblyService(manager)  # type: ignore[arg-type]
    resp = svc._run_reassembly_unlocked(str(out))

    assert isinstance(resp, RecoverResponse)
    artifact = Path(out) / "cluster_truncation_audit.json"
    assert artifact.exists()
    payload = json.loads(artifact.read_text())
    assert payload["version"] == "1"
    assert payload["truncated_clusters"] >= 1
    assert payload["max_fragments"] == 2
    assert payload["events"][0]["indices"]

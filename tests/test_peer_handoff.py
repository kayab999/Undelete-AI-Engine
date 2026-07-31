"""Peer handoff pack: definition integrity + peer scoring without CI PhotoRec dep."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

HANDOFF = ROOT / "data" / "peer_handoff" / "peer-handoff-v1"
CASE_PACKS = ROOT / "data" / "case_packs"


def test_peer_handoff_definition_exists():
    defn = json.loads((HANDOFF / "definition.json").read_text(encoding="utf-8"))
    assert defn["handoff_id"] == "peer-handoff-v1"
    assert defn["peer"]["ci_dependency"] is False
    roles = {c["role"] for c in defn["cases"]}
    assert "contiguous_baseline" in roles
    assert "handoff_stress" in roles
    for c in defn["cases"]:
        assert (CASE_PACKS / c["case_id"] / "definition.json").is_file()
    assert "Undeletion is better than PhotoRec" not in " ".join(defn["allowed_claims"])
    assert any("better than PhotoRec" in x for x in defn["forbidden_claims"])


def test_score_peer_marker_attribution_without_photorec():
    """Synthetic candidate with GT marker maps without requiring PhotoRec binary."""
    from scripts.run_peer_handoff import score_peer_against_gt
    from scripts.seal_case_pack import _build_content

    case_id = "txt-header-wipe-contig-v1"
    defn = json.loads((CASE_PACKS / case_id / "definition.json").read_text(encoding="utf-8"))
    original = _build_content(defn["files"][0])
    # Partial carve-like window (skip wiped prefix)
    partial = original[8:350]
    junk = b"\x00" * 100 + b"not a real file" + b"\xff" * 50
    candidates = [
        {
            "bucket": "peer_candidate",
            "path": "x",
            "name": "f0001.txt",
            "rel": "f0001.txt",
            "size": len(partial),
            "sha256": "a" * 64,
            "data": partial,
        },
        {
            "bucket": "peer_candidate",
            "path": "y",
            "name": "f0002.dovecot",
            "rel": "f0002.dovecot",
            "size": len(junk),
            "sha256": "b" * 64,
            "data": junk,
        },
    ]
    score = score_peer_against_gt(case_id, candidates)
    assert score["artifact_metrics"]["candidates_written"] == 2
    assert score["artifact_metrics"]["candidates_mapped_to_gt"] == 1
    assert score["artifact_metrics"]["false_file_count"] == 1
    assert score["per_file"][0]["marker_found"] is True
    assert score["decision_metrics"]["available"] is False


def test_resolve_photorec_optional():
    from scripts.run_peer_handoff import resolve_photorec

    # Must not crash; may return None in CI without binary
    path = resolve_photorec(None)
    if path is not None:
        assert path.is_file()


@pytest.mark.integration
def test_handoff_latest_snapshot_if_present():
    """If a local handoff run was recorded, gates must be honest."""
    latest = HANDOFF / "results" / "handoff_latest.json"
    if not latest.is_file():
        pytest.skip("handoff_latest.json not present")
    payload = json.loads(latest.read_text(encoding="utf-8"))
    assert payload["handoff_id"] == "peer-handoff-v1"
    assert "forbidden_claims" in payload
    gates = payload["quality_gates"]
    # Snapshot may be from a prior machine; only soft-check structure
    assert "phase_violation_count_all_zero" in gates
    assert "peer_cases_scored" in gates
    for claim in payload.get("forbidden_claims", []):
        assert "better than PhotoRec" in claim or "instead of" in claim or "more files" in claim or "File count" in claim

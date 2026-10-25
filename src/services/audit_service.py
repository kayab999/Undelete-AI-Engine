"""
Phase service extracted from UndeletionManager (behavior-preserving split).
Accesses session state via self.m (UndeletionManager facade).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

from src.models.ipc_contracts import (
    RecoveredFileEntry,
    CorruptionManifest,
    FileListingResponse,
    FileListingEntry,
    RecoveryReport,
)
from src.utils.security import (
    validate_output_path,
)
from src.utils.io_atomic import write_text_atomic
from src.services.phase_common import (
    MANIFEST_FILENAME,
    RECOVER_RESPONSE_FILENAME,
)

if TYPE_CHECKING:
    from src.services.manager import UndeletionManager


class AuditService:
    """Phase implementation; session state lives on self.m (via RecoverySession)."""

    def __init__(self, manager: UndeletionManager):
        self.m = manager
        self.session = getattr(manager, "session", manager)

    def manifest_path(self, output_dir: str) -> Path:
        return Path(output_dir) / MANIFEST_FILENAME

    def _manifest_path(self, output_dir: str) -> Path:
        return self.manifest_path(output_dir)

    def recover_response_path(self, output_dir: str) -> Path:
        return Path(output_dir) / RECOVER_RESPONSE_FILENAME

    def _recover_response_path(self, output_dir: str) -> Path:
        return self.recover_response_path(output_dir)

    def _file_metadata_by_name(self, output_dir: str) -> dict[str, RecoveredFileEntry]:
        response = self.m.reassembly.get_recover_response(output_dir)
        if not response:
            return {}
        return {f.filename: f for f in response.files}

    def build_corruption_manifest(
        self,
        output_dir: str,
        include_unrecoverable: bool = False,
    ) -> CorruptionManifest:
        """Build or refresh corruption_manifest.json from repair candidate buckets."""
        safe_output = validate_output_path(output_dir)
        buckets = ["corrupted"]
        if include_unrecoverable:
            buckets.append("unrecoverable")
        meta_by_name = self._file_metadata_by_name(safe_output)
        entries = []
        for bucket in buckets:
            bucket_dir = Path(safe_output) / bucket
            bucket_meta = [
                {"filename": name, "type": entry.type, "integrity": entry.integrity}
                for name, entry in meta_by_name.items()
                if entry.bucket == bucket
            ]
            entries.extend(self.m.diagnostics.build_manifest_entries(bucket_dir, bucket_meta))
        manifest = CorruptionManifest(version="1", output_dir=safe_output, entries=entries)
        manifest_path = self._manifest_path(safe_output)
        write_text_atomic(manifest_path, manifest.model_dump_json(indent=2))
        return manifest

    def get_corruption_manifest(self, output_dir: str) -> CorruptionManifest:
        """Read existing manifest or build if missing."""
        safe_output = validate_output_path(output_dir)
        manifest_path = self._manifest_path(safe_output)
        if manifest_path.exists():
            with open(manifest_path) as f:
                return CorruptionManifest.model_validate_json(f.read())
        return self.build_corruption_manifest(safe_output)

    def list_recovered_files(self, output_dir: str) -> FileListingResponse:
        """List files in all triage and resurrection buckets."""
        safe_output = validate_output_path(output_dir)
        base = Path(safe_output)
        response = FileListingResponse(output_dir=safe_output)

        bucket_map = {
            "healthy": response.healthy,
            "corrupted": response.corrupted,
            "unrecoverable": response.unrecoverable,
            "resurrected": response.resurrected,
            "still_broken": response.still_broken,
        }
        meta = self._file_metadata_by_name(safe_output)

        for bucket_name, target_list in bucket_map.items():
            bucket_dir = base / bucket_name
            if not bucket_dir.exists():
                continue
            for path in sorted(bucket_dir.iterdir()):
                if not path.is_file():
                    continue
                m = meta.get(path.name)
                target_list.append(
                    FileListingEntry(
                        filename=path.name,
                        path=str(path),
                        bucket=bucket_name,
                        file_type=m.type if m else path.suffix.lstrip("."),
                        integrity=m.integrity if m else 0.0,
                    )
                )
        return response

    def get_recovery_report(self, output_dir: str) -> RecoveryReport:
        """Aggregate forensic audit for agent consumption."""
        safe_output = validate_output_path(output_dir)
        listing = self.list_recovered_files(safe_output)
        audit_path = Path(safe_output) / "recovery_audit.json"
        source_hash = None
        if audit_path.exists():
            with open(audit_path) as f:
                audit = json.load(f)
                source_hash = audit.get("session", {}).get("image_sha256")

        return RecoveryReport(
            output_dir=safe_output,
            source_image_hash=source_hash,
            healthy_count=len(listing.healthy),
            corrupted_count=len(listing.corrupted),
            unrecoverable_count=len(listing.unrecoverable),
            resurrected_count=len(listing.resurrected),
            still_broken_count=len(listing.still_broken),
            manifest_path=str(self._manifest_path(safe_output)),
            audit_path=str(audit_path) if audit_path.exists() else None,
        )


"""Diagnostic engine for corrupted recovered files."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from src.models.ipc_contracts import CorruptRegion, ManifestEntry
from src.utils.validators import get_validator

# Known magic-byte signatures per format
_MAGIC = {
    "jpeg": (b"\xff\xd8\xff", "Missing or corrupt JPEG SOI marker (FFD8FF)"),
    "png": (b"\x89PNG\r\n\x1a\n", "Missing or corrupt PNG signature"),
    "zip": (b"PK\x03\x04", "Missing or corrupt ZIP local file header (PK\\x03\\x04)"),
    "docx": (b"PK\x03\x04", "Missing or corrupt DOCX/ZIP container header"),
    "mp4": (b"", "MP4 structure may be truncated or missing ftyp/moov atoms"),
}


class DiagnosticEngine:
    """Produce structured diagnostics for files in the corrupted bucket."""

    def diagnose_file(self, file_path: Path, file_type: str, integrity: float) -> ManifestEntry:
        data = file_path.read_bytes()
        regions = self._find_corrupt_regions(data, file_type)
        hints = [r.description for r in regions if r.description]
        if not hints and integrity < 0.85:
            hints.append(f"Low integrity score ({integrity:.2f}) without identifiable magic-byte damage")

        return ManifestEntry(
            source_path=str(file_path),
            file_type=file_type,
            integrity=integrity,
            size_bytes=len(data),
            corrupt_regions=regions,
            damage_hints=hints,
        )

    def _find_corrupt_regions(self, data: bytes, file_type: str) -> List[CorruptRegion]:
        regions: List[CorruptRegion] = []
        magic_info = _MAGIC.get(file_type)

        if magic_info and magic_info[0]:
            expected, desc = magic_info
            if len(data) < len(expected) or data[: len(expected)] != expected:
                regions.append(
                    CorruptRegion(
                        offset=0,
                        length=min(len(expected), max(len(data), 1)),
                        region_type="header",
                        description=desc,
                    )
                )

        if len(data) < 100:
            regions.append(
                CorruptRegion(
                    offset=0,
                    length=len(data),
                    region_type="truncated",
                    description=f"File suspiciously small ({len(data)} bytes)",
                )
            )

        validator = get_validator(file_type)
        if validator and data:
            score = validator.validate(data)
            if score < 0.5 and not regions:
                regions.append(
                    CorruptRegion(
                        offset=0,
                        length=min(256, len(data)),
                        region_type="structure",
                        description=f"Validator score {score:.2f} indicates structural damage",
                    )
                )

        return regions

    def build_manifest_entries(
        self, corrupted_dir: Path, file_entries: Optional[List[dict]] = None
    ) -> List[ManifestEntry]:
        entries: List[ManifestEntry] = []
        if not corrupted_dir.exists():
            return entries

        meta_by_name = {}
        if file_entries:
            for fe in file_entries:
                meta_by_name[fe.get("filename", "")] = fe

        for path in sorted(corrupted_dir.iterdir()):
            if not path.is_file():
                continue
            meta = meta_by_name.get(path.name, {})
            file_type = meta.get("type", path.suffix.lstrip(".") or "text")
            integrity = float(meta.get("integrity", 0.0))
            entries.append(self.diagnose_file(path, file_type, integrity))
        return entries
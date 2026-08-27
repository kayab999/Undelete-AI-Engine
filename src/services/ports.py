"""
Ports for RecoverySession — fragment and artifact stores.

These are thin abstractions so services depend on Session/ports, not on
UndeletionManager internals. Behavior-preserving: default impls delegate
to the filesystem layout used by the existing pipeline.

FragmentStore: .fragments/<class>/<block>.bin
ArtifactStore: recover_response.json, corruption_manifest.json, etc.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, Optional

from src.models.ipc_contracts import RecoverResponse
from src.utils.io_atomic import write_atomic, write_text_atomic


class FragmentStore(Protocol):
    def save(self, class_name: str, block_idx: int, data: bytes) -> int: ...
    def load(self, class_name: str, block_idx: int) -> bytes: ...
    def recount(self) -> tuple[int, int]: ...


class ArtifactStore(Protocol):
    def save_recover_response(self, output_dir: str, response: RecoverResponse) -> None: ...
    def load_recover_response(self, output_dir: str) -> Optional[RecoverResponse]: ...


class FilesystemFragmentStore:
    """Filesystem-backed fragment store under <output_dir>/.fragments/."""

    def __init__(self, output_dir: str | Path, session=None):
        self.output_dir = Path(output_dir)
        self.session = session

    def _path(self, class_name: str, block_idx: int) -> Path:
        if not self.output_dir:
            raise ValueError("FragmentStore: output_dir not set")
        return self.output_dir / ".fragments" / class_name / f"{block_idx}.bin"

    def save(self, class_name: str, block_idx: int, data: bytes) -> int:
        p = self._path(class_name, block_idx)
        write_atomic(p, data)
        return len(data)

    def load(self, class_name: str, block_idx: int) -> bytes:
        p = self._path(class_name, block_idx)
        if p.exists():
            d = p.read_bytes()
            return d
        return b""

    def recount(self) -> tuple[int, int]:
        root = self.output_dir / ".fragments"
        cnt = 0
        total = 0
        if not root.exists():
            return 0, 0
        for f in root.rglob("*.bin"):
            try:
                total += f.stat().st_size
                cnt += 1
            except OSError:
                continue
        return cnt, total


class FilesystemArtifactStore:
    """Filesystem artifact store for recover_response / manifest."""

    def save_recover_response(self, output_dir: str, response: RecoverResponse) -> None:
        # Use same filename as AuditService to keep single source of truth
        p = Path(output_dir) / "recover_response.json"
        write_text_atomic(p, response.model_dump_json(indent=2))

    def load_recover_response(self, output_dir: str) -> Optional[RecoverResponse]:
        p = Path(output_dir) / "recover_response.json"
        if not p.exists():
            return None
        return RecoverResponse.model_validate_json(p.read_text())

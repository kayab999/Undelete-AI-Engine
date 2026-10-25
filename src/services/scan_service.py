"""
Phase service extracted from UndeletionManager (behavior-preserving split).
Accesses session state via self.m (UndeletionManager facade).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from pathlib import Path
from typing import Callable, Optional, TYPE_CHECKING

from src.config import MIN_FREE_DISK_MB
from src.utils.pipeline import ProcessingPipeline
from src.utils.reporter import ScanReporter, map_from_checkpoint, map_to_checkpoint
from src.utils.logger import logger
from src.services.metadata_scraper import MFTScraper
from src.utils.security import (
    validate_output_path,
    validate_read_path,
    validate_checkpoint_path,
)
from src.utils.io_atomic import write_atomic, write_text_atomic
from src.services.phase_common import (
    CLASS_MAP,
    optional_output_lock,
)

if TYPE_CHECKING:
    from src.services.manager import UndeletionManager


class ScanService:
    """Phase implementation; session state lives on self.m (now via RecoverySession)."""

    def __init__(self, manager: UndeletionManager):
        self.m = manager
        # A1-1: also expose session directly for new code/tests
        self.session = getattr(manager, "session", manager)

    def _get_fragment_path(self, class_name: str, block_idx: int) -> Path | None:
        if not self.m.output_dir:
            return None
        allowed_classes = set(getattr(self.m, "class_map", CLASS_MAP).values())
        if class_name not in allowed_classes:
            raise ValueError(f"Invalid fragment class name: {class_name!r}")
        if isinstance(block_idx, bool):
            raise ValueError(f"Invalid fragment block index: {block_idx!r}")
        try:
            index = int(block_idx)
        except (TypeError, ValueError) as e:
            raise ValueError(f"Invalid fragment block index: {block_idx!r}") from e
        if index < 0 or str(index) != str(block_idx).strip():
            raise ValueError(f"Invalid fragment block index: {block_idx!r}")
        return Path(self.m.output_dir) / ".fragments" / class_name / f"{index}.bin"

    def _save_fragment(self, class_name: str, block_idx: int, data: bytes) -> int:
        """Write fragment bytes atomically; returns number of bytes written (0 if skipped)."""
        path = self._get_fragment_path(class_name, block_idx)
        if not path:
            return 0
        # P2-1: atomic fragments, short .bin → scan incomplete (validated on load)
        write_atomic(path, data)
        return len(data)

    def load_fragment(self, file_type: str, chunk_index: int):
        return self._load_fragment(file_type, chunk_index)

    def _load_fragment(self, class_name: str, block_idx: int) -> bytes:
        path = self._get_fragment_path(class_name, block_idx)
        if path is None:
            raise IOError("No output directory configured for fragment store")
        if path.is_file():
            data = path.read_bytes()
            if not data:
                raise IOError(f"Empty fragment file: {path}")
            return data
        raise IOError(f"Missing fragment {class_name} block {block_idx} (path={path})")

    def run_metadata_scan(self, image_path: str):
        """Scans for filesystem metadata (NTFS MFT) to find deleted file names."""
        safe_image = validate_read_path(str(image_path))
        scraper = MFTScraper(safe_image)
        metadata = scraper.scrape()
        deleted_files = [f for f in metadata if f["is_deleted"]]
        logger.info(f"Metadata scan found {len(deleted_files)} deleted file records.")
        return deleted_files

    def get_image_metadata(self, image_path: str):
        """Returns metadata about the disk image without starting a scan."""
        from src.utils.disk_ops import DiskImageReader

        safe_image = validate_read_path(str(image_path))
        with DiskImageReader(safe_image) as reader:
            return {"total_blocks": reader.total_blocks, "file_size": reader.file_size, "block_size": reader.block_size}

    def run_scan_only(self, image_path: str, columns: int = 64, output_dir: Optional[str] = None) -> str:
        """
        Run the pipeline in scan-only mode and return a visual disk map string.
        Used by the MCP server's scan_disk_image tool.
        """
        self.run_scan(image_path, reporter=ScanReporter(0, columns=columns), output_dir=output_dir)
        return self.get_map_string()

    def run_scan(
        self,
        image_path: str,
        on_progress: Optional[Callable[[int], None]] = None,
        on_fragment: Optional[Callable[[int, int, bytes], None]] = None,
        reporter: Optional[ScanReporter] = None,
        checkpoint_path: Optional[str] = None,
        output_dir: Optional[str] = None,
        *,
        _lock_held: bool = False,
    ):
        """
        Runs only the scanning and triage phase, populating self.m.active_groups (with indices).
        Saves fragments to disk in output_dir/.fragments/

        Acquires the unified output lock unless ``_lock_held`` (caller already holds it).
        """
        image_path = Path(validate_read_path(str(image_path)))
        safe_output = validate_output_path(output_dir or "recovered_files")
        os.makedirs(safe_output, exist_ok=True)

        with optional_output_lock(safe_output, "scan", _lock_held):
            self._run_scan_unlocked(
                image_path,
                on_progress=on_progress,
                on_fragment=on_fragment,
                reporter=reporter,
                checkpoint_path=checkpoint_path,
                output_dir=safe_output,
            )

    def _validate_active_groups(self, raw: object, total_blocks: int) -> dict[str, list[int]]:
        if raw is None:
            return {}
        if not isinstance(raw, dict):
            raise ValueError("checkpoint active_groups must be an object")
        allowed_classes = set(self.m.class_map.values())
        validated: dict[str, list[int]] = {}
        for class_name, indices in raw.items():
            if class_name not in allowed_classes:
                raise ValueError(f"checkpoint invalid fragment class: {class_name!r}")
            if not isinstance(indices, list):
                raise ValueError(f"checkpoint active_groups[{class_name!r}] must be a list")
            cleaned: set[int] = set()
            for index in indices:
                if isinstance(index, bool) or not isinstance(index, int):
                    raise ValueError(
                        f"checkpoint active_groups[{class_name!r}] contains non-integer index"
                    )
                if index < 0 or index >= total_blocks:
                    raise ValueError(
                        f"checkpoint active_groups[{class_name!r}] index {index} "
                        f"outside image bounds [0, {total_blocks})"
                    )
                cleaned.add(index)
            validated[class_name] = sorted(cleaned)
        return validated

    def _restore_reporter_map(self, ckpt_data: dict, total_blocks: int) -> None:
        if not self.m.reporter or not ckpt_data.get("reporter"):
            return
        try:
            restored = map_from_checkpoint(ckpt_data["reporter"])
        except Exception as e:
            raise IOError(f"Checkpoint reporter map corrupt: {e}") from e
        if len(restored) != total_blocks:
            raise IOError(
                f"Checkpoint reporter map length mismatch: {len(restored)} != {total_blocks}"
            )
        self.m.reporter.map_data = restored

    def _validate_fragment_store(
        self,
        active_groups: dict[str, list[int]],
        output_dir: str,
        *,
        require_all: bool,
    ) -> tuple[int, int]:
        del require_all  # every active index is validated on both resume paths
        expected = sum(len(indices) for indices in active_groups.values())
        count, total_bytes = self._recount_fragments_from_disk(output_dir)
        if count < expected:
            raise IOError(
                f"Checkpoint fragment store incomplete: {count} files for {expected} "
                f"active indices in {output_dir}"
            )
        missing: list[str] = []
        for class_name, indices in active_groups.items():
            for index in indices:
                path = self._get_fragment_path(class_name, index)
                if path is None or not path.is_file():
                    missing.append(str(path))
                    continue
                try:
                    if path.stat().st_size <= 0:
                        missing.append(str(path))
                except OSError:
                    missing.append(str(path))
        if missing:
            raise IOError(
                "Checkpoint fragment store incomplete; missing/empty: "
                + ", ".join(missing[:5])
            )
        return count, total_bytes

    def _compute_image_identity(self, image_path: Path) -> dict:
        """Compute binding fields for checkpoint (sha256, size, blocks).

        Checkpoint resumption is only safe when the binding hash covers the
        entire image. A partial/synthesized hash would let an unrelated image
        or a truncated scan masquerade as resumable, so failures are fatal.
        """
        from src.utils.disk_ops import DiskImageReader

        sha256 = hashlib.sha256()
        try:
            with open(image_path, "rb") as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    sha256.update(chunk)
            file_size = image_path.stat().st_size
            image_hash = sha256.hexdigest()
        except OSError as direct_error:
            try:
                with DiskImageReader(image_path) as reader:
                    file_size = reader.file_size
                    image_hash = reader.calculate_hash("sha256")
            except Exception as reader_error:
                raise IOError(
                    f"Cannot compute image identity for checkpoint binding: {image_path}"
                ) from reader_error
            if not image_hash or image_hash == "disabled":
                raise IOError(
                    f"Cannot compute image identity for checkpoint binding: {image_path}"
                ) from direct_error

        try:
            with DiskImageReader(image_path) as reader:
                total_blocks = reader.total_blocks
                block_size = reader.block_size
        except Exception as e:
            raise IOError(
                f"Cannot determine image layout for checkpoint binding: {image_path}"
            ) from e
        if total_blocks <= 0:
            raise IOError(f"Image has no scanable blocks: {image_path}")
        return {
            "image_path": str(image_path.resolve()) if image_path.exists() else str(image_path),
            "image_sha256": image_hash,
            "image_size": file_size,
            "block_size": block_size,
            "total_blocks": total_blocks,
        }

    def _recount_fragments_from_disk(self, output_dir: str) -> tuple[int, int]:
        """Recount fragment store bytes/count from .fragments/ on disk (P1-2)."""
        fragments_root = Path(output_dir) / ".fragments"
        count = 0
        total = 0
        if not fragments_root.exists():
            return 0, 0
        for p in fragments_root.rglob("*.bin"):
            try:
                stat = p.stat()
                total += stat.st_size
                count += 1
            except OSError:
                continue
        return count, total

    def _run_scan_unlocked(
        self,
        image_path: Path,
        *,
        on_progress: Optional[Callable[[int], None]],
        on_fragment: Optional[Callable[[int, int, bytes], None]],
        reporter: Optional[ScanReporter],
        checkpoint_path: Optional[str],
        output_dir: str,
    ) -> None:
        logger.info(f"Starting scan for image: {image_path}")

        self.m.output_dir = output_dir
        # Ephemeral dirs only — never age-delete triage buckets here
        (Path(self.m.output_dir) / ".scratch").mkdir(parents=True, exist_ok=True)

        # Free-space gate before writing fragments (SF-2)
        usage = shutil.disk_usage(self.m.output_dir)
        min_free = MIN_FREE_DISK_MB * 1024 * 1024
        if usage.free < min_free:
            raise IOError(
                f"Insufficient disk space for scan on {self.m.output_dir}. "
                f"Required free: {MIN_FREE_DISK_MB}MB, Available: {usage.free // (1024 * 1024)}MB"
            )

        # Pre-create fragment directories
        fragments_root = Path(self.m.output_dir) / ".fragments"
        fragments_root.mkdir(parents=True, exist_ok=True)
        for class_name in self.m.class_map.values():
            (fragments_root / class_name).mkdir(parents=True, exist_ok=True)

        # Resolve caps from config (GA-002: manager shims retired)
        from src import config as _cfg

        cap_mb = _cfg.MAX_FRAGMENT_STORE_MB
        cap_count = _cfg.MAX_FRAGMENT_COUNT
        max_fragment_bytes = cap_mb * 1024 * 1024 if cap_mb > 0 else None
        max_fragment_count = cap_count if cap_count > 0 else None

        # Image identity for checkpoint binding (P2-3)
        identity = self._compute_image_identity(image_path)
        chunk_size_for_ckpt = 1024  # default; will be updated to pipeline chunk_size if known
        # Will be refined after pipeline creation

        pipeline = ProcessingPipeline(image_path, str(self.m.classifier_path))
        chunk_size_for_ckpt = pipeline.chunk_size

        if reporter:
            from src.utils.disk_ops import DiskImageReader

            with DiskImageReader(image_path) as reader:
                reporter.total_blocks = reader.total_blocks
                reporter.map_data = bytearray(reader.total_blocks)
            self.m.reporter = reporter
        # else keep existing reporter if any, but GUI scans need checkpoint even without reporter

        self.m.active_groups = {name: [] for name in self.m.class_map.values()}
        start_block = 0
        fragment_count = 0
        fragment_bytes = 0
        seen_active: set[int] = set()

        if checkpoint_path:
            safe_checkpoint = validate_checkpoint_path(checkpoint_path)
        else:
            safe_checkpoint = None

        if safe_checkpoint and os.path.exists(safe_checkpoint):
            try:
                with open(safe_checkpoint, "r", encoding="utf-8") as f:
                    ckpt_data = json.load(f)
            except (json.JSONDecodeError, ValueError, OSError) as e:
                logger.error("Corrupt checkpoint file at %s: %s", safe_checkpoint, e)
                raise IOError(
                    f"Checkpoint corrupt or unparseable: {safe_checkpoint}. "
                    "Refusing to resume. Remove or fix the checkpoint file before rescanning."
                ) from e

            try:
                if not isinstance(ckpt_data, dict):
                    raise ValueError("checkpoint root must be an object")
                version = ckpt_data.get("version", 1)
                if isinstance(version, bool) or version not in (1, 2):
                    raise ValueError(f"unsupported checkpoint version {version!r}")

                # A checkpoint is only valid for the exact image it describes.
                # Missing bindings are rejected rather than trusted (legacy
                # checkpoints cannot prove which image they belong to).
                ckpt_sha = ckpt_data.get("image_sha256")
                if not ckpt_sha:
                    raise ValueError("checkpoint missing image_sha256 binding")
                if ckpt_sha != identity["image_sha256"]:
                    raise ValueError(
                        f"Checkpoint image mismatch: expected sha256 {ckpt_sha}, got "
                        f"{identity['image_sha256']} for {image_path}. Refusing to resume "
                        "from foreign checkpoint."
                    )
                for field in ("image_size", "block_size", "total_blocks"):
                    if ckpt_data.get(field) != identity[field]:
                        raise ValueError(
                            f"Checkpoint {field} mismatch: expected {ckpt_data.get(field)!r}, "
                            f"got {identity[field]!r}"
                        )

                total_blocks = identity["total_blocks"]
                validated_groups = self._validate_active_groups(
                    ckpt_data.get("active_groups", {}), total_blocks
                )
                for class_name in self.m.class_map.values():
                    self.m.active_groups[class_name] = validated_groups.get(class_name, [])
                seen_active = {
                    idx for indices in self.m.active_groups.values() for idx in indices
                }

                next_raw = ckpt_data.get("next_block")
                if next_raw is None:
                    legacy_last = ckpt_data.get("last_block", -1)
                    if isinstance(legacy_last, bool) or not isinstance(legacy_last, int):
                        raise ValueError("checkpoint last_block must be an integer")
                    next_raw = legacy_last + 1
                if isinstance(next_raw, bool) or not isinstance(next_raw, int):
                    raise ValueError("checkpoint next_block must be an integer")
                if next_raw < 0 or next_raw > total_blocks:
                    raise ValueError("checkpoint next_block outside image bounds")

                complete_raw = ckpt_data.get("complete", False)
                if not isinstance(complete_raw, bool):
                    raise ValueError("checkpoint complete must be a boolean")
                complete_flag = complete_raw
                if complete_flag and next_raw != total_blocks:
                    raise ValueError(
                        "checkpoint claims complete but next_block is not the image end"
                    )

                self._restore_reporter_map(ckpt_data, total_blocks)

                if complete_flag:
                    fragment_count, fragment_bytes = self._validate_fragment_store(
                        self.m.active_groups, output_dir, require_all=True
                    )
                    if max_fragment_count is not None and fragment_count > max_fragment_count:
                        raise IOError(
                            f"Checkpoint fragment store exceeds count cap "
                            f"({fragment_count} > {max_fragment_count})"
                        )
                    if max_fragment_bytes is not None and fragment_bytes > max_fragment_bytes:
                        raise IOError(
                            f"Checkpoint fragment store exceeds size cap "
                            f"({fragment_bytes} > {max_fragment_bytes})"
                        )
                    logger.info(
                        "Checkpoint indicates complete scan (%s blocks); verified %s "
                        "fragment(s), %s byte(s). Skipping scan.",
                        total_blocks,
                        fragment_count,
                        fragment_bytes,
                    )
                    self._save_state(
                        safe_checkpoint,
                        last_block=total_blocks - 1 if total_blocks else 0,
                        active_groups=self.m.active_groups,
                        reporter=self.m.reporter,
                        image_identity=identity,
                        chunk_size=chunk_size_for_ckpt,
                        complete=True,
                        next_block=total_blocks,
                    )
                    return

                start_block = next_raw
                # Legacy checkpoints may include a seen set. Use it only to
                # find the first hole; do not copy it forward into new state.
                legacy_seen = ckpt_data.get("seen_blocks")
                if isinstance(legacy_seen, list):
                    seen_prefix = {i for i in legacy_seen if isinstance(i, int)}
                    frontier = 0
                    while frontier in seen_prefix:
                        frontier += 1
                    start_block = min(start_block, frontier)

                fragment_count, fragment_bytes = self._validate_fragment_store(
                    self.m.active_groups, output_dir, require_all=False
                )
                if max_fragment_count is not None and fragment_count > max_fragment_count:
                    raise IOError(
                        f"Checkpoint fragment store exceeds count cap "
                        f"({fragment_count} > {max_fragment_count})"
                    )
                if max_fragment_bytes is not None and fragment_bytes > max_fragment_bytes:
                    raise IOError(
                        f"Checkpoint fragment store exceeds size cap "
                        f"({fragment_bytes} > {max_fragment_bytes})"
                    )

                logger.info(
                    "Resume from checkpoint: start_block=%s next_block=%s groups=%s "
                    "recount count=%s bytes=%s",
                    start_block,
                    next_raw,
                    {k: len(v) for k, v in self.m.active_groups.items()},
                    fragment_count,
                    fragment_bytes,
                )
            except ValueError as e:
                logger.error("Invalid checkpoint at %s: %s", safe_checkpoint, e)
                raise IOError(
                    f"Checkpoint invalid or unparseable: {safe_checkpoint}: {e}"
                ) from e

        processed_count = 0
        checkpoint_interval = int(os.getenv("UNDELETE_CHECKPOINT_INTERVAL", 10000))
        current_next_block = start_block

        for original_idx, label, block_bytes in pipeline.run(start_block=start_block):
            # Pipeline yields in strict block order. ``seen_active`` only holds
            # fragment indices already restored from a checkpoint, so a legacy
            # hole rescan cannot duplicate an active fragment.
            is_duplicate = original_idx in seen_active

            if self.m.reporter and not is_duplicate:
                self.m.reporter.update(original_idx, label)

            if label in self.m.class_map and not is_duplicate:
                class_name = self.m.class_map[label]
                payload = block_bytes or b""
                if max_fragment_count is not None and fragment_count + 1 > max_fragment_count:
                    msg = (
                        f"Fragment count cap exceeded ({cap_count}). "
                        f"Aborting scan at block {original_idx}. "
                        f"Raise UNDELETE_MAX_FRAGMENT_COUNT or reduce scan scope."
                    )
                    logger.error(msg)
                    raise IOError(msg)
                if max_fragment_bytes is not None and fragment_bytes + len(payload) > max_fragment_bytes:
                    msg = (
                        f"Fragment store cap exceeded ({cap_mb}MB). "
                        f"Aborting scan at block {original_idx} "
                        f"(stored≈{fragment_bytes // (1024 * 1024)}MB). "
                        f"Raise UNDELETE_MAX_FRAGMENT_MB or free disk space."
                    )
                    logger.error(msg)
                    raise IOError(msg)

                self.m.active_groups[class_name].append(original_idx)
                written = self._save_fragment(class_name, original_idx, payload)
                fragment_bytes += written
                fragment_count += 1
                seen_active.add(original_idx)

            if on_fragment and not is_duplicate:
                on_fragment(original_idx, label, block_bytes)

            current_next_block = original_idx + 1
            processed_count += 1
            if processed_count % 100000 == 0:
                logger.info(f"Scan progress: {original_idx} blocks processed...")

            if on_progress and processed_count % 100 == 0:
                on_progress(100)

            if safe_checkpoint and processed_count % checkpoint_interval == 0:
                self._save_state(
                    safe_checkpoint,
                    last_block=original_idx,
                    active_groups=self.m.active_groups,
                    reporter=self.m.reporter,
                    image_identity=identity,
                    chunk_size=chunk_size_for_ckpt,
                    complete=False,
                    next_block=current_next_block,
                )

        # Terminal checkpoint always — even without reporter (P0-2)
        if safe_checkpoint:
            self._save_state(
                safe_checkpoint,
                last_block=identity["total_blocks"] - 1 if identity["total_blocks"] else 0,
                active_groups=self.m.active_groups,
                reporter=self.m.reporter,
                image_identity=identity,
                chunk_size=chunk_size_for_ckpt,
                complete=True,
                next_block=identity["total_blocks"],
            )

        logger.info(
            "Scan fragment store: count=%s bytes=%s (caps: mb=%s count=%s)",
            fragment_count,
            fragment_bytes,
            cap_mb,
            cap_count or "none",
        )

    def get_map_string(self) -> str:
        return self.m.reporter.get_progress_string() if self.m.reporter else "No scan data."

    def _save_state(
        self,
        checkpoint_path: str,
        last_block: int,
        active_groups: dict,
        reporter=None,
        *,
        image_identity: dict | None = None,
        chunk_size: int | None = None,
        complete: bool = False,
        seen_blocks: set[int] | None = None,
        next_block: int | None = None,
    ):
        """Saves current recovery progress to a JSON file atomically."""
        safe_checkpoint = validate_checkpoint_path(checkpoint_path)
        # Backward compatible last_block kept, plus new binding fields
        state: dict = {
            "last_block": last_block,
            "active_groups": active_groups,
            "reporter": (
                map_to_checkpoint(reporter.map_data)
                if reporter and hasattr(reporter, "map_data")
                else None
            ),
            "timestamp": time.time(),
            "complete": bool(complete),
        }
        # New fields for forensic completeness (P0-1, P2-3)
        if image_identity is not None:
            state.update(
                {
                    "image_path": image_identity.get("image_path"),
                    "image_sha256": image_identity.get("image_sha256"),
                    "image_size": image_identity.get("image_size"),
                    "block_size": image_identity.get("block_size"),
                    "total_blocks": image_identity.get("total_blocks"),
                }
            )
        if chunk_size is not None:
            state["chunk_size"] = chunk_size
        if next_block is not None:
            state["next_block"] = int(next_block)
        else:
            # For backward compat, derive next_block as last_block+1
            try:
                state["next_block"] = int(last_block) + 1
            except Exception:
                state["next_block"] = 0
        # ``seen_blocks`` was O(total blocks) and produced multi-hundred-MB
        # checkpoints.  ``next_block`` is the contiguous frontier; active
        # fragments provide deduplication on resume.  Keep the parameter for
        # API compatibility but never serialize the set.
        del seen_blocks
        state["version"] = 2
        try:
            write_text_atomic(safe_checkpoint, json.dumps(state, indent=4))
        except Exception as e:
            logger.error(f"Failed to save checkpoint: {e}")
            # P2-2: checkpoint write failures must fail the scan, not swallow
            raise IOError(f"Checkpoint write failed for {safe_checkpoint}: {e}") from e

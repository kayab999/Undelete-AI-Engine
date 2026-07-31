"""
Phase service extracted from UndeletionManager (behavior-preserving split).
Accesses session state via self.m (UndeletionManager facade).
"""
from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path
from typing import Callable, Optional, TYPE_CHECKING

from src.config import (
    MIN_FREE_DISK_MB,
    MAX_FRAGMENT_STORE_MB,
    MAX_FRAGMENT_COUNT,
)
from src.utils.pipeline import ProcessingPipeline
from src.utils.reporter import ScanReporter
from src.utils.logger import logger
from src.services.metadata_scraper import MFTScraper
from src.utils.security import (
    validate_output_path,
    validate_read_path,
    validate_checkpoint_path,
)
from src.utils.io_atomic import write_text_atomic
from src.services.phase_common import (
    optional_output_lock,
)

if TYPE_CHECKING:
    from src.services.manager import UndeletionManager


class ScanService:
    """Phase implementation; session state lives on self.m."""

    def __init__(self, manager: UndeletionManager):
        self.m = manager

    def _get_fragment_path(self, class_name: str, block_idx: int) -> Path:
        if not self.m.output_dir:
            return None
        return Path(self.m.output_dir) / ".fragments" / class_name / f"{block_idx}.bin"

    def _save_fragment(self, class_name: str, block_idx: int, data: bytes) -> int:
        """Write fragment bytes; returns number of bytes written (0 if skipped)."""
        path = self._get_fragment_path(class_name, block_idx)
        if not path:
            return 0
        path.write_bytes(data)
        return len(data)

    def _load_fragment(self, class_name: str, block_idx: int) -> bytes:
        path = self._get_fragment_path(class_name, block_idx)
        if path and path.exists():
            data = path.read_bytes()
            if not data:
                logger.warning("Empty fragment file: %s", path)
            return data
        logger.warning("Missing fragment %s block %s (path=%s)", class_name, block_idx, path)
        return b""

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

        # Resolve caps via manager module so tests can monkeypatch src.services.manager.*
        import src.services.manager as _mgr_mod

        cap_mb = getattr(_mgr_mod, "MAX_FRAGMENT_STORE_MB", MAX_FRAGMENT_STORE_MB)
        cap_count = getattr(_mgr_mod, "MAX_FRAGMENT_COUNT", MAX_FRAGMENT_COUNT)
        max_fragment_bytes = cap_mb * 1024 * 1024 if cap_mb > 0 else None
        max_fragment_count = cap_count if cap_count > 0 else None
        fragment_bytes = 0
        fragment_count = 0

        pipeline = ProcessingPipeline(image_path, str(self.m.classifier_path))

        if reporter:
            from src.utils.disk_ops import DiskImageReader

            with DiskImageReader(image_path) as reader:
                reporter.total_blocks = reader.total_blocks
                reporter.map_data = bytearray(reader.total_blocks)
            self.m.reporter = reporter

        self.m.active_groups = {name: [] for name in self.m.class_map.values()}
        start_block = 0

        if checkpoint_path:
            safe_checkpoint = validate_checkpoint_path(checkpoint_path)
        else:
            safe_checkpoint = None

        if safe_checkpoint and os.path.exists(safe_checkpoint):
            with open(safe_checkpoint, "r") as f:
                ckpt_data = json.load(f)
                if self.m.reporter and "reporter" in ckpt_data and ckpt_data["reporter"]:
                    raw = ckpt_data["reporter"]["map_data"]
                    if isinstance(raw, list):
                        if raw and isinstance(raw[0], str):
                            from src.utils.reporter import _CHAR_TO_MAP, MAP_UNKNOWN

                            self.m.reporter.map_data = bytearray(_CHAR_TO_MAP.get(c, MAP_UNKNOWN) for c in raw)
                        else:
                            self.m.reporter.map_data = bytearray(raw)
                for class_name, indices in ckpt_data["active_groups"].items():
                    self.m.active_groups[class_name] = indices
                start_block = ckpt_data.get("last_block", 0)

        processed_count = 0
        checkpoint_interval = int(os.getenv("UNDELETE_CHECKPOINT_INTERVAL", 10000))

        for original_idx, label, block_bytes in pipeline.run(start_block=start_block):
            if self.m.reporter:
                self.m.reporter.update(original_idx, label)

            if label in self.m.class_map:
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

            if on_fragment:
                on_fragment(original_idx, label, block_bytes)

            processed_count += 1
            if processed_count % 100000 == 0:
                logger.info(f"Scan progress: {original_idx} blocks processed...")

            if on_progress and processed_count % 100 == 0:
                on_progress(100)

            if safe_checkpoint and processed_count % checkpoint_interval == 0:
                self._save_state(safe_checkpoint, original_idx, self.m.active_groups, self.m.reporter)

        if self.m.reporter and safe_checkpoint:
            self._save_state(safe_checkpoint, self.m.reporter.total_blocks, self.m.active_groups, self.m.reporter)

        logger.info(
            "Scan fragment store: count=%s bytes=%s (caps: mb=%s count=%s)",
            fragment_count,
            fragment_bytes,
            cap_mb,
            cap_count or "none",
        )

    def get_map_string(self) -> str:
        return self.m.reporter.get_progress_string() if self.m.reporter else "No scan data."

    def _save_state(self, checkpoint_path: str, last_block: int, active_groups: dict, reporter=None):
        """Saves current recovery progress to a JSON file atomically."""
        safe_checkpoint = validate_checkpoint_path(checkpoint_path)
        state = {
            "last_block": last_block,
            "active_groups": active_groups,
            "reporter": {"map_data": list(reporter.map_data)} if reporter else None,
            "timestamp": time.time(),
        }
        try:
            write_text_atomic(safe_checkpoint, json.dumps(state, indent=4))
        except Exception as e:
            logger.error(f"Failed to save checkpoint: {e}")

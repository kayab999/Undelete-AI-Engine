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
from src.utils.reporter import ScanReporter
from src.utils.logger import logger
from src.services.metadata_scraper import MFTScraper
from src.utils.security import (
    validate_output_path,
    validate_read_path,
    validate_checkpoint_path,
)
from src.utils.io_atomic import write_atomic, write_text_atomic
from src.services.phase_common import (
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

    def _get_fragment_path(self, class_name: str, block_idx: int) -> Path:
        if not self.m.output_dir:
            return None
        return Path(self.m.output_dir) / ".fragments" / class_name / f"{block_idx}.bin"

    def _save_fragment(self, class_name: str, block_idx: int, data: bytes) -> int:
        """Write fragment bytes atomically; returns number of bytes written (0 if skipped)."""
        path = self._get_fragment_path(class_name, block_idx)
        if not path:
            return 0
        # P2-1: atomic fragments, short .bin → scan incomplete (validated on load)
        write_atomic(path, data)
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

    def _compute_image_identity(self, image_path: Path) -> dict:
        """Compute binding fields for checkpoint (sha256, size, blocks)."""
        from src.utils.disk_ops import DiskImageReader

        sha256 = hashlib.sha256()
        file_size = 0
        try:
            with open(image_path, "rb") as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    sha256.update(chunk)
            file_size = image_path.stat().st_size
        except Exception as e:
            logger.debug(f"_compute_image_identity direct read failed for {image_path}: {e}")
            # fallback to DiskImageReader hash if direct read fails
            try:
                with DiskImageReader(image_path) as reader:
                    file_size = reader.file_size
                    # DiskImageReader.calculate_hash may be heavy; use empty
                    sha256 = hashlib.sha256(str(file_size).encode())
            except Exception as e2:
                logger.debug(f"_compute_image_identity fallback also failed for {image_path}: {e2}")
        try:
            with DiskImageReader(image_path) as reader:
                total_blocks = reader.total_blocks
                block_size = reader.block_size
        except Exception as e:
            logger.debug(f"_compute_image_identity DiskImageReader failed for {image_path}: {e}")
            total_blocks = 0
            block_size = 512
        return {
            "image_path": str(image_path.resolve()) if image_path.exists() else str(image_path),
            "image_sha256": sha256.hexdigest(),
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
        seen_blocks: set[int] = set()
        is_resume = False
        complete_already = False

        if checkpoint_path:
            safe_checkpoint = validate_checkpoint_path(checkpoint_path)
        else:
            safe_checkpoint = None

        if safe_checkpoint and os.path.exists(safe_checkpoint):
            is_resume = True
            try:
                with open(safe_checkpoint, "r") as f:
                    ckpt_data = json.load(f)
            except (json.JSONDecodeError, ValueError) as e:
                logger.error("Corrupt checkpoint file at %s: %s", safe_checkpoint, e)
                raise IOError(
                    f"Checkpoint corrupt or unparseable: {safe_checkpoint}. "
                    "Refusing to resume. Remove or fix the checkpoint file before rescanning."
                ) from e

            # Bind to image identity if present (P2-3)
            if "image_sha256" in ckpt_data or "image_size" in ckpt_data:
                ckpt_sha = ckpt_data.get("image_sha256")
                ckpt_size = ckpt_data.get("image_size")
                if ckpt_sha and ckpt_sha != identity["image_sha256"]:
                    raise ValueError(
                        f"Checkpoint image mismatch: expected sha256 {ckpt_sha}, got {identity['image_sha256']} for {image_path}. "
                        "Refusing to resume from foreign checkpoint."
                    )
                if ckpt_size is not None and ckpt_size != identity["image_size"]:
                    raise ValueError(
                        f"Checkpoint image size mismatch: expected {ckpt_size}, got {identity['image_size']}. "
                        "Refusing to resume."
                    )
                # Also check block_size/total_blocks if present
                if ckpt_data.get("block_size") and ckpt_data["block_size"] != identity["block_size"]:
                    raise ValueError("Checkpoint block_size mismatch")
                if ckpt_data.get("total_blocks") and ckpt_data["total_blocks"] != identity["total_blocks"]:
                    raise ValueError("Checkpoint total_blocks mismatch")

            # Check complete flag (P0-2) — second scan with complete=true must not skip from mid index
            if ckpt_data.get("complete") is True:
                # If image matches and complete, treat as already finished
                # Verify that we have full coverage; otherwise fall through to resume
                ckpt_next = ckpt_data.get("next_block", ckpt_data.get("last_block", -1) + 1)
                if ckpt_next >= identity["total_blocks"]:
                    complete_already = True
                    logger.info("Checkpoint indicates scan already complete (%s blocks). Skipping scan.", ckpt_next)
                    # Restore active_groups deduplicated and reporter map if present
                    for class_name, indices in ckpt_data.get("active_groups", {}).items():
                        # dedup and sort
                        uniq = sorted(set(indices))
                        self.m.active_groups[class_name] = uniq
                        seen_blocks.update(uniq)
                    if self.m.reporter and "reporter" in ckpt_data and ckpt_data["reporter"]:
                        raw = ckpt_data["reporter"]["map_data"]
                        if isinstance(raw, list):
                            if raw and isinstance(raw[0], str):
                                from src.utils.reporter import _CHAR_TO_MAP, MAP_UNKNOWN

                                self.m.reporter.map_data = bytearray(_CHAR_TO_MAP.get(c, MAP_UNKNOWN) for c in raw)
                            else:
                                self.m.reporter.map_data = bytearray(raw)
                    # Ensure complete checkpoint still written (idempotent)
                    if safe_checkpoint and not ckpt_data.get("complete"):
                        pass
                    if complete_already:
                        # Recount caps and return early — no pipeline run needed
                        cnt, bts = self._recount_fragments_from_disk(output_dir)
                        logger.info("Resume from complete checkpoint: fragments count=%s bytes=%s", cnt, bts)
                        # Still ensure terminal checkpoint is present with complete=true
                        self._save_state(
                            safe_checkpoint,
                            last_block=identity["total_blocks"] - 1 if identity["total_blocks"] else 0,
                            active_groups=self.m.active_groups,
                            reporter=self.m.reporter,
                            image_identity=identity,
                            chunk_size=chunk_size_for_ckpt,
                            complete=True,
                            seen_blocks=seen_blocks,
                        )
                        return

            # Restore reporter map_data if present
            if self.m.reporter and "reporter" in ckpt_data and ckpt_data["reporter"]:
                raw = ckpt_data["reporter"]["map_data"]
                if isinstance(raw, list):
                    if raw and isinstance(raw[0], str):
                        from src.utils.reporter import _CHAR_TO_MAP, MAP_UNKNOWN

                        self.m.reporter.map_data = bytearray(_CHAR_TO_MAP.get(c, MAP_UNKNOWN) for c in raw)
                    else:
                        self.m.reporter.map_data = bytearray(raw)

            # Restore active_groups deduplicated (P0-1)
            for class_name, indices in ckpt_data.get("active_groups", {}).items():
                uniq = sorted(set(indices))
                self.m.active_groups[class_name] = uniq
                seen_blocks.update(uniq)

            # Restore seen_blocks / completed tracking if present
            if "seen_blocks" in ckpt_data and isinstance(ckpt_data["seen_blocks"], list):
                seen_blocks.update(set(ckpt_data["seen_blocks"]))
            elif "completed_chunk_ids" in ckpt_data and isinstance(ckpt_data["completed_chunk_ids"], list):
                # For backward compat, expand chunk ids to block ranges
                cids = set(ckpt_data["completed_chunk_ids"])
                csize = ckpt_data.get("chunk_size", chunk_size_for_ckpt)
                for cid in cids:
                    base = cid * csize
                    for b in range(base, min(base + csize, identity["total_blocks"])):
                        seen_blocks.add(b)
            else:
                # No explicit seen set — infer from active_groups + any inclusive last_block
                # For legacy checkpoints, use last_block/next_block to compute frontier
                pass

            # Determine start_block as contiguous frontier (true prefix) — P0-1
            # Compute smallest missing block from 0 upward that is not in seen_blocks
            # But also respect next_block if present as frontier
            if "next_block" in ckpt_data:
                frontier = int(ckpt_data["next_block"])
                # Ensure frontier is contiguous prefix considering seen_blocks
                # If seen_blocks has gaps before frontier, adjust down to first gap
                # Actually next_block should already be frontier; trust it but verify dedup
                start_block = frontier
                # If seen_blocks indicates earlier gaps, start earlier than frontier to be safe
                # Find first missing in 0..frontier-1
                for i in range(frontier):
                    if i not in seen_blocks:
                        start_block = i
                        break
            elif "last_block" in ckpt_data:
                # Legacy inclusive last_block — convert to exclusive and adjust for holes
                # Old code used last_block as inclusive original_idx of last yield, not frontier
                # We cannot trust it to be frontier, so compute frontier from seen_blocks
                if seen_blocks:
                    # Find first missing
                    frontier = 0
                    while frontier in seen_blocks:
                        frontier += 1
                    # Also consider last_block+1 as candidate frontier but take min missing
                    legacy_next = int(ckpt_data.get("last_block", -1)) + 1
                    # If legacy_next > frontier, use frontier (first gap) to avoid hole skip
                    start_block = min(frontier, legacy_next) if seen_blocks else legacy_next
                    # If seen_blocks sparse and frontier is small, we will rescan holes
                    # Deduplication will skip already seen beyond frontier
                else:
                    start_block = int(ckpt_data.get("last_block", -1)) + 1
            else:
                start_block = 0

            # Clamp start_block to total_blocks
            if start_block < 0:
                start_block = 0
            if start_block > identity["total_blocks"]:
                start_block = identity["total_blocks"]

            # Recount fragment caps from disk (P1-2) — after loading groups
            cnt, bts = self._recount_fragments_from_disk(output_dir)
            fragment_count = cnt
            fragment_bytes = bts
            # Update counters to reflect disk state before resume
            # These will be used to continue counting; initialize but we need to keep for loop
            # Store for later use in the main loop
            # Use locals that shadow earlier zero init
            logger.info(
                "Resume from checkpoint: start_block=%s frontier next_block=%s seen=%s groups=%s recount count=%s bytes=%s",
                start_block,
                ckpt_data.get("next_block", ckpt_data.get("last_block")),
                len(seen_blocks),
                {k: len(v) for k, v in self.m.active_groups.items()},
                cnt,
                bts,
            )
        else:
            # No checkpoint — fresh scan
            fragment_count = 0
            fragment_bytes = 0
            # If no resume, ensure recount is zero (already)
            if not is_resume:
                # fresh start, no recount needed but set zero
                pass

        # If we didn't enter resume branch, need to init counters
        if not is_resume:
            fragment_count = 0
            fragment_bytes = 0
        else:
            # In resume branch we already set fragment_count/bytes via recount; ensure defined
            # If recount not yet set due to early complete return, we already returned
            # So here we have fragment_count/bytes defined above in resume block
            # But for safety, if not defined (e.g., resume without complete path), recount now
            try:
                fragment_count
            except NameError:
                cnt, bts = self._recount_fragments_from_disk(output_dir)
                fragment_count = cnt
                fragment_bytes = bts
        # Ensure seen_blocks contains active_groups indices (for dedup)
        for indices in self.m.active_groups.values():
            seen_blocks.update(indices)

        processed_count = 0
        checkpoint_interval = int(os.getenv("UNDELETE_CHECKPOINT_INTERVAL", 10000))

        # For deduplication of fragment writes and active_groups, track seen
        # Also track next frontier for interval checkpoints
        # We will maintain next_block frontier as we process
        current_next_block = start_block
        # We need a sorted set of seen to compute frontier quickly, but we can update frontier
        # as we add blocks: while current_next_block in seen_blocks: increment

        for original_idx, label, block_bytes in pipeline.run(start_block=start_block):
            # Deduplicate: if block already seen from checkpoint, skip adding to groups/fragments
            # but still count as processed for progress? For checkpoint frontier, we need to consider
            # that hole blocks are now being filled, so seen_blocks will grow
            is_duplicate = original_idx in seen_blocks

            if not is_duplicate:
                seen_blocks.add(original_idx)
                # Advance frontier if this block fills the contiguous prefix
                while current_next_block in seen_blocks:
                    current_next_block += 1
            else:
                # Duplicate — do not add to groups or write fragment, but still consider for reporter?
                # Reporter map_data already has entry from checkpoint; skip update to avoid overwrite?
                # For idempotency, skip reporter update for duplicates as well (or keep same value)
                # We still need to handle on_fragment? For duplicates, skip on_fragment to avoid double count
                # But we will still emit progress? We skip to maintain exactly-once semantics
                pass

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

            if on_fragment and not is_duplicate:
                on_fragment(original_idx, label, block_bytes)

            # processed_count counts yields including duplicates? For checkpoint interval we count actual yields
            processed_count += 1
            if processed_count % 100000 == 0:
                logger.info(f"Scan progress: {original_idx} blocks processed...")

            if on_progress and processed_count % 100 == 0:
                on_progress(100)

            if safe_checkpoint and processed_count % checkpoint_interval == 0:
                # Save interval checkpoint: next_block is frontier (contiguous prefix)
                # For interval saves, complete=False
                self._save_state(
                    safe_checkpoint,
                    last_block=original_idx,
                    active_groups=self.m.active_groups,
                    reporter=self.m.reporter,
                    image_identity=identity,
                    chunk_size=chunk_size_for_ckpt,
                    complete=False,
                    seen_blocks=seen_blocks,
                    next_block=current_next_block,
                )

        # Terminal checkpoint always — even without reporter (P0-2)
        if safe_checkpoint:
            # If pipeline completed without error, total_blocks is identity["total_blocks"]
            # Ensure next_block = total_blocks and complete=True
            self._save_state(
                safe_checkpoint,
                last_block=identity["total_blocks"] - 1 if identity["total_blocks"] else 0,
                active_groups=self.m.active_groups,
                reporter=self.m.reporter,
                image_identity=identity,
                chunk_size=chunk_size_for_ckpt,
                complete=True,
                seen_blocks=seen_blocks,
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
            "reporter": {"map_data": list(reporter.map_data)} if reporter and hasattr(reporter, "map_data") else None,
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
        if seen_blocks is not None:
            # Store as sorted list for JSON; may be large but bounded for test images
            # For large images, storing full set could be heavy; store sorted list
            state["seen_blocks"] = sorted(seen_blocks)
        # Also store version
        state["version"] = 1
        try:
            write_text_atomic(safe_checkpoint, json.dumps(state, indent=4))
        except Exception as e:
            logger.error(f"Failed to save checkpoint: {e}")
            # P2-2: checkpoint write failures must fail the scan, not swallow
            raise IOError(f"Checkpoint write failed for {safe_checkpoint}: {e}") from e

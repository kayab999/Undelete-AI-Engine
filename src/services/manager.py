import os
import shutil
import json
import time
from pathlib import Path
from typing import Callable, Optional, List

try:
    import portalocker

    HAS_PORTALOCKER = True
except ImportError:
    import fcntl

    HAS_PORTALOCKER = False

from src.config import (
    CLASSIFIER_PATH,
    SEQUENCER_PATH,
    REPAIRER_PATH,
    MAX_RECOVERY_SIZE_MB,
    MIN_FREE_DISK_MB,
    HEALTHY_THRESHOLD,
    CORRUPT_THRESHOLD,
    REPAIR_MIN_SCORE,
    REPAIR_N_CTX,
    REPAIR_THREADS,
    API_BOOST_ENABLED,
)
from src.utils.pipeline import ProcessingPipeline
from src.utils.clusterer import FragmentClusterer
from src.utils.reassembler import Reassembler
from src.utils.validators import get_validator
from src.utils.reporter import ScanReporter, ForensicReporter
from src.services.bridge import LocalBackend, RepairBridge, CloudBackend
from src.services.triage_router import TriageRouter, TriageBucket
from src.services.diagnostics import DiagnosticEngine
from src.repair.rules import apply_rule_repair
from src.repair.resurrection_bridge import ResurrectionBridge
from src.models.ipc_contracts import (
    RecoverResponse,
    RecoveredFileEntry,
    CorruptionManifest,
    ResurrectBatchRequest,
    ResurrectBatchResponse,
    RepairResponse,
    FileListingResponse,
    FileListingEntry,
    RecoveryReport,
)
from src.utils.logger import logger
from src.services.metadata_scraper import MFTScraper
from src.utils.security import (
    validate_output_path,
    validate_writable_file_path,
    validate_read_path,
    validate_checkpoint_path,
)

MANIFEST_FILENAME = "corruption_manifest.json"
RECOVER_RESPONSE_FILENAME = "recover_response.json"


class UndeletionManager:
    """
    Central orchestrator for the undeletion process.
    Decouples core logic from CLI/UI/MCP.
    """

    def __init__(self, classifier_path=CLASSIFIER_PATH, sequencer_path=SEQUENCER_PATH):
        self.classifier_path = Path(classifier_path)
        self.sequencer_path = Path(sequencer_path)

        # Check if models exist, if not, we'll run in degraded mode
        self.degraded_mode = False
        if not self.classifier_path.exists() or not self.sequencer_path.exists():
            logger.warning(
                f"AI models not found at {self.classifier_path} or {self.sequencer_path}. Entering degraded mode (Magic Byte only)."
            )
            self.degraded_mode = True

        self.clusterer = FragmentClusterer()

        if not self.degraded_mode:
            self.reassembler = Reassembler(str(self.classifier_path), str(self.sequencer_path))
        else:
            self.reassembler = None

        self.repair_bridge = None
        self.resurrection_bridge = None
        self.triage_router = TriageRouter(HEALTHY_THRESHOLD, CORRUPT_THRESHOLD)
        self.diagnostics = DiagnosticEngine()
        self._last_recover_response: RecoverResponse | None = None

        # Internal state
        self.class_map = {1: "jpeg", 2: "png", 3: "text", 4: "zip", 5: "docx", 6: "mp4"}
        self.active_groups = {name: [] for name in self.class_map.values()}  # Now stores block indices
        self.reporter = None
        self.forensic_reporter = None
        self.output_dir = None

    def _get_fragment_path(self, class_name: str, block_idx: int) -> Path:
        if not self.output_dir:
            return None
        return Path(self.output_dir) / ".fragments" / class_name / f"{block_idx}.bin"

    def _save_fragment(self, class_name: str, block_idx: int, data: bytes):
        path = self._get_fragment_path(class_name, block_idx)
        if path:
            path.write_bytes(data)

    def _load_fragment(self, class_name: str, block_idx: int) -> bytes:
        path = self._get_fragment_path(class_name, block_idx)
        if path and path.exists():
            data = path.read_bytes()
            if not data:
                logger.warning("Empty fragment file: %s", path)
            return data
        logger.warning("Missing fragment %s block %s (path=%s)", class_name, block_idx, path)
        return b""

    def enable_ai_repair(self, model_path=REPAIRER_PATH):
        if Path(model_path).exists():
            backend = LocalBackend(str(model_path), n_ctx=REPAIR_N_CTX, n_threads=REPAIR_THREADS)
            self.repair_bridge = RepairBridge(backend)
            self.resurrection_bridge = ResurrectionBridge(backend)
            logger.info(f"AI repair bridge enabled with model: {model_path}")
            return True
        logger.warning(f"Repair model not found: {model_path}")
        return False

    def _manifest_path(self, output_dir: str) -> Path:
        return Path(output_dir) / MANIFEST_FILENAME

    def _recover_response_path(self, output_dir: str) -> Path:
        return Path(output_dir) / RECOVER_RESPONSE_FILENAME

    def _save_recover_response(self, output_dir: str, response: RecoverResponse) -> None:
        path = self._recover_response_path(output_dir)
        path.write_text(response.model_dump_json(indent=2))

    def _load_recover_response(self, output_dir: str) -> RecoverResponse | None:
        path = self._recover_response_path(output_dir)
        if not path.exists():
            return None
        return RecoverResponse.model_validate_json(path.read_text())

    def _get_recover_response(self, output_dir: str) -> RecoverResponse | None:
        if self._last_recover_response:
            return self._last_recover_response
        loaded = self._load_recover_response(output_dir)
        if loaded:
            self._last_recover_response = loaded
        return loaded

    def _file_metadata_by_name(self, output_dir: str) -> dict[str, RecoveredFileEntry]:
        response = self._get_recover_response(output_dir)
        if not response:
            return {}
        return {f.filename: f for f in response.files}

    def _bucket_path(self, output_dir: str, bucket: TriageBucket) -> Path:
        path = Path(output_dir) / self.triage_router.bucket_dir(bucket)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _score_recovered_data(self, data: bytes, class_name: str) -> tuple[str, float, TriageBucket]:
        """Score assembled data, inferring type from content when CNN bucket was wrong."""
        from src.utils.heuristic_classifier import infer_file_type

        inferred = infer_file_type(data)
        effective_type = class_name
        validator = get_validator(class_name)
        score = validator.validate(data) if validator else 0.0

        if inferred and inferred != class_name:
            alt_validator = get_validator(inferred)
            if alt_validator:
                alt_score = alt_validator.validate(data)
                if alt_score > score:
                    score = alt_score
                    effective_type = inferred

        bucket = self.triage_router.classify(score)
        if bucket == TriageBucket.UNRECOVERABLE and inferred:
            alt_validator = get_validator(inferred)
            salvage_score = alt_validator.validate(data) if alt_validator else 0.0
            if salvage_score >= CORRUPT_THRESHOLD:
                bucket = TriageBucket.CORRUPTED
                score = salvage_score
                effective_type = inferred

        return effective_type, score, bucket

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
            entries.extend(self.diagnostics.build_manifest_entries(bucket_dir, bucket_meta))
        manifest = CorruptionManifest(version="1", output_dir=safe_output, entries=entries)
        manifest_path = self._manifest_path(safe_output)
        with open(manifest_path, "w") as f:
            f.write(manifest.model_dump_json(indent=2))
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

    def resurrect_file(
        self,
        file_path: str,
        file_type: str,
        output_dir: str,
        rules_only: bool = False,
        integrity_threshold: float = HEALTHY_THRESHOLD,
    ) -> RepairResponse:
        """Resurrect a single corrupted file via rules then optional GGUF."""
        try:
            safe_path = validate_writable_file_path(file_path)
            safe_output = validate_output_path(output_dir)
        except ValueError as e:
            return RepairResponse(success=False, message=str(e))

        path = Path(safe_path)
        if not path.exists():
            return RepairResponse(success=False, message=f"File not found: {file_path}")

        data = path.read_bytes()
        validator = get_validator(file_type)
        original_score = validator.validate(data) if validator else 0.0
        attempts: list[str] = []

        # Layer 0: rule repair
        rule_result = apply_rule_repair(file_type, data)
        patched = data
        if rule_result:
            patched, desc = rule_result
            attempts.append(f"rule: {desc}")

        rule_score = validator.validate(patched) if validator else 0.5

        # Layer 1: GGUF (skip if rules_only or no bridge)
        if not rules_only and self.resurrection_bridge and rule_score < integrity_threshold:
            region_len = 16
            if file_type in ("jpeg", "png"):
                region_len = 8 if file_type == "png" else 3
            gguf_result = self.resurrection_bridge.resurrect_at_offset(
                patched,
                file_type,
                offset=0,
                patch_len=region_len,
                min_score=REPAIR_MIN_SCORE,
            )
            if gguf_result:
                patched, gguf_score, msg = gguf_result
                attempts.append(f"gguf: {msg}")
                rule_score = gguf_score

        final_score = validator.validate(patched) if validator else rule_score
        success = final_score >= integrity_threshold

        resurrected_dir = Path(safe_output) / "resurrected"
        still_broken_dir = Path(safe_output) / "still_broken"
        resurrected_dir.mkdir(parents=True, exist_ok=True)
        still_broken_dir.mkdir(parents=True, exist_ok=True)

        if success:
            out_path = resurrected_dir / path.name
            out_path.write_bytes(patched)
            layers = [a.split(":")[0] for a in attempts] or ["validation"]
            return RepairResponse(
                success=True,
                message=(
                    f"Resurrected via {'+'.join(layers)} "
                    f"(score {original_score:.2f} → {final_score:.2f})"
                ),
                score=final_score,
                output_path=str(out_path),
            )

        out_path = still_broken_dir / path.name
        if patched != data:
            out_path.write_bytes(patched)
        return RepairResponse(
            success=False,
            message=(
                f"Still broken (score {original_score:.2f} → {final_score:.2f}, "
                f"threshold {integrity_threshold:.2f})"
            ),
            score=final_score,
            output_path=str(out_path) if out_path.exists() else None,
        )

    def resurrect_batch(self, request: ResurrectBatchRequest) -> ResurrectBatchResponse:
        """Run Phase 2 resurrection on corrupted/ (and optionally unrecoverable/)."""
        safe_output = validate_output_path(request.output_dir)
        manifest_path = self._manifest_path(safe_output)
        if not manifest_path.exists() or request.include_unrecoverable:
            self.build_corruption_manifest(safe_output, include_unrecoverable=request.include_unrecoverable)
        manifest = self.get_corruption_manifest(safe_output)
        corrupted_dir = Path(safe_output) / "corrupted"
        unrecoverable_dir = Path(safe_output) / "unrecoverable"

        targets: list[Path] = []
        if request.file_paths:
            for fp in request.file_paths:
                p = Path(fp)
                if not p.is_absolute():
                    for candidate_dir in (corrupted_dir, unrecoverable_dir):
                        alt = candidate_dir / p.name
                        if alt.exists():
                            p = alt
                            break
                if p.exists():
                    targets.append(p)
        else:
            for bucket_dir in (corrupted_dir,):
                if bucket_dir.exists():
                    targets.extend([p for p in sorted(bucket_dir.iterdir()) if p.is_file()])
            if request.include_unrecoverable and unrecoverable_dir.exists():
                seen = {p.name for p in targets}
                for p in sorted(unrecoverable_dir.iterdir()):
                    if p.is_file() and p.name not in seen:
                        targets.append(p)

        entry_by_path = {os.path.realpath(e.source_path): e for e in manifest.entries}
        results: list[RepairResponse] = []
        resurrected = 0

        for path in targets:
            entry = entry_by_path.get(os.path.realpath(str(path)))
            file_type = entry.file_type if entry else path.suffix.lstrip(".") or "text"
            result = self.resurrect_file(
                str(path),
                file_type,
                safe_output,
                rules_only=request.rules_only,
                integrity_threshold=request.integrity_threshold,
            )
            results.append(result)
            if result.success:
                resurrected += 1
            if entry:
                entry.repair_attempts.append(result.message)

        # Refresh manifest with repair attempts
        manifest.entries = list(entry_by_path.values())
        with open(self._manifest_path(safe_output), "w") as f:
            f.write(manifest.model_dump_json(indent=2))

        attempted = len(targets)
        return ResurrectBatchResponse(
            attempted=attempted,
            resurrected=resurrected,
            still_broken=attempted - resurrected,
            results=results,
        )

    def escalate_repair(
        self,
        file_path: str,
        file_type: str,
        api_key: str,
        model_name: str = "openai/gpt-3.5-turbo",
    ) -> RepairResponse:
        """Phase 3 cloud escalation — only when UNDELETE_API_BOOST=1."""
        if not API_BOOST_ENABLED:
            return RepairResponse(
                success=False,
                message="API boost disabled. Set UNDELETE_API_BOOST=1 to enable escalation.",
            )
        try:
            backend = CloudBackend(api_key, model_name)
            bridge = ResurrectionBridge(backend)
            safe_path = validate_writable_file_path(file_path)
        except (ValueError, ImportError) as e:
            return RepairResponse(success=False, message=str(e))

        path = Path(safe_path)
        data = path.read_bytes()
        result = bridge.resurrect_at_offset(data, file_type, offset=0, patch_len=16)
        if not result:
            return RepairResponse(success=False, message="Cloud escalation produced no valid patch.")

        patched, score, msg = result
        # Keep escalated artifacts inside a sandbox bucket next to the source when possible
        parent = path.parent
        if parent.name in ("corrupted", "unrecoverable", "still_broken", "healthy", "resurrected"):
            out_dir = parent.parent / "resurrected"
        else:
            out_dir = parent / "resurrected"
        try:
            out_dir = Path(validate_output_path(str(out_dir)))
        except ValueError:
            out_dir = Path(validate_output_path(str(parent)))
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"{path.stem}.escalated{path.suffix}"
        out_path.write_bytes(patched)
        return RepairResponse(success=True, message=f"escalation: {msg}", score=score, output_path=str(out_path))

    def repair_header_for_file(self, file_path: str, file_type: str, output_dir: str | None = None) -> str:
        """Legacy string API — delegates to resurrect_file (rules + optional GGUF)."""
        try:
            safe_path = validate_writable_file_path(file_path)
        except ValueError as e:
            return str(e)

        path = Path(safe_path)
        if not path.exists():
            return f"Error: File not found: {file_path}"

        out_dir = output_dir or str(path.parent)
        rules_only = self.resurrection_bridge is None
        result = self.resurrect_file(str(path), file_type, out_dir, rules_only=rules_only)
        if result.success:
            score_str = f"{result.score:.2f}" if result.score is not None else "N/A"
            return f"Successfully repaired header (score: {score_str}). Saved to: {result.output_path}"
        return result.message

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

    @staticmethod
    def _is_physically_contiguous(indices: List[int], max_gap: int = 1) -> bool:
        if len(indices) <= 1:
            return True
        ordered = sorted(indices)
        return all(b - a <= max_gap for a, b in zip(ordered, ordered[1:]))

    def _reassemble_cluster(
        self,
        cluster_blocks: List[bytes],
        class_name: str,
        use_genetic: bool = False,
        cluster_indices: Optional[List[int]] = None,
    ) -> bytes:
        """Reassemble a cluster; prefer disk order when fragments are contiguous."""
        if cluster_indices and self._is_physically_contiguous(cluster_indices):
            ordered_blocks = [block for _, block in sorted(zip(cluster_indices, cluster_blocks))]
            return b"".join(ordered_blocks)

        if self.degraded_mode or self.reassembler is None:
            if use_genetic:
                logger.warning("Genetic reassembly unavailable in degraded mode; using block concatenation.")
            return b"".join(cluster_blocks)
        if use_genetic:
            return self.reassembler.reassemble_genetic(cluster_blocks, class_name)
        return self.reassembler.reassemble_file(cluster_blocks, class_name)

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
    ):
        """
        Runs only the scanning and triage phase, populating self.active_groups (with indices).
        Saves fragments to disk in output_dir/.fragments/
        """
        image_path = Path(validate_read_path(str(image_path)))

        logger.info(f"Starting scan for image: {image_path}")

        self.output_dir = validate_output_path(output_dir or "recovered_files")
        os.makedirs(self.output_dir, exist_ok=True)

        # Pre-create fragment directories
        fragments_root = Path(self.output_dir) / ".fragments"
        fragments_root.mkdir(parents=True, exist_ok=True)
        for class_name in self.class_map.values():
            (fragments_root / class_name).mkdir(parents=True, exist_ok=True)

        pipeline = ProcessingPipeline(image_path, str(self.classifier_path))

        if reporter:
            from src.utils.disk_ops import DiskImageReader

            with DiskImageReader(image_path) as reader:
                reporter.total_blocks = reader.total_blocks
                reporter.map_data = bytearray(reader.total_blocks)
            self.reporter = reporter

        self.active_groups = {name: [] for name in self.class_map.values()}
        start_block = 0

        if checkpoint_path:
            safe_checkpoint = validate_checkpoint_path(checkpoint_path)
        else:
            safe_checkpoint = None

        if safe_checkpoint and os.path.exists(safe_checkpoint):
            with open(safe_checkpoint, "r") as f:
                ckpt_data = json.load(f)
                if self.reporter and "reporter" in ckpt_data and ckpt_data["reporter"]:
                    raw = ckpt_data["reporter"]["map_data"]
                    if isinstance(raw, list):
                        if raw and isinstance(raw[0], str):
                            from src.utils.reporter import _CHAR_TO_MAP, MAP_UNKNOWN

                            self.reporter.map_data = bytearray(_CHAR_TO_MAP.get(c, MAP_UNKNOWN) for c in raw)
                        else:
                            self.reporter.map_data = bytearray(raw)
                for class_name, indices in ckpt_data["active_groups"].items():
                    self.active_groups[class_name] = indices
                start_block = ckpt_data.get("last_block", 0)

        processed_count = 0
        checkpoint_interval = int(os.getenv("UNDELETE_CHECKPOINT_INTERVAL", 10000))

        for original_idx, label, block_bytes in pipeline.run(start_block=start_block):
            if self.reporter:
                self.reporter.update(original_idx, label)

            if label in self.class_map:
                class_name = self.class_map[label]
                self.active_groups[class_name].append(original_idx)
                self._save_fragment(class_name, original_idx, block_bytes)

            if on_fragment:
                on_fragment(original_idx, label, block_bytes)

            processed_count += 1
            if processed_count % 100000 == 0:
                logger.info(f"Scan progress: {original_idx} blocks processed...")

            if on_progress and processed_count % 100 == 0:
                on_progress(100)

            if safe_checkpoint and processed_count % checkpoint_interval == 0:
                self._save_state(safe_checkpoint, original_idx, self.active_groups, self.reporter)

        if self.reporter and safe_checkpoint:
            self._save_state(safe_checkpoint, self.reporter.total_blocks, self.active_groups, self.reporter)

    def run_reassembly(self, output_dir: str, use_genetic: bool = False) -> RecoverResponse:
        """
        Runs clustering and reassembly, triages into healthy/corrupted/unrecoverable.
        Phase 2 resurrection is separate — no inline AI repair during reassembly.
        """
        logger.info(f"Starting reassembly phase in {output_dir}")
        output_dir = validate_output_path(output_dir)
        os.makedirs(output_dir, exist_ok=True)
        self.output_dir = output_dir

        for bucket in TriageBucket:
            self._bucket_path(output_dir, bucket)
        (Path(output_dir) / "resurrected").mkdir(parents=True, exist_ok=True)
        (Path(output_dir) / "still_broken").mkdir(parents=True, exist_ok=True)

        file_entries: list[RecoveredFileEntry] = []
        counts = {b.value: 0 for b in TriageBucket}
        total_recovered_bytes = 0
        max_bytes = MAX_RECOVERY_SIZE_MB * 1024 * 1024
        file_seq = 0
        stop_recovery = False

        # Free-space gate: require a modest floor, not the full recovery cap.
        # Cap still enforced incrementally via total_recovered_bytes.
        usage = shutil.disk_usage(output_dir)
        min_free = MIN_FREE_DISK_MB * 1024 * 1024
        # If fragments already on disk, estimate remaining work ~ fragment total (bounded).
        frag_root = Path(output_dir) / ".fragments"
        planned = 0
        if frag_root.is_dir():
            for p in frag_root.rglob("*.bin"):
                try:
                    planned += p.stat().st_size
                except OSError:
                    pass
        planned = min(planned, max_bytes) if planned else min_free
        required_free = max(min_free, min(planned, max_bytes // 4 if max_bytes else min_free))
        if usage.free < required_free:
            error_msg = (
                f"Insufficient disk space on {output_dir}. "
                f"Required free: ~{required_free // (1024 * 1024)}MB "
                f"(min_floor={MIN_FREE_DISK_MB}MB, recovery_cap={MAX_RECOVERY_SIZE_MB}MB), "
                f"Available: {usage.free // (1024 * 1024)}MB"
            )
            logger.error(error_msg)
            raise IOError(error_msg)

        def _emit_recovered(data: bytes, class_name: str, cluster_tag: str) -> bool:
            """Write one recovered candidate. Returns False if safety limit hit."""
            nonlocal total_recovered_bytes, file_seq, stop_recovery
            if total_recovered_bytes + len(data) > max_bytes:
                logger.warning(f"Safety limit reached ({MAX_RECOVERY_SIZE_MB}MB). Stopping recovery.")
                stop_recovery = True
                return False

            effective_type, score, bucket = self._score_recovered_data(data, class_name)
            file_seq += 1
            # Unique across class groups — avoids recovered_0.text collisions
            fname = f"recovered_{file_seq:04d}_{class_name}_{cluster_tag}.{effective_type}"
            bucket_dir = self._bucket_path(output_dir, bucket)
            fpath = bucket_dir / fname
            fpath.write_bytes(data)

            total_recovered_bytes += len(data)
            entry = RecoveredFileEntry(
                filename=fname,
                type=effective_type,
                integrity=score,
                bucket=bucket.value,
                path=str(fpath),
            )
            file_entries.append(entry)
            counts[bucket.value] += 1

            if self.forensic_reporter:
                self.forensic_reporter.add_finding(
                    fname, effective_type, score, len(data), bucket=bucket.value
                )
            return True

        for class_name, group_indices in self.active_groups.items():
            if stop_recovery:
                break
            if not group_indices:
                continue

            group_indices.sort()
            group_blocks = [self._load_fragment(class_name, idx) for idx in group_indices]
            clusters = self.clusterer.cluster(group_blocks, indices=group_indices)

            for cid, local_indices in clusters.items():
                if stop_recovery:
                    break
                # DBSCAN noise (cid=-1): do not drop. Group into contiguous disk runs
                # so single-block files are kept and multi-block files that failed
                # semantic clustering still reassemble in physical order.
                if cid == -1:
                    ordered_local = sorted(local_indices, key=lambda i: group_indices[i])
                    runs: list[list[int]] = []
                    current_run: list[int] = []
                    for local_i in ordered_local:
                        if not current_run:
                            current_run = [local_i]
                        elif group_indices[local_i] == group_indices[current_run[-1]] + 1:
                            current_run.append(local_i)
                        else:
                            runs.append(current_run)
                            current_run = [local_i]
                    if current_run:
                        runs.append(current_run)

                    for run_i, run in enumerate(runs):
                        if stop_recovery:
                            break
                        run_blocks = [group_blocks[i] for i in run]
                        run_indices = [group_indices[i] for i in run]
                        data = self._reassemble_cluster(
                            run_blocks,
                            class_name,
                            use_genetic=False,
                            cluster_indices=run_indices,
                        )
                        if not _emit_recovered(data, class_name, f"noise{run_i}"):
                            break
                    continue

                cluster_blocks = [group_blocks[i] for i in local_indices]
                cluster_indices = [group_indices[i] for i in local_indices]
                data = self._reassemble_cluster(
                    cluster_blocks,
                    class_name,
                    use_genetic=use_genetic,
                    cluster_indices=cluster_indices,
                )
                if not _emit_recovered(data, class_name, f"c{cid}"):
                    break

            del group_blocks

        if self.forensic_reporter:
            report_path = Path(output_dir) / "recovery_audit.json"
            self.forensic_reporter.save_report(str(report_path))
            logger.info(f"Forensic report generated: {report_path}")

        manifest_path = self._manifest_path(output_dir)
        response = RecoverResponse(
            healthy_count=counts["healthy"],
            corrupted_count=counts["corrupted"],
            unrecoverable_count=counts["unrecoverable"],
            output_dir=output_dir,
            manifest_path=str(manifest_path),
            files=file_entries,
        )
        self._last_recover_response = response
        self._save_recover_response(output_dir, response)

        if counts["corrupted"] > 0 or counts["unrecoverable"] > 0:
            self.build_corruption_manifest(output_dir, include_unrecoverable=counts["unrecoverable"] > 0)

        return response

    def get_map_string(self) -> str:
        return self.reporter.get_progress_string() if self.reporter else "No scan data."

    def run_full_recovery(
        self,
        image_path: str,
        output_dir: str,
        on_progress: Optional[Callable[[int], None]] = None,
        on_fragment: Optional[Callable[[int, int, bytes], None]] = None,
        reporter: Optional[ScanReporter] = None,
        use_genetic: bool = False,
        checkpoint_path: Optional[str] = None,
        skip_scan: bool = False,
    ):

        # 0. Path Resolution & Security Validation
        try:
            output_path = Path(validate_output_path(output_dir))
            validate_read_path(str(image_path))
            if checkpoint_path:
                checkpoint_path = validate_checkpoint_path(checkpoint_path)
        except ValueError as e:
            logger.error(str(e))
            raise

        os.makedirs(output_path, exist_ok=True)
        prior_scan_dir = self.output_dir
        self.output_dir = str(output_path)

        # 0. Locking - Fixed race condition and improved stale lock detection
        lock_path = output_path / ".undeletion.lock"

        # Check for stale lock file: If it exists but isn't actually locked by another process
        if lock_path.exists():
            try:
                with open(lock_path, "a") as f:
                    if HAS_PORTALOCKER:
                        portalocker.lock(f, portalocker.LOCK_EX | portalocker.LOCK_NB)
                        portalocker.unlock(f)
                    else:
                        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        fcntl.flock(f, fcntl.LOCK_UN)
                os.remove(lock_path)
            except (BlockingIOError, OSError, portalocker.exceptions.LockException if HAS_PORTALOCKER else Exception):
                # It is genuinely locked
                pass

        # PROACTIVE CLEANUP: Ensure scratch is sane
        from src.utils.cleanup import cleanup_scratch_directory

        cleanup_scratch_directory(self.output_dir, max_age_seconds=86400)  # Clean files older than 24h

        lock_file = open(lock_path, "a+")  # Use a+ to avoid truncation before lock
        try:
            # Advisory lock (tied to FD, released on process death)
            if HAS_PORTALOCKER:
                portalocker.lock(lock_file, portalocker.LOCK_EX | portalocker.LOCK_NB)
            else:
                fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)

            # Now safe to truncate and write our PID
            lock_file.seek(0)
            lock_file.truncate()
            lock_file.write(f"PID: {os.getpid()}\n")
            lock_file.flush()
            logger.debug(f"Acquired lock: {lock_path}")
            # 0. Forensic Initialization (Calculate Source Hash)
            from src.utils.disk_ops import DiskImageReader

            with DiskImageReader(image_path) as reader:
                source_hash = reader.calculate_hash()
            self.forensic_reporter = ForensicReporter(image_path, source_hash, output_path)

        except (BlockingIOError, portalocker.exceptions.LockException if HAS_PORTALOCKER else Exception):
            existing_pid = "Unknown"
            pid_alive = False
            try:
                with open(lock_path, "r") as lf:
                    content = lf.read()
                    if "PID:" in content:
                        existing_pid = content.split("PID:")[1].strip()
                        try:
                            pid_int = int(existing_pid)
                            os.kill(pid_int, 0)
                            pid_alive = True
                        except (ProcessLookupError, ValueError, PermissionError):
                            pid_alive = False
            except Exception:
                pass

            lock_file.close()

            if not pid_alive and existing_pid != "Unknown":
                logger.warning(f"Stale lock detected (PID {existing_pid} not running). Removing lock file.")
                try:
                    os.remove(lock_path)
                except OSError:
                    pass
                return self.run_full_recovery(
                    image_path, output_dir, on_progress, on_fragment, reporter, use_genetic, checkpoint_path, skip_scan
                )

            error_msg = f"Lock contention: Another process (PID {existing_pid}) is already using {output_path}"
            logger.error(error_msg)
            raise RuntimeError(error_msg)

        try:
            if skip_scan:
                if not any(self.active_groups.values()):
                    raise RuntimeError("skip_scan requested but no scan results are available. Run a scan first.")
                if prior_scan_dir != str(output_path):
                    logger.warning(
                        "skip_scan ignored: fragment directory %s does not match output %s",
                        prior_scan_dir,
                        output_path,
                    )
                    self.run_scan(
                        image_path,
                        on_progress,
                        on_fragment,
                        reporter,
                        checkpoint_path,
                        output_dir=self.output_dir,
                    )
                else:
                    logger.info("Skipping scan phase; reusing cached fragment data.")
            else:
                self.run_scan(
                    image_path,
                    on_progress,
                    on_fragment,
                    reporter,
                    checkpoint_path,
                    output_dir=self.output_dir,
                )
            return self.run_reassembly(self.output_dir, use_genetic)
        finally:
            # Release lock
            try:
                if HAS_PORTALOCKER:
                    portalocker.unlock(lock_file)
                else:
                    fcntl.flock(lock_file, fcntl.LOCK_UN)
                lock_file.close()
                if os.path.exists(lock_path):
                    os.remove(lock_path)
            except Exception as e:
                logger.warning(f"Error during lock cleanup: {e}")

    def _save_state(self, checkpoint_path: str, last_block: int, active_groups: dict, reporter=None):
        """Saves current recovery progress to a JSON file atomically."""
        safe_checkpoint = validate_checkpoint_path(checkpoint_path)
        state = {
            "last_block": last_block,
            "active_groups": active_groups,
            "reporter": {"map_data": list(reporter.map_data)} if reporter else None,
            "timestamp": time.time(),
        }
        temp_path = f"{safe_checkpoint}.tmp"
        try:
            with open(temp_path, "w") as f:
                json.dump(state, f, indent=4)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp_path, safe_checkpoint)
        except Exception as e:
            logger.error(f"Failed to save checkpoint: {e}")
            if os.path.exists(temp_path):
                os.remove(temp_path)
